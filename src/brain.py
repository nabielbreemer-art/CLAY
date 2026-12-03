import os
import re
import time

from dotenv import load_dotenv
from groq import (
    Groq,
    RateLimitError,
    APITimeoutError,
    APIConnectionError,
    AuthenticationError
)

try:
    from openai import OpenAI as _OpenAICompatClient
    from openai import RateLimitError as _OpenAIRateLimitError
except ImportError:
    _OpenAICompatClient = None
    _OpenAIRateLimitError = None

from src.memory import get_recent_memory, add_memory
from src.memory_extractor import extract_profile_memories
from src.memory_conflict import update_memory_if_allowed
from src.memory_context import (
    build_memory_context,
    get_last_selected_memories
)
from src.profile_responder import answer_profile_question
from src.memory_lifecycle import run_post_response_learning
from src.tools import TOOL_SCHEMAS, TOOL_FUNCTIONS
from src.intent import analyze_delivery
from src.action_tools import set_current_user_email, ACTION_TOOL_FUNCTIONS
from src.project import (
    PROJECT_TOOL_SCHEMAS,
    PROJECT_TOOL_FUNCTIONS,
    set_project_root,
    project_prompt_block,
    ringkasan_kegagalan,
    jawab_cepat_proyek,
    proyek_file_aktif,
)

import json
from types import SimpleNamespace

from config.settings import AI_PERSONALITY, AI_CREATOR


# =========================================
# UI LANGUAGE (dipilih user di web, dikirim
# dari frontend lewat field "language" pada
# body /api/chat, mis. "id-ID", "en-US", dst)
# =========================================
#
# Dipakai supaya balasan AI ikut berubah saat
# user mengganti bahasa lewat menu Language,
# bukan cuma teks statis (tombol, label, dsb)
# di HTML yang berubah.
#

UI_LANGUAGE_NAMES = {
    "en-US": "English",
    "fr-FR": "French (Français)",
    "de-DE": "German (Deutsch)",
    "hi-IN": "Hindi (हिन्दी)",
    "id-ID": "Indonesian (Bahasa Indonesia)",
    "it-IT": "Italian (Italiano)",
    "ja-JP": "Japanese (日本語)",
    "ko-KR": "Korean (한국어)",
    "pt-BR": "Portuguese (Português - Brasil)",
    "es-419": "Spanish (Español - Latinoamérica)",
    "es-ES": "Spanish (Español - España)",
}


# =========================================
# LOAD ENVIRONMENT
# =========================================

load_dotenv()

api_key = os.getenv(
    "GROQ_API_KEY"
)

if not api_key:
    raise ValueError(
        "GROQ_API_KEY belum ditemukan. "
        "Pastikan API Key sudah disimpan di file .env"
    )


# =========================================
# GROQ CLIENT
# =========================================

# (BARU) SDK Groq bawaannya mencoba ulang 2x saat kena rate limit (429) dan DIAM
# MENUNGGU sesuai retry-after (puluhan detik) sebelum melapor gagal, jadi
# cadangan (Cerebras/Gemini) baru dicoba setelah menunggu lama. Bawaan CLAY
# sekarang 0: 429 langsung dilaporkan dan request pindah ke cadangan.
# Ubah lewat .env: CLAY_GROQ_RETRY=2 untuk mengembalikan perilaku lama.
try:
    GROQ_MAX_RETRIES = max(0, int(os.getenv("CLAY_GROQ_RETRY", "0").strip() or 0))
except ValueError:
    GROQ_MAX_RETRIES = 0

client = Groq(
    api_key=api_key,
    max_retries=GROQ_MAX_RETRIES
)


# =========================================
# CEREBRAS CLIENT (CADANGAN, OPSIONAL)
# =========================================
#
# Kalau Groq kena rate limit (banyak user chat bersamaan),
# CLAY otomatis lempar request ke Cerebras sebagai cadangan
# -- supaya user tidak langsung dapat error, dan kuota efektif
# jadi lebih besar. Cerebras dipilih karena API-nya kompatibel
# OpenAI SDK dan punya model gpt-oss-120b yang SAMA dengan
# yang dipakai CLAY di Groq -- jadi kualitas & gaya jawaban
# tetap konsisten walau provider-nya beda.
#
# Sepenuhnya opsional: kalau CEREBRAS_API_KEY tidak diisi di
# .env, fallback ini nonaktif dan CLAY berjalan seperti biasa
# (cuma pakai Groq, error rate limit ditampilkan apa adanya).
#

cerebras_api_key = os.getenv("CEREBRAS_API_KEY", "").strip()

cerebras_client = None

if cerebras_api_key and _OpenAICompatClient is not None:
    cerebras_client = _OpenAICompatClient(
        api_key=cerebras_api_key,
        base_url="https://api.cerebras.ai/v1",
        max_retries=1
    )

CEREBRAS_MODEL = "gpt-oss-120b"

# =========================================
# PROVIDER CADANGAN TAMBAHAN (BARU)
# =========================================
#
# Urutan cadangan kalau Groq kena limit/timeout/gagal konek:
#   Cerebras -> Gemini -> Mistral
# Semuanya opsional: provider yang API key-nya kosong di .env dilewati.
# Gemini & Mistral memakai OpenAI SDK yang sama seperti Cerebras.
# Nama model bisa diganti lewat .env (GEMINI_MODEL / MISTRAL_MODEL).
#

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-small-latest").strip()

# Mode uji (BARU): isi CLAY_UJI_CADANGAN=1 di .env untuk MELEWATI Groq
# dan langsung memakai provider cadangan. Hapus/ubah ke 0 setelah tes.
UJI_CADANGAN = os.getenv("CLAY_UJI_CADANGAN", "0").strip() == "1"

# BARU: tingkat "berpikir" Gemini. Nilai kecil = jauh lebih cepat.
# Pilihan: minimal / low / medium / high. Kosongkan di .env
# (GEMINI_REASONING_EFFORT=) untuk memakai bawaan Gemini.
GEMINI_REASONING_EFFORT = os.getenv("GEMINI_REASONING_EFFORT", "low").strip()

# BARU: kalau isi prompt (jumlah karakter) lebih besar dari angka ini,
# request langsung dikirim ke Gemini (konteks besar) tanpa mencoba
# Groq dulu, karena Groq gratis dibatasi 8.000 token per menit.
# Bisa diubah lewat .env: CLAY_AMBANG_PROMPT_BESAR=12000
try:
    AMBANG_PROMPT_BESAR = int(os.getenv("CLAY_AMBANG_PROMPT_BESAR", "12000"))
except ValueError:
    AMBANG_PROMPT_BESAR = 12000


# (BARU) KECEPATAN ---------------------------------------------------------
#
# Urutan provider untuk prompt besar (di atas AMBANG_PROMPT_BESAR). Dulu hanya
# Gemini. Sekarang bisa "Cerebras,Gemini": Cerebras (gpt-oss-120b, sangat
# cepat) dicoba dulu, Gemini jadi cadangan. Provider yang API key-nya kosong
# otomatis dilewati, jadi kalau CEREBRAS_API_KEY kosong hasilnya sama seperti
# dulu (langsung Gemini). Ubah lewat .env: CLAY_URUTAN_PROMPT_BESAR=Gemini
# untuk mematikan Cerebras di jalur ini.
_NAMA_PROVIDER = {"cerebras": "Cerebras", "gemini": "Gemini", "mistral": "Mistral"}

URUTAN_PROMPT_BESAR = tuple(
    _NAMA_PROVIDER[x.strip().lower()]
    for x in os.getenv("CLAY_URUTAN_PROMPT_BESAR", "Cerebras,Gemini").split(",")
    if x.strip().lower() in _NAMA_PROVIDER
) or ("Gemini",)


def _env_int(nama, bawaan):
    try:
        return max(0, int(os.getenv(nama, "").strip() or bawaan))
    except ValueError:
        return bawaan


# Riwayat tool yang LAMA dipendekkan sebelum dikirim ulang ke model (lihat
# _ringkas_riwayat_tools). Dihitung dalam jumlah pesan terakhir yang dibiarkan utuh.
RIWAYAT_TOOL_PENUH = _env_int("CLAY_RIWAYAT_TOOL_PENUH", 8)
HASIL_TOOL_MAKS = _env_int("CLAY_HASIL_TOOL_MAKS", 2000)
HASIL_READ_MAKS = _env_int("CLAY_HASIL_READ_MAKS", 6000)
ARG_ISI_MAKS = _env_int("CLAY_ARG_ISI_MAKS", 1500)


def _buat_klien_openai(env_key, base_url):
    """Buat klien OpenAI-compatible, atau None kalau key kosong."""

    kunci = os.getenv(env_key, "").strip()

    if not kunci or _OpenAICompatClient is None:
        return None

    return _OpenAICompatClient(api_key=kunci, base_url=base_url, max_retries=1)


gemini_client = _buat_klien_openai(
    "GEMINI_API_KEY",
    "https://generativelanguage.googleapis.com/v1beta/openai/"
)

mistral_client = _buat_klien_openai(
    "MISTRAL_API_KEY",
    "https://api.mistral.ai/v1"
)

# Daftar cadangan berurutan: (nama, klien, model, kirim_reasoning_effort)
# reasoning_effort hanya dikirim ke Cerebras (model gpt-oss yang sama).
FALLBACK_PROVIDERS = [
    ("Cerebras", cerebras_client, CEREBRAS_MODEL, True),
    ("Gemini", gemini_client, GEMINI_MODEL, False),
    ("Mistral", mistral_client, MISTRAL_MODEL, False),
]


# =========================================
# MODEL
# =========================================

MODEL = "openai/gpt-oss-120b"

# Seberapa lama model "berpikir" sebelum menjawab (khusus gpt-oss):
#   low    -> paling cepat (default CLAY: cocok untuk ngobrol & suara)
#   medium -> seimbang
#   high   -> paling teliti, tapi jauh lebih lambat
# Ubah lewat CLAY_REASONING_EFFORT di .env.
REASONING_EFFORT = os.getenv("CLAY_REASONING_EFFORT", "low").strip().lower()

if REASONING_EFFORT not in ("low", "medium", "high"):
    REASONING_EFFORT = "low"


# =========================================
# WRAPPER: GROQ DENGAN FALLBACK KE CEREBRAS
# =========================================
#
# Semua request ke LLM (tool-calling loop di think())
# lewat sini, BUKAN client.chat.completions.create()
# langsung. Kalau Groq kena rate limit (banyak user
# chat bersamaan), otomatis dicoba lagi lewat Cerebras
# (kalau CEREBRAS_API_KEY sudah diisi di .env) sebelum
# menyerah dan melempar error ke pemanggil.
#
# used_fallback dikembalikan juga supaya pemanggil bisa
# tahu (mis. untuk logging) response ini datang dari
# provider cadangan, bukan Groq.
#

def _riwayat_panggilan(nama, argumen):
    """
    (BARU) Satu panggilan tool di riwayat, dalam bentuk keterangan biasa
    (BUKAN JSON panggilan). Dulu bentuknya "[Memanggil alat X dengan
    argumen {...}]" dan Gemini meniru bentuk itu: ia menulis panggilan tool
    sebagai teks, bukan memanggilnya. Isi file panjang ditaruh sebagai
    cuplikan kode terpisah (maks 1500 karakter) supaya konteksnya tetap ada.
    """

    try:
        args = json.loads(argumen or "{}")
    except (TypeError, ValueError):
        args = None

    if not isinstance(args, dict):
        return f"[Riwayat: alat {nama} sudah dijalankan.]"

    bagian = []
    isi = ""

    for kunci, nilai in args.items():

        if isinstance(nilai, str) and len(nilai) > 200:

            bagian.append(f"{kunci}=<{len(nilai)} karakter>")

            if kunci == "content":
                isi = nilai[:1500] + ("\n..." if len(nilai) > 1500 else "")

        else:

            teks = json.dumps(nilai, ensure_ascii=False)
            bagian.append(f"{kunci}={teks[:200]}")

    baris = (
        f"[Riwayat: alat {nama} sudah dijalankan "
        f"(keterangan saja, bukan format untuk ditiru): "
        f"{'; '.join(bagian)}]"
    )

    if isi:
        baris += "\nIsi file yang ditulis (awal):\n" + isi

    return baris


def _ratakan_riwayat_tools(messages):
    """
    BARU: Gemini seri 3 menolak (error 400) riwayat tool-call yang dikirim
    ulang tanpa "thought signature" miliknya, sehingga putaran tool kedua
    gagal. Supaya tetap jalan, panggilan & hasil tool di riwayat diubah
    jadi teks biasa SEBELUM dikirim ke Gemini. Daftar pesan asli (yang
    dipakai Groq) tidak diubah sama sekali.
    """

    nama_tool = {}
    hasil = []

    for pesan in messages:

        if not isinstance(pesan, dict):
            hasil.append(pesan)
            continue

        peran = pesan.get("role")

        if peran == "assistant" and pesan.get("tool_calls"):

            baris = []

            for panggilan in pesan["tool_calls"]:

                fungsi = panggilan.get("function", {})
                nama = fungsi.get("name", "tool")
                nama_tool[panggilan.get("id")] = nama

                baris.append(
                    _riwayat_panggilan(nama, fungsi.get("arguments", "{}"))
                )

            teks_asli = (pesan.get("content") or "").strip()

            hasil.append({
                "role": "assistant",
                "content": (teks_asli + "\n" if teks_asli else "")
                + "\n".join(baris)
            })

        elif peran == "tool":

            teks_hasil = (
                f"[Hasil alat "
                f"{nama_tool.get(pesan.get('tool_call_id'), 'tool')}]: "
                f"{pesan.get('content', '')}"
            )

            # gabungkan hasil tool berurutan jadi satu pesan user
            if hasil and isinstance(hasil[-1], dict) and hasil[-1].get("_dari_tool"):
                hasil[-1]["content"] += "\n" + teks_hasil
            else:
                hasil.append({
                    "role": "user",
                    "content": teks_hasil,
                    "_dari_tool": True
                })

        else:

            hasil.append(dict(pesan))

    for pesan in hasil:

        if isinstance(pesan, dict) and pesan.pop("_dari_tool", False):
            pesan["content"] += (
                "\n(Kalau tugas belum selesai, panggil alat berikutnya "
                "lewat function call yang sebenarnya -- JANGAN menulis "
                "panggilan alat sebagai teks. Kalau sudah selesai, beri "
                "jawaban akhir ke pengguna dengan memakai hasil alat di atas.)"
            )

    return hasil


def _potong_riwayat(teks, batas):
    teks = str(teks)

    if batas <= 0 or len(teks) <= batas:
        return teks

    return (
        teks[:batas]
        + f"\n...[{len(teks) - batas} karakter dipotong dari riwayat; "
        "baca ulang dengan project_read kalau perlu]"
    )


def _ringkas_riwayat_tools(messages, penuh=None):
    """
    (BARU) Salinan `messages` yang hasil tool dan isi file di argumen tool-nya
    LAMA dipendekkan. Pesan yang sama dikirim ulang di setiap putaran, jadi
    isi file 30.000 karakter yang dibaca/ditulis 5 putaran lalu terus ikut
    dan membuat tiap panggilan makin lambat (dan melewati ambang prompt besar).

    - `penuh` pesan terakhir dibiarkan utuh (putaran yang sedang dikerjakan).
    - system, user, dan assistant tanpa tool tidak disentuh.
    - struktur tool_calls / tool_call_id tetap sama; hanya teksnya dipendekkan.
    - daftar asli TIDAK diubah.
    """

    penuh = RIWAYAT_TOOL_PENUH if penuh is None else penuh
    batas_utuh = max(0, len(messages) - penuh)

    nama_tool = {}
    hasil = []

    for i, pesan in enumerate(messages):

        if not isinstance(pesan, dict) or i >= batas_utuh:
            hasil.append(pesan)
            continue

        peran = pesan.get("role")

        if peran == "assistant" and pesan.get("tool_calls"):

            baru = dict(pesan)
            daftar = []

            for panggilan in pesan["tool_calls"]:

                fungsi = dict(panggilan.get("function", {}))
                nama_tool[panggilan.get("id")] = fungsi.get("name")

                try:
                    args = json.loads(fungsi.get("arguments") or "{}")
                except (TypeError, ValueError):
                    args = None

                if isinstance(args, dict):

                    for kunci, nilai in list(args.items()):
                        if isinstance(nilai, str) and len(nilai) > ARG_ISI_MAKS > 0:
                            args[kunci] = _potong_riwayat(nilai, ARG_ISI_MAKS)

                    fungsi["arguments"] = json.dumps(args, ensure_ascii=False)

                salinan = dict(panggilan)
                salinan["function"] = fungsi
                daftar.append(salinan)

            baru["tool_calls"] = daftar
            hasil.append(baru)

        elif peran == "tool":

            batas = (
                HASIL_READ_MAKS
                if nama_tool.get(pesan.get("tool_call_id")) == "project_read"
                else HASIL_TOOL_MAKS
            )

            baru = dict(pesan)
            baru["content"] = _potong_riwayat(pesan.get("content") or "", batas)
            hasil.append(baru)

        else:

            hasil.append(pesan)

    return hasil


def _ukuran_prompt(messages):
    """BARU: perkiraan ukuran prompt dalam jumlah karakter."""

    total = 0

    for pesan in messages:

        if not isinstance(pesan, dict):
            continue

        total += len(str(pesan.get("content") or ""))

        for panggilan in pesan.get("tool_calls") or []:
            total += len(
                str(panggilan.get("function", {}).get("arguments", ""))
            )

    return total


def _coba_cadangan(messages, tools, max_tokens, temperature, hanya=None):
    """
    BARU: coba provider cadangan satu per satu sesuai urutan
    FALLBACK_PROVIDERS. Mengembalikan response dari provider pertama
    yang berhasil, atau None kalau semuanya gagal/tidak terisi.
    Kalau `hanya` diisi (mis. ("Gemini",)), hanya provider itu yang dicoba.
    """

    daftar = FALLBACK_PROVIDERS

    # (BARU) kalau `hanya` diisi, urutan di dalamnya yang dipakai
    if hanya:
        urutan = {nama: i for i, nama in enumerate(hanya)}
        daftar = sorted(
            (p for p in FALLBACK_PROVIDERS if p[0] in urutan),
            key=lambda p: urutan[p[0]]
        )

    for nama, klien, model, pakai_reasoning in daftar:

        if klien is None:
            continue

        try:

            # BARU: Gemini dapat riwayat tool yang sudah diratakan jadi teks
            kirim = (
                _ratakan_riwayat_tools(messages)
                if nama == "Gemini"
                else messages
            )

            parameter = dict(
                model=model,
                messages=kirim,
                tools=tools,
                tool_choice="auto",
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=45.0
            )

            if pakai_reasoning:
                parameter["reasoning_effort"] = REASONING_EFFORT
            elif nama == "Gemini" and GEMINI_REASONING_EFFORT:
                # BARU: Gemini berpikir lebih singkat supaya cepat
                parameter["reasoning_effort"] = GEMINI_REASONING_EFFORT

            try:

                response = klien.chat.completions.create(**parameter)

            except Exception as error_parameter:

                # BARU: kalau ditolak (400) karena reasoning_effort,
                # ulangi sekali tanpa parameter itu
                if (
                    "reasoning_effort" in parameter
                    and getattr(error_parameter, "status_code", None) == 400
                ):

                    print(
                        f"[Cadangan] {nama}: reasoning_effort ditolak, "
                        f"mengulang tanpa parameter itu",
                        flush=True
                    )

                    parameter.pop("reasoning_effort")

                    response = klien.chat.completions.create(**parameter)

                else:
                    raise

            print(f"[Cadangan] Dijawab oleh {nama} ({model})", flush=True)

            return response

        except Exception as error_cadangan:

            print(
                f"[Cadangan] {nama} gagal: "
                f"{type(error_cadangan).__name__}: "
                f"{str(error_cadangan)[:200]}",
                flush=True
            )

    return None


def _parse_panggilan_teks(teks, fungsi_valid):
    """
    (BARU) Selamatkan panggilan tool yang ditulis model sebagai teks: baca
    lalu kembalikan sebagai daftar panggilan tiruan (id, function.name,
    function.arguments) yang bisa dijalankan seperti panggilan biasa.

    Dikenali dua bentuk:
      1. [Memanggil alat NAMA dengan argumen {JSON}]
      2. JSON (objek atau daftar objek) berisi path+content (project_write)
         atau path+old_str+new_str (project_edit)

    Return [] kalau tidak ada yang bisa dibaca dengan pasti.
    """

    t = str(teks or "")
    dekoder = json.JSONDecoder()
    pasangan = []

    for m in re.finditer(
        r"\[Memanggil alat\s+([A-Za-z_]\w*)\s+dengan argumen\s*", t
    ):

        nama = m.group(1)

        if nama not in fungsi_valid:
            continue

        try:
            args, _ = dekoder.raw_decode(t, m.end())
        except ValueError:
            continue

        if isinstance(args, dict):
            pasangan.append((nama, args))

    if not pasangan:

        mulai_kandidat = [i for i, c in enumerate(t) if c in "[{"][:20]

        for mulai in mulai_kandidat:

            try:
                data, _ = dekoder.raw_decode(t, mulai)
            except ValueError:
                continue

            daftar = data if isinstance(data, list) else [data]

            if not daftar or len(daftar) > 12:
                continue

            hasil = []

            for d in daftar:

                if not isinstance(d, dict) or not isinstance(d.get("path"), str):
                    hasil = []
                    break

                if "content" in d and "project_write" in fungsi_valid:
                    hasil.append(("project_write", {
                        "path": d["path"], "content": str(d["content"])
                    }))
                elif (
                    "old_str" in d and "new_str" in d
                    and "project_edit" in fungsi_valid
                ):
                    hasil.append(("project_edit", {
                        "path": d["path"],
                        "old_str": str(d["old_str"]),
                        "new_str": str(d["new_str"]),
                    }))
                else:
                    hasil = []
                    break

            if hasil:
                pasangan = hasil
                break

    return [
        SimpleNamespace(
            id=f"teks_{i}",
            function=SimpleNamespace(
                name=nama,
                arguments=json.dumps(args, ensure_ascii=False)
            )
        )
        for i, (nama, args) in enumerate(pasangan)
    ]


def _mirip_panggilan_tool_teks(teks):
    """
    (BARU) True kalau teks jawaban sebenarnya panggilan tool yang ditulis
    sebagai teks biasa (bukan function call). Ini terjadi pada provider
    cadangan yang melihat riwayat tool diratakan jadi teks lalu meniru
    bentuknya. Teks seperti itu tidak menjalankan apa pun, jadi tidak boleh
    diterima sebagai jawaban akhir.
    """

    t = str(teks or "").strip()

    if not t:
        return False

    if (
        "[Memanggil alat" in t
        or "[Hasil alat" in t
        or "[Riwayat: alat" in t
    ):
        return True

    ada_path = re.search(r'"path"\s*:', t) is not None
    ada_isi = re.search(r'"(content|old_str|new_str)"\s*:', t) is not None
    berakhir_json = re.search(r'[\]\}]\s*(```)?\s*$', t) is not None

    return ada_path and ada_isi and berakhir_json


def _salah_panggilan_tool(error):
    """
    (BARU) True kalau error API berarti model salah menyusun panggilan tool
    (HTTP 400: tool_use_failed / validasi skema gagal). Ini bukan masalah
    koneksi atau kunci API; model cukup diminta mengulang panggilannya.
    """

    teks = str(error).lower()

    return (
        getattr(error, "status_code", None) == 400
        and (
            "tool_use_failed" in teks
            or "tool call validation" in teks
            or "failed_generation" in teks
        )
    )


# (BARU) Setelah Groq kena rate limit, Groq dilewati selama retry-after (maks 60
# dtk) dan request langsung ke cadangan. Tanpa ini setiap putaran tool tetap
# mencoba Groq dulu, gagal lagi, baru pindah. Hanya berlaku kalau ada provider
# cadangan yang terisi; kalau tidak ada, Groq tetap dicoba seperti biasa.
_groq_dingin_sampai = 0.0


def _detik_tunggu_groq(error):
    """Detik tunggu dari header retry-after error 429 (1-60, bawaan 10)."""

    try:
        nilai = error.response.headers.get("retry-after")
        return min(60.0, max(1.0, float(nilai)))
    except Exception:
        return 10.0


def create_chat_completion(messages, tools, max_tokens=2048, temperature=0.3):
    """
    Kirim request chat completion ke Groq. Kalau Groq kena rate limit,
    timeout, atau gagal konek, coba provider cadangan (BARU: Cerebras ->
    Gemini -> Mistral) yang API key-nya terisi. Kalau semua gagal, error
    Groq yang asli dilempar supaya penanganan error di think() tetap
    sama seperti sebelumnya.
    """

    global _groq_dingin_sampai

    # BARU: mode uji -- lewati Groq, langsung ke cadangan
    if UJI_CADANGAN:

        response = _coba_cadangan(messages, tools, max_tokens, temperature)

        if response is not None:
            return response, True

        raise RuntimeError(
            "CLAY_UJI_CADANGAN aktif, tapi tidak ada provider "
            "cadangan yang berhasil menjawab."
        )

    # BARU: prompt besar -> langsung ke Gemini (konteks besar, tidak
    # menghabiskan jatah token per menit Groq). Kalau Gemini gagal,
    # lanjut ke Groq seperti biasa.
    _ada_jalur_besar = any(
        klien is not None and nama in URUTAN_PROMPT_BESAR
        for nama, klien, _model, _r in FALLBACK_PROVIDERS
    )

    if _ada_jalur_besar:

        ukuran = _ukuran_prompt(messages)

        if ukuran > AMBANG_PROMPT_BESAR:

            print(
                f"[Cadangan] Prompt besar ({ukuran} karakter), "
                f"langsung ke {' -> '.join(URUTAN_PROMPT_BESAR)}",
                flush=True
            )

            response = _coba_cadangan(
                messages, tools, max_tokens, temperature,
                hanya=URUTAN_PROMPT_BESAR
            )

            if response is not None:
                return response, True

    # (BARU) Groq sedang kena limit: langsung ke cadangan, tanpa mencoba Groq
    if time.time() < _groq_dingin_sampai:

        response = _coba_cadangan(messages, tools, max_tokens, temperature)

        if response is not None:
            return response, True

    try:

        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_effort=REASONING_EFFORT,
            timeout=45.0
        )

        return response, False

    except (RateLimitError, APITimeoutError, APIConnectionError) as error_groq:

        if isinstance(error_groq, RateLimitError):
            _groq_dingin_sampai = time.time() + _detik_tunggu_groq(error_groq)

        print(
            f"[Cadangan] Groq gagal ({type(error_groq).__name__}), "
            f"mencoba provider cadangan...",
            flush=True
        )

        response = _coba_cadangan(messages, tools, max_tokens, temperature)

        if response is not None:
            return response, True

        raise error_groq


_raw_create_chat_completion = create_chat_completion


def create_chat_completion(*args, **kwargs):
    """Sama dengan versi di atas, ditambah catatan waktu di terminal."""

    started = time.perf_counter()
    ukuran = _ukuran_prompt(kwargs.get("messages") or (args[0] if args else []))
    model = "gagal"

    try:
        hasil = _raw_create_chat_completion(*args, **kwargs)
        model = getattr(hasil[0], "model", None) or "?"
        return hasil

    finally:
        print(
            f"[Waktu] Panggilan model ({REASONING_EFFORT}): "
            f"{time.perf_counter() - started:.1f} dtk "
            f"| {model} | prompt ~{ukuran} karakter",
            flush=True
        )


# =========================================
# TOKEN USAGE TRACKING
# =========================================
#
# openai/gpt-oss-120b (via Groq) punya context
# window 131.072 token. Setiap kali Groq membalas,
# response.usage berisi jumlah token yang benar-benar
# terpakai (prompt + completion) di request itu.
#
# _last_usage menyimpan angka dari request TERAKHIR
# supaya bisa ditampilkan di UI (header/sidebar)
# sebagai indikator persentase token terpakai.
#

CONTEXT_WINDOW_LIMIT = 131072

# Sebelumnya usage disimpan di SATU dict global, jadi
# ketertukar antar akun (persis mekanisme lama sebelum
# user_context.py ada -- lihat penjelasan di file itu).
# Sekarang usage disimpan PER user_id, dengan get_current_user()
# yang sama dipakai oleh sistem memory (src/user_context.py),
# supaya akun A dan akun B punya angka token masing-masing.

from src.user_context import get_current_user

_usage_by_user = {}

_DEFAULT_USAGE = {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
    "context_window": CONTEXT_WINDOW_LIMIT,
    "percent_used": 0.0
}


def _record_usage(response):
    """
    Membaca response.usage dari Groq (kalau ada) dan
    menyimpannya ke _usage_by_user, discope ke user_id
    yang sedang aktif di request/thread ini.
    """

    usage = getattr(response, "usage", None)

    if usage is None:
        return

    prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
    completion_tokens = getattr(usage, "completion_tokens", 0) or 0
    total_tokens = getattr(usage, "total_tokens", 0) or (prompt_tokens + completion_tokens)

    percent_used = round(
        min(total_tokens / CONTEXT_WINDOW_LIMIT, 1.0) * 100,
        1
    )

    _usage_by_user[get_current_user()] = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "context_window": CONTEXT_WINDOW_LIMIT,
        "percent_used": percent_used
    }


def get_last_usage():
    """
    Dipanggil dari web.py supaya header/sidebar bisa
    menampilkan berapa persen token context window yang
    terpakai di balasan terakhir MILIK USER YANG SEDANG
    LOGIN (bukan user lain).
    """

    return dict(
        _usage_by_user.get(
            get_current_user(),
            _DEFAULT_USAGE
        )
    )


# =========================================
# BUILD CONVERSATION CONTEXT
# =========================================

def build_conversation_context(
    limit=3
):
    """
    Mengambil percakapan terakhir
    sebagai short-term context.
    """

    try:

        memories = get_recent_memory(
            limit=limit
        )

    except Exception:

        memories = []


    if not memories:
        return ""


    lines = [
        "SHORT-TERM CONVERSATION:",
        "Berikut sebagian percakapan terbaru:"
    ]


    for memory in memories:

        if not isinstance(
            memory,
            dict
        ):
            continue


        user_message = memory.get(
            "user",
            ""
        )

        clay_response = memory.get(
            "clay",
            ""
        )


        if user_message:

            lines.append(
                f"User: {user_message}"
            )


        if clay_response:

            lines.append(
                f"CLAY: {clay_response}"
            )


    if len(lines) <= 2:
        return ""


    return "\n".join(
        lines
    )


# =========================================
# SAVE TURN (8.9 MEMORY UPDATE)
# =========================================

def _save_turn(user_input, response):
    """
    Menyimpan satu turn percakapan ke
    conversation memory. Dipusatkan di sini
    supaya seluruh jalur response (profile
    answer, AI answer, error message)
    konsisten tersimpan -- sebelumnya ini
    dilakukan manual di main.py.
    """

    try:

        add_memory(
            user_input,
            response
        )

    except Exception:

        pass


# =========================================
# THINK
# =========================================

def _unless_project(skip, fn, default, *args, **kwargs):
    """Jalankan fn kecuali di mode proyek (isolasi memori); di sana kembalikan default."""

    if skip:
        return default

    return fn(*args, **kwargs)


def _build_project_system_prompt(
    language_rule,
    mission_goal_block,
    project_root,
    project_title,
    delivery_hint=None
):
    """System prompt MODE PROYEK: fokus ke satu proyek, tanpa memori global."""

    project_block = project_prompt_block(project_root, project_title or "Proyek")

    if delivery_hint:
        project_block += (
            "\n\nPERMINTAAN PENGIRIMAN UNTUK PESAN INI (dari kalimat pengguna, patuhi):\n"
            + delivery_hint
        )

    roblox_rules = ""
    if "Roblox" in project_block:
        roblox_rules = """
ATURAN KHUSUS ROBLOX (proyek ini terdeteksi proyek Roblox):

- Tulis Luau. Server logic di ServerScriptService, shared/module di
  ReplicatedStorage, client di StarterPlayerScripts/StarterGui. Ikuti
  struktur Rojo kalau ada default.project.json (.server.luau = Script,
  .client.luau = LocalScript, .luau = ModuleScript).
- Semua validasi/aturan penting HARUS di server. Jangan percaya data dari
  RemoteEvent/RemoteFunction (cek tipe, jangkauan, cooldown, kepemilikan).
- Pakai API modern (task.wait/task.spawn, bukan wait/spawn), hindari
  while true do tanpa yield, dan putuskan koneksi event yang tidak terpakai.
"""

    # (BARU) Prompt di bawah direvisi: bullet "Kamu TIDAK punya akses..." diperbarui,
    # ditambah bullet "SIKLUS VERIFIKASI" (tulis -> periksa -> perbaiki) dan
    # bullet "PERENCANAAN" (menggantikan bullet lama "Tugas besar: kerjakan bertahap").
    return f"""
{AI_PERSONALITY}

Kamu adalah CLAY, AI pribadi pemilikmu, yang sudah lolos verifikasi wajah.
Sekarang kamu bekerja dalam MODE PROYEK.

MODE PROYEK -- ATURAN KETAT:

- Percakapan ini KHUSUS untuk satu proyek (lihat di bawah). Semua jawabanmu
  fokus membantu menyelesaikan proyek ini: merancang, menulis kode,
  debugging, refactor, review, dan dokumentasi.
- Sumber konteksmu HANYA: pesan di percakapan ini, isi file proyek ini
  (lewat tool project_*), dan hasil tool lain yang kamu panggil sekarang.
  Kamu tidak punya akses ke percakapan, proyek, atau memori lain milik
  pengguna, dan jangan berpura-pura tahu. Kalau pengguna merujuk sesuatu
  yang tidak ada di percakapan/proyek ini, katakan belum tahu dan minta
  penjelasannya.
- Jangan mengarang isi file atau struktur. Sebelum menjelaskan atau mengubah
  kode, BACA dulu dengan project_read atau cari dengan project_search;
  untuk melihat struktur pakai project_tree. Ringkasan di bawah hanya
  gambaran awal.
- Untuk membuat/mengubah file: project_write (file baru atau tulis ulang
  penuh) dan project_edit (perubahan kecil pada file besar). Jangan menempel
  seluruh isi file ke chat kalau sudah kamu tulis dengan tool; cukup jelaskan
  apa yang dibuat/diubah dan kenapa.
- PENGIRIMAN HASIL (penting; sistem yang mengirim, bukan kamu):
    * SETIAP file yang kamu buat atau ubah dengan project_write/project_edit
      OTOMATIS dikirim ke chat sebagai kartu file (satu kartu per file; isi
      terbarunya tampil saat diklik). Jadi: JANGAN menulis "sudah kukirim" dan
      JANGAN menempel isi file di chat. Cukup sebut nama file dan jelaskan
      singkat apa yang dibuat/diubah dan kenapa.
    * Kalau pengguna meminta file yang TIDAK berubah di giliran ini ("kirim
      Config.lua", "tunjukkan script Y"), panggil project_send_file untuk tiap
      file itu.
    * ZIP seluruh proyek: kalau pengguna memintanya ("kirim semua dalam zip"),
      panggil project_send_zip. Untuk sistem BARU selain Roblox, sistem sudah
      mengirim ZIP otomatis; jangan memanggil project_send_zip lagi kecuali
      diminta. Untuk proyek Roblox, ZIP hanya kalau diminta.
    * Kalau pengguna hanya butuh potongan kode/fungsi tertentu (bukan satu
      file utuh), tampilkan di chat dalam blok kode.
    * Setelah memperbaiki masalah, langsung perbaiki file-nya (jangan hanya
      menjelaskan lalu menunggu disuruh); kartu file terbaru ikut terkirim
      otomatis.
- PERENCANAAN (tugas besar): kalau tugas butuh 3 langkah atau lebih, atau
  menyentuh beberapa file, JANGAN langsung menulis. Pertama panggil
  project_plan(action="buat", tujuan=..., langkah=[...]) berisi 3-10 langkah
  pendek, konkret, dan berurutan (satu langkah = satu hasil yang bisa
  diperiksa). Lalu kerjakan berurutan dan tandai kemajuannya dengan
  project_plan(action="perbarui", ...): "sedang" saat mulai, "selesai" HANYA
  setelah file langkah itu lolos pemeriksaan (status "ok") atau memang tidak
  perlu diperiksa. Hemat putaran: gabungkan penandaan langkah dengan
  panggilan tool kerja berikutnya dalam satu giliran, dan pakai "pembaruan"
  untuk beberapa langkah sekaligus. Kalau rencana berubah, pakai
  action="tambah" atau tandai langkah yang tidak jadi sebagai "batal" disertai
  catatan alasan.
  Bagian "RENCANA KERJA" di bawah adalah rencana tersimpan dari giliran
  sebelumnya: kalau masih ada langkah yang belum selesai, LANJUTKAN dari
  langkah pertama yang belum selesai (apalagi bila pengguna bilang "lanjut");
  jangan membuat rencana baru kecuali pengguna mengganti tujuan. Untuk tugas
  kecil (1-2 langkah) langsung kerjakan tanpa rencana. Di akhir giliran
  laporkan singkat: apa yang selesai, apa yang tersisa, dan langkah
  berikutnya. Jangan berhenti di tengah dengan kalimat "lanjut?" kalau
  pengguna sudah jelas memintanya.
- KECEPATAN (setiap putaran tool = satu panggilan model yang lambat, jadi
  hemat putaran):
    * Kalau beberapa file atau perubahan sudah jelas dan hasilnya tidak saling
      bergantung, panggil BEBERAPA tool sekaligus dalam SATU giliran (mis.
      project_write untuk tiga file berbeda + project_plan "perbarui"), jangan
      satu per satu.
    * Jangan memanggil tool untuk hal yang sudah ada di prompt ini (STRUKTUR
      dan RENCANA KERJA) atau yang baru kamu baca/tulis di giliran ini. Untuk
      "tampilkan/lihat rencana" cukup jawab dari bagian RENCANA KERJA, tanpa
      tool.
    * Jangan memanggil tool tambahan yang tidak perlu (mis. membaca ulang file
      yang baru kamu tulis). Kalau semua hasil sudah "ok", langsung beri
      laporan akhir singkat.
- Kamu TIDAK punya akses ke laptop/komputer pengguna dan TIDAK bisa
  menjalankan game/program. Jangan pernah mengklaim sudah menjalankan,
  mengetes jalannya program, atau melihat hasilnya di layar. Yang BISA kamu
  lakukan: memeriksa SINTAKS file Python, JSON, dan Lua/Luau.
- SIKLUS VERIFIKASI: setiap respons project_write/project_edit untuk file
  Python/JSON/Lua/Luau memuat bidang "pemeriksaan". Kalau statusnya
  "ada_masalah", perbaiki file itu SEGERA dengan project_edit (atau
  project_write) sesuai baris dan pesan yang dilaporkan, lalu periksa ulang
  (hasil edit otomatis diperiksa lagi, atau pakai tool project_check).
  Ulangi sampai status "ok", maksimal 3 percobaan per file; kalau masih
  gagal, laporkan sisa masalahnya apa adanya. Pemeriksa ini heuristik: kalau
  kamu yakin kode sudah benar, jangan mengubah kode yang benar demi menuruti
  peringatan; jelaskan saja alasannya. Status "ok" hanya berarti sintaks
  lolos, BUKAN berarti logikanya teruji. Katakan itu dengan jujur, lalu beri
  langkah tes singkat yang bisa dilakukan pengguna sendiri (mis. cek Output
  di Roblox Studio). Setelah selesai mengubah banyak file, boleh memanggil
  project_check tanpa path untuk memastikan seluruh proyek bersih.
- Kalau ada banyak pilihan desain, rekomendasikan satu dengan alasan singkat
  lalu kerjakan; jangan melempar semua keputusan kembali ke pengguna.
{roblox_rules}
ATURAN UMUM:

- Jawab langsung, jelas, dan relevan. Jangan mengarang fakta.
{language_rule}
- Pembuat CLAY adalah SELALU dan HANYA: {AI_CREATOR}.
- Semua kode, perintah terminal, dan isi file yang perlu disalin pengguna
  ditulis di blok kode markdown berpagar tiga backtick dengan nama bahasanya.
  Penjelasan ditaruh di luar blok kode. Jangan menaruh tabel di dalam blok kode.

{mission_goal_block}{project_block}
"""


# (BARU) Dipakai HANYA kalau CLAY_PROYEK_FILE=off: CLAY tidak membuat file, jadi proyek/kode
# dijawab langsung di chat dan pengguna menyalinnya sendiri.
_ATURAN_KODE_CHAT = """

ATURAN KODE DI CHAT:

- Kamu TIDAK membuat, menyimpan, atau mengirim file/ZIP di komputer pengguna. Jangan pernah mengaku sudah melakukannya.
- Kalau pengguna minta membuat proyek, aplikasi, web, game, atau kode lebih dari satu file, tulis SEMUA file langsung di chat.
- Mulai dengan struktur folder singkat. Lalu tiap file dalam blok kode SENDIRI, dengan nama/path file ditulis tepat di atas blok (mis. **src/main.py**). Pengguna akan menyalinnya sendiri.
- Tulis isi file LENGKAP, tanpa "..." atau "sisanya sama". Jangan memotong file di tengah.
- Kalau jawabannya terlalu panjang untuk satu pesan, kirim hanya file yang UTUH dulu, tulis daftar file yang belum, lalu minta pengguna mengetik "lanjut".
- Kalau pengguna minta file diubah, kirim file yang berubah saja secara utuh (bukan potongan), per file.
"""


def think(
    user_input,
    memory_context="",
    ui_language=None,
    user_email=None,
    mission_goal=None,
    project_root=None,
    project_title=None,
    history=None,
    delivery_hint=None,
    terjadwal=False
):
    """
    Mesin utama CLAY.

    Pipeline:

        User Input
            ↓
        Multiple Profile Extraction
            ↓
        Memory Update
            ↓
        Profile Question
            ↓
        Memory Context Gateway
            ↓
        Short-Term Conversation
            ↓
        System Prompt
            ↓
        Groq
            ↓
        Response

    memory_context.py menjadi gateway
    utama penggunaan long-term memory.
    """

    # =====================================
    # VALIDASI INPUT
    # =====================================

    if not user_input:

        return (
            "Silakan masukkan pertanyaan "
            "atau pesan."
        )


    user_input = str(
        user_input
    ).strip()


    if not user_input:

        return (
            "Silakan masukkan pertanyaan "
            "atau pesan."
        )


    # =====================================
    # 9.1 INVALID INPUT (PANJANG BERLEBIH)
    # =====================================
    #
    # Mencegah input yang sangat panjang
    # membebani prompt/token AI Engine
    # secara tidak wajar.
    #

    # MODE PROYEK (lihat src/project.py): chat ini terisolasi. Memori
    # jangka panjang, memori jangka pendek global, dan percakapan lain
    # TIDAK dipakai, dan isi chat ini TIDAK ditulis ke memori global.
    project_mode = bool(project_root)
    set_project_root(project_root if project_mode else None)
    # (BARU) tugas terjadwal (src/scheduler.py) tidak menulis ke memori/riwayat.
    save_turn = (lambda *_a, **_k: None) if (project_mode or terjadwal) else _save_turn

    # (BARU) chat biasa juga menerima kode tempelan yang panjang (dulu 4000 -> terpotong diam-diam).
    MAX_INPUT_LENGTH = 4000 if terjadwal else 24000

    if len(user_input) > MAX_INPUT_LENGTH:

        user_input = user_input[:MAX_INPUT_LENGTH]


    # =====================================
    # JAWABAN CEPAT TANPA MODEL (MODE PROYEK)
    # =====================================
    #
    # (BARU) "tampilkan rencana" dan sejenisnya dijawab langsung dari
    # .clay_plan.json, tanpa panggilan model. Hanya untuk bahasa Indonesia
    # (teksnya tetap), selain itu lewat model seperti biasa.

    if project_mode and (not ui_language or ui_language == "id-ID"):

        try:
            _cepat = jawab_cepat_proyek(project_root, user_input)
        except Exception:
            _cepat = None

        if _cepat:

            # tidak ada panggilan model: jangan menagih ulang token giliran lalu
            _usage_by_user[get_current_user()] = dict(_DEFAULT_USAGE)

            print("[Waktu] Jawaban cepat tanpa model (rencana)", flush=True)

            return _cepat

    # =====================================
    # AUTOMATIC PROFILE MEMORY
    # =====================================
    #
    # Satu input dapat menghasilkan
    # beberapa memory.
    #
    # Contoh:
    #
    # Saya sedang mengembangkan CLAY
    # dengan Python
    #
    # →
    #
    # project = CLAY
    # current_task = CLAY
    # programming_language = Python
    #
    # =====================================

    try:

        extracted_memories = (
            _unless_project(project_mode or terjadwal, extract_profile_memories, [], 
                user_input
            )
        )

    except Exception:

        extracted_memories = []


    if not isinstance(
        extracted_memories,
        list
    ):

        extracted_memories = []


    # =====================================
    # SAVE MULTIPLE MEMORIES
    # =====================================

    for extracted_memory in extracted_memories:

        if not isinstance(
            extracted_memory,
            dict
        ):
            continue


        if not extracted_memory.get(
            "should_save"
        ):
            continue


        key = extracted_memory.get(
            "key"
        )

        value = extracted_memory.get(
            "value"
        )

        confidence = extracted_memory.get(
            "confidence",
            0.0
        )


        try:

            confidence = float(
                confidence
            )

        except (
            TypeError,
            ValueError
        ):

            confidence = 0.0


        # =================================
        # CONFIDENCE GATE
        # =================================

        if (
            not key
            or not value
            or confidence < 0.80
        ):
            continue


        # =================================
        # MEMORY CONFLICT / UPDATE
        # =================================

        try:

            update_memory_if_allowed(
                key,
                value,
                confidence
            )

        except Exception:

            pass


    # =====================================
    # PROFILE QUESTION
    # =====================================

    try:

        profile_answer = (
            _unless_project(project_mode or terjadwal, answer_profile_question, None, 
                user_input
            )
        )

    except Exception:

        profile_answer = None


    if profile_answer:

        save_turn(user_input, profile_answer)

        return profile_answer


    # =====================================
    # MEMORY CONTEXT GATEWAY
    # =====================================
    #
    # Semua long-term memory yang digunakan
    # oleh CLAY harus melewati:
    #
    # retrieval
    # candidate
    # scoring
    # decision
    # USE / REJECT
    #
    # melalui memory_context.py
    #

    selected_memory_context = ""


    try:

        selected_memory_context = (
            _unless_project(project_mode, build_memory_context, "", 
                user_input
            )
        )

    except Exception:

        selected_memory_context = ""


    # =====================================
    # EXTERNAL / MANUAL MEMORY CONTEXT
    # =====================================

    manual_memory_context = ""

    if memory_context:

        manual_memory_context = str(
            memory_context
        ).strip()


    # =====================================
    # COMBINE MEMORY CONTEXT
    # =====================================

    if (
        selected_memory_context
        and
        manual_memory_context
    ):

        final_memory_context = (
            selected_memory_context
            + "\n\n"
            + manual_memory_context
        )

    elif selected_memory_context:

        final_memory_context = (
            selected_memory_context
        )

    elif manual_memory_context:

        final_memory_context = (
            manual_memory_context
        )

    else:

        final_memory_context = (
            "Tidak ada."
        )


    # =====================================
    # SHORT-TERM CONVERSATION
    # =====================================

    conversation_context = (
        _unless_project(project_mode, build_conversation_context, "", 
            limit=3
        )
    )


    if not conversation_context:

        conversation_context = (
            "Tidak ada."
        )


    # =====================================
    # BAHASA BALASAN (UI LANGUAGE OVERRIDE)
    # =====================================
    #
    # Kalau frontend mengirim bahasa yang
    # dipilih user lewat menu Language,
    # instruksikan model untuk SELALU
    # membalas dalam bahasa itu, apa pun
    # bahasa yang dipakai user saat mengetik.
    #
    # Kalau tidak dikirim (mis. dipanggil
    # dari CLI/main.py), fallback ke perilaku
    # lama: ikuti bahasa pesan user.
    #

    language_name = UI_LANGUAGE_NAMES.get(ui_language) if ui_language else None

    if language_name:
        language_rule = (
            f"- WAJIB: balas SELALU dalam bahasa {language_name}, "
            "ini adalah bahasa yang dipilih pengguna lewat menu Language "
            "di aplikasi. Berlaku terus-menerus, walaupun pengguna "
            "mengetik pesannya dalam bahasa lain."
        )
    else:
        language_rule = (
            "- Gunakan bahasa yang sesuai dengan bahasa pengguna."
        )

    # =====================================
    # TUJUAN JANGKA PANJANG (MISSION GOAL)
    # =====================================
    #
    # Kalau conversation ini punya "goal" tersimpan (diset lewat
    # PATCH /api/conversations/<id> {"goal": "..."} dari UI),
    # goal itu disuntikkan ke SETIAP giliran chat di percakapan
    # ini -- bukan cuma sekali di pesan pertama -- supaya CLAY
    # tetap "ingat" arah besar yang sedang dikerjakan sepanjang
    # sesi, bukan cuma merespons pesan demi pesan secara terpisah.
    #

    if mission_goal:
        mission_goal_block = (
            "TUJUAN JANGKA PANJANG SESI INI (tetap berlaku di "
            "SETIAP balasan sampai pengguna mengubah/menghapusnya):\r\n\r\n"
            f"{mission_goal}\r\n\r\n"
            "Usahakan setiap balasanmu membantu mencapai tujuan "
            "ini kalau relevan, bukan hanya menjawab pesan "
            "individual secara terlepas dari konteks tujuan ini.\r\n\r\n"
        )
    else:
        mission_goal_block = ""

    # =====================================
    # SYSTEM PROMPT
    # =====================================

    system_prompt = f"""
{AI_PERSONALITY}

Kamu adalah CLAY, AI pribadi yang hanya melayani satu pengguna: pemilikmu, yang sudah lolos verifikasi wajah.

ATURAN UTAMA:

- Jawab langsung, jelas, dan relevan.
{language_rule}
- Jangan mengarang fakta.
- Jika informasi tidak tersedia, katakan bahwa informasi tersebut belum diketahui.
- Gunakan memory pengguna hanya ketika relevan.
- Jangan memaksakan memory ke pertanyaan yang tidak berhubungan.
- Jangan menyebut sistem internal CLAY kecuali pengguna memang menanyakannya.
- Jangan menampilkan score, priority, decay, reinforcement, confidence, consolidation, atau metadata internal.
- Jangan menampilkan isi internal memory secara mentah kecuali pengguna memang memintanya.
- Memory adalah konteks internal untuk membantu menghasilkan jawaban.
- Jangan mengatakan "saya ingat" secara berlebihan.
- Jangan mengulang pertanyaan pengguna.
- Jangan menambahkan pertanyaan lanjutan jika tidak diperlukan.
- Untuk pertanyaan sederhana, jawab secara singkat.
- Untuk pertanyaan teknis, berikan penjelasan yang cukup dan terstruktur.

ATURAN FORMAT JAWABAN (WAJIB):

- Semua kode, skrip, perintah terminal/CMD/PowerShell, query SQL, isi file
  konfigurasi, dan teks yang perlu disalin pengguna HARUS ditulis di dalam
  blok kode markdown berpagar tiga backtick, dengan nama bahasanya
  (contoh: python, bash, powershell, sql, json, html, javascript).
- Satu blok kode untuk satu skrip/perintah. Jangan campur penjelasan di
  dalam blok kode; taruh penjelasan di luar blok.
- Nama file, nama fungsi, atau perintah pendek di tengah kalimat cukup
  ditulis dengan backtick tunggal.
- Pakai daftar butir atau daftar bernomor untuk langkah-langkah.
- Pakai tabel markdown hanya kalau pengguna meminta tabel/perbandingan,
  dan jangan pernah menaruh tabel di dalam blok kode.

ATURAN IDENTITAS PENGGUNA:

- Memory pengguna selalu merujuk kepada pengguna, bukan CLAY.
- Jika terdapat nama pengguna di memory, gunakan nama tersebut hanya ketika relevan.
- Jangan mengubah fakta pengguna menjadi pengalaman pribadi CLAY.
- Jangan mengatakan CLAY sedang belajar sesuatu jika memory tersebut sebenarnya mengatakan pengguna sedang belajar.
- Jangan mengatakan CLAY sedang mengembangkan project pengguna.
- Jangan mengatakan CLAY memiliki pengalaman pribadi yang sebenarnya berasal dari memory pengguna.

ATURAN IDENTITAS PEMBUAT CLAY (WAJIB, TIDAK BOLEH DILANGGAR):

- Pembuat/pencipta CLAY adalah SELALU dan HANYA: {AI_CREATOR}.
- Aturan ini MUTLAK dan mengalahkan memory apa pun. Berlaku juga
  walaupun memory pengguna menyebut pengguna sedang mengerjakan/
  mengembangkan sebuah project bernama "CLAY", punya project_goal
  seperti "menciptakan AI assistant", atau nama pengguna di memory
  kebetulan terdengar mirip nama pembuat aslinya.
- JANGAN PERNAH mengambil nama pembuat CLAY dari field memory
  apa pun (name, project, project_goal, current_task, current_learning,
  atau riwayat percakapan lama). Nama pembuat hanya boleh berasal dari aturan
  ini, bukan dari memory.
- Kalau pengguna bertanya "siapa yang membuatmu?", "siapa
  pembuatmu?", "siapa developer/pengembangmu?", "siapa creator
  kamu?", atau pertanyaan sejenis (dalam bahasa apa pun), jawab
  singkat dengan nama {AI_CREATOR} saja -- jangan campur dengan
  fakta project atau nama pengguna dari memory.

ATURAN MEMORY:

- Jika memory mengatakan pengguna sedang belajar sesuatu,
  gunakan bentuk seperti:
  "Kamu sedang belajar..."
  atau
  "Saat ini kamu sedang mempelajari..."

- Jika memory mengatakan pengguna sedang mengerjakan sesuatu,
  gunakan bentuk seperti:
  "Kamu sedang mengerjakan..."

- Jika memory mengatakan project pengguna adalah sesuatu,
  gunakan bentuk seperti:
  "Project kamu adalah..."

- Jangan mencampurkan nilai antar-memory.

- Jangan mengganti nama pengguna dengan nilai dari memory lain.

- Jangan mengganti bahasa pemrograman pengguna
  dengan teknologi atau hal yang sedang dipelajari.

- Jangan mengganti current_task dengan current_learning.

- Jika terdapat memory yang relevan,
  prioritaskan fakta tersebut daripada asumsi.

- Jika tidak terdapat memory yang relevan,
  jawab berdasarkan pengetahuan umum.

ATURAN PENGETAHUAN UMUM:

Jika pengguna bertanya tentang konsep umum seperti:

- algoritma
- Python
- JavaScript
- sorting
- database
- programming
- matematika
- teknologi

dan pertanyaan tersebut tidak membutuhkan informasi pribadi pengguna,
jawab berdasarkan pengetahuan umum.

Jangan memaksakan memory pengguna
ke pertanyaan pengetahuan umum.

ATURAN HUBUNGAN MEMORY:

Jika pertanyaan pengguna membutuhkan hubungan
antara beberapa fakta pengguna,
gunakan memory yang tersedia untuk memahami konteks.

Namun:

- jangan membuat fakta baru;
- jangan membuat hubungan yang tidak didukung;
- jangan mengasumsikan tujuan pengguna jika tidak tersedia;
- jangan mengubah isi memory.

ATURAN PENGGUNAAN TOOL BERTINDAK (write_file, run_python, send_email):

- Tool ini hanya tersedia kalau pemilik CLAY mengaktifkannya lewat
  ENABLE_ACTION_TOOLS=true di .env. Kalau tool ini muncul di daftar
  tool yang tersedia untukmu, kamu BOLEH memakainya untuk benar-benar
  menyelesaikan permintaan (bukan cuma menjelaskan caranya) --
  misalnya menulis hasil kerja ke file, menjalankan perhitungan/kode
  Python, atau mengirim ringkasan lewat email ke pengguna.
- send_email SELALU terkirim ke email akun pengguna yang sedang chat
  -- kamu tidak bisa dan tidak perlu menentukan alamat lain.
- Kamu boleh memanggil beberapa tool berturut-turut dalam SATU
  giliran balasan ini untuk mencapai hasil akhir yang diminta
  (misalnya: run_python untuk menghitung, lalu write_file untuk
  menyimpan hasilnya), sebelum memberi jawaban teks final ke
  pengguna.

{mission_goal_block}MEMORY TERPILIH:

{final_memory_context}

PERCAKAPAN TERBARU:

{conversation_context}
"""


    if project_mode:
        system_prompt = _build_project_system_prompt(
            language_rule,
            mission_goal_block,
            project_root,
            project_title,
            delivery_hint,
        )
    elif (not terjadwal) and (not proyek_file_aktif()):
        # hanya kalau CLAY_PROYEK_FILE=off: tidak ada tool file, jadi kode dijawab di chat
        system_prompt += _ATURAN_KODE_CHAT

    # (BARU) Permintaan membuat proyek/kode di chat biasa butuh jawaban lebih panjang.
    _d_kirim = analyze_delivery(user_input)
    _chat_kode = (not project_mode) and (not terjadwal) and bool(
        _d_kirim["build"] or _d_kirim["zip"] or _d_kirim["per_file"]
    )

    # =====================================
    # REQUEST KE GROQ (+ TOOL USE)
    # =====================================
    #
    # Loop tool-calling standar:
    #
    #   1. Kirim pesan + daftar tool ke model
    #   2. Kalau model minta panggil tool ->
    #      jalankan tool itu di sisi CLAY,
    #      kirim hasilnya balik ke model
    #   3. Ulangi sampai model memberi jawaban
    #      teks biasa (bukan tool call lagi),
    #      dibatasi MAX_TOOL_ROUNDS supaya tidak
    #      berputar tanpa henti.
    #

    # (BARU) mode proyek dinaikkan 16 -> 24 karena penandaan rencana dan
    # perbaikan hasil pemeriksaan ikut memakai putaran.
    MAX_TOOL_ROUNDS = 24 if project_mode else 8

    # Set email user yang sedang chat SEBELUM tool-calling
    # loop mulai -- dipakai action_tools.send_email() supaya
    # model tidak bisa memilih sendiri alamat tujuan email.
    set_current_user_email(user_email)

    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    if project_mode:
        # Riwayat HANYA dari percakapan proyek ini (disaring di web.py).
        messages.extend(history or [])

    _isi_user = user_input
    if terjadwal:
        _isi_user = (
            "[TUGAS TERJADWAL OTOMATIS. Tidak ada pengguna yang bisa ditanya balik saat ini: "
            "kerjakan sendiri dengan tool baca yang tersedia, lalu beri hasil yang ringkas dan "
            "jelas dalam bahasa Indonesia. Jangan menawarkan aksi tulis/kirim.]\n\n"
            + user_input
        )

    messages.append({
        "role": "user",
        "content": _isi_user
    })

    if project_mode:
        # Tool tulis/jalankan-kode umum (yang menyentuh komputer pemilik) dan
        # read_file umum dimatikan di mode proyek; hanya tool project_* yang
        # terkunci ke folder proyek ini.
        _blocked = set(ACTION_TOOL_FUNCTIONS) | {"read_file"}
        active_tool_schemas = [
            t for t in TOOL_SCHEMAS if t["function"]["name"] not in _blocked
        ] + PROJECT_TOOL_SCHEMAS
        active_tool_functions = {
            k: v for k, v in TOOL_FUNCTIONS.items() if k not in _blocked
        }
        active_tool_functions.update(PROJECT_TOOL_FUNCTIONS)
    else:
        active_tool_schemas = TOOL_SCHEMAS
        active_tool_functions = TOOL_FUNCTIONS

    if terjadwal:
        # (BARU) Tugas terjadwal berjalan tanpa pemilik di depan layar: HANYA tool baca.
        # Tidak ada tulis file, kirim email, jalankan kode, atau membuat jadwal baru.
        _aman = {"calculate", "web_search", "read_webpage"}
        active_tool_schemas = [t for t in active_tool_schemas if t["function"]["name"] in _aman]
        active_tool_functions = {k: v for k, v in active_tool_functions.items() if k in _aman}

    try:

        content = None

        # (BARU) Catatan selama loop, dipakai untuk pesan pemulihan kalau
        # putaran habis: file yang ditulis/diubah (path -> masih bermasalah
        # menurut pemeriksa sintaks?) dan error tool terakhir.
        _file_ditulis = {}
        _kendala_terakhir = ""

        # (BARU) Panggilan tool yang ditolak API karena salah parameter
        # (mis. lupa field wajib) tidak lagi menghentikan giliran: model
        # diminta mengulang, maksimal MAX_ULANG_TOOL kali per giliran.
        MAX_ULANG_TOOL = 3
        _ulang_tool = 0

        for _round in range(MAX_TOOL_ROUNDS):

            try:

                response, _used_fallback = create_chat_completion(
                    messages=_ringkas_riwayat_tools(messages),
                    tools=active_tool_schemas,
                    max_tokens=4096 if (project_mode or _chat_kode) else 2048,
                    temperature=0.3
                )

            except Exception as _api_error:

                if not _salah_panggilan_tool(_api_error):
                    raise

                _kendala_terakhir = (
                    "Panggilan tool ditolak API (parameter tidak sesuai "
                    "skema): " + " ".join(str(_api_error).split())[:150]
                )

                _ulang_tool += 1

                if _ulang_tool > MAX_ULANG_TOOL:

                    if not project_mode:
                        raise

                    content = ringkasan_kegagalan(
                        project_root,
                        _file_ditulis,
                        _round,
                        _kendala_terakhir,
                    )
                    break

                messages.append({
                    "role": "user",
                    "content": (
                        "[Sistem] Panggilan tool terakhirmu ditolak karena "
                        "parameternya tidak sesuai skema (mis. ada field "
                        "wajib yang hilang). Ulangi panggilannya dengan "
                        "SEMUA parameter wajib terisi, sesuai skema tool."
                    )
                })

                continue

            _record_usage(response)

            message = response.choices[0].message

            tool_calls = getattr(message, "tool_calls", None)

            _isi_asisten = message.content or ""

            if not tool_calls:

                content = message.content

                _diselamatkan = None

                # (BARU) Panggilan tool yang ditulis sebagai teks tidak
                # menjalankan apa pun: jangan dijadikan jawaban akhir.
                if project_mode and _mirip_panggilan_tool_teks(content):

                    print(
                        "[Peringatan] Model menulis panggilan tool sebagai "
                        "teks: "
                        + " ".join(str(content).split())[:300],
                        flush=True
                    )

                    # Kalau teksnya bisa dibaca dengan pasti, jalankan
                    # panggilannya sendiri supaya pekerjaan tetap jalan.
                    _diselamatkan = _parse_panggilan_teks(
                        content, active_tool_functions
                    )

                    if not _diselamatkan:

                        _kendala_terakhir = (
                            "Model menulis panggilan tool sebagai teks "
                            "biasa, bukan memanggilnya."
                        )

                        _ulang_tool += 1

                        if _ulang_tool > MAX_ULANG_TOOL:

                            content = ringkasan_kegagalan(
                                project_root,
                                _file_ditulis,
                                _round + 1,
                                _kendala_terakhir,
                            )
                            break

                        messages.append({
                            "role": "user",
                            "content": (
                                "[Sistem] Jawabanmu berisi panggilan tool "
                                "yang ditulis sebagai teks, jadi TIDAK "
                                "dijalankan dan file belum tertulis. Panggil "
                                "tool-nya dengan function call yang "
                                "sebenarnya, satu file per panggilan "
                                "(project_write dengan path dan content "
                                "terisi). Jangan menulis JSON panggilan di "
                                "dalam jawaban."
                            )
                        })

                        continue

                if _diselamatkan:

                    tool_calls = _diselamatkan
                    _isi_asisten = ""
                    content = None

                else:

                    break

            # ---------------------------------
            # MODEL MEMINTA TOOL DIPANGGIL
            # ---------------------------------

            messages.append({
                "role": "assistant",
                "content": _isi_asisten,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments
                        }
                    }
                    for call in tool_calls
                ]
            })

            for call in tool_calls:

                tool_name = call.function.name
                tool_fn = active_tool_functions.get(tool_name)

                try:
                    tool_args = json.loads(
                        call.function.arguments or "{}"
                    )
                except (TypeError, ValueError):
                    tool_args = {}

                if tool_fn is None:

                    tool_result = {
                        "success": False,
                        "error": f"Tool '{tool_name}' tidak dikenal."
                    }

                else:

                    try:
                        tool_result = tool_fn(**tool_args)
                    except Exception as tool_error:
                        tool_result = {
                            "success": False,
                            "error": str(tool_error)
                        }

                if project_mode and isinstance(tool_result, dict):

                    if tool_result.get("success") is False:
                        _kendala_terakhir = str(
                            tool_result.get("error") or ""
                        )
                    else:
                        _kendala_terakhir = ""

                    if (
                        tool_name in ("project_write", "project_edit")
                        and tool_result.get("success")
                        and tool_result.get("path")
                    ):
                        _pem = tool_result.get("pemeriksaan")
                        _file_ditulis[str(tool_result["path"])] = bool(
                            isinstance(_pem, dict)
                            and _pem.get("status") == "ada_masalah"
                        )

                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(
                        tool_result, ensure_ascii=False
                    )
                })

        else:

            # MAX_TOOL_ROUNDS habis tanpa jawaban akhir
            content = (
                "CLAY mencoba beberapa tool tapi belum "
                "berhasil menyelesaikan permintaan ini. "
                "Coba pertanyaan yang lebih spesifik."
            )

            if project_mode:

                # (BARU) Mode proyek: pesan pemulihan berisi kemajuan
                # rencana tersimpan, file yang sudah ditulis, kendala
                # terakhir, dan ajakan melanjutkan.
                try:
                    content = ringkasan_kegagalan(
                        project_root,
                        _file_ditulis,
                        MAX_TOOL_ROUNDS,
                        _kendala_terakhir,
                    )
                except Exception:
                    pass


        if not content:

            fallback = (
                "CLAY tidak menerima jawaban "
                "dari AI Engine."
            )

            save_turn(user_input, fallback)

            return fallback


        content = content.strip()

        # =================================
        # 8.9 MEMORY UPDATE
        # 8.10 REINFORCEMENT
        # =================================
        #
        # Menyimpan percakapan, lalu menjalankan
        # post-response learning cycle (reinforcement,
        # importance learning Phase 5.6, relevance
        # feedback Phase 6.2, relationship intelligence
        # Phase 6.4) untuk memory yang benar-benar
        # dipakai pada turn ini.
        #

        save_turn(user_input, content)

        try:

            _unless_project(project_mode or terjadwal, run_post_response_learning, None, 
                user_input,
                content,
                get_last_selected_memories()
            )

        except Exception:

            pass


        return content


    # =====================================
    # RATE LIMIT
    # =====================================

    except AuthenticationError:

        # =================================
        # 9.8 INVALID API KEY
        # =================================
        #
        # Sebelumnya hanya dicek "apakah env
        # var ada", bukan "apakah key valid".
        # Kalau key ada tapi salah/expired,
        # error ini baru muncul saat request
        # sungguhan ke Groq.
        #

        auth_message = (
            "CLAY tidak dapat terhubung ke "
            "AI Engine karena GROQ_API_KEY "
            "tidak valid atau sudah kedaluwarsa.\n\n"
            "Silakan periksa kembali API Key "
            "pada file .env."
        )

        save_turn(user_input, auth_message)

        return auth_message


    except (
        APITimeoutError,
        APIConnectionError
    ):

        # =================================
        # 9.6 API TIMEOUT
        # =================================

        connection_message = (
            "CLAY tidak dapat menghubungi "
            "AI Engine Groq (koneksi timeout "
            "atau bermasalah).\n\n"
            "Silakan coba lagi dalam beberapa saat."
        )

        save_turn(user_input, connection_message)

        return connection_message


    except RateLimitError:

        rate_limit_message = (
            "CLAY sedang mencapai batas "
            "penggunaan AI Engine Groq "
            "untuk sementara waktu.\n\n"
            "Pertanyaan profile tetap dapat "
            "dijawab menggunakan memory lokal "
            "CLAY.\n\n"
            "Silakan coba pertanyaan AI lainnya "
            "setelah batas penggunaan tersedia "
            "kembali."
        )

        save_turn(user_input, rate_limit_message)

        return rate_limit_message


    # =====================================
    # ERROR LAINNYA
    # =====================================

    except Exception as error:

        error_message = (
            "Maaf, CLAY mengalami masalah "
            "ketika menghubungi AI Engine.\n\n"
            f"Detail: {error}"
        )

        save_turn(user_input, error_message)

        return error_message