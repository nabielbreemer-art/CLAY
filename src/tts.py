"""
CLAY TEXT-TO-SPEECH (PIPER)
================================================
Modul ini menghasilkan audio suara CLAY (pria, Bahasa
Indonesia) memakai Piper TTS -- open-source, jalan LOKAL di
server. Ini menggantikan window.speechSynthesis di browser
(lihat web/templates/developer.html) yang sebelumnya cuma
menyediakan suara wanita untuk id-ID di kebanyakan perangkat
(terutama Android + Google TTS bawaan).

Keuntungan dibanding suara browser:
  - Suaranya PASTI pria, konsisten di semua device (tidak
    tergantung OS/browser user).
  - Jalan offline sepenuhnya -- tidak perlu API key atau
    koneksi ke pihak ketiga, tidak ada biaya per karakter.

Dipanggil dari endpoint POST /api/tts di src/web.py.

------------------------------------------------------------
SETUP (WAJIB dilakukan sekali sebelum fitur ini bisa jalan):
------------------------------------------------------------

1. Install package Python-nya (sudah ditambahkan di
   requirements.txt):

       pip install piper-tts

2. Unduh model suara "id_ID-news_tts-medium" (pria) dari
   Hugging Face -- 2 file yang dibutuhkan:

       id_ID-news_tts-medium.onnx
       id_ID-news_tts-medium.onnx.json

   Paling gampang lewat perintah bawaan piper (otomatis unduh
   ke folder models/ project ini):

       python -m piper.download_voices id_ID-news_tts-medium \
           --data-dir models --download-dir models

   (Kalau perintah di atas tidak menemukan voice tersebut di
   index Piper, unduh manual dari halaman berikut dan taruh
   kedua file ke folder models/ di root project CLAY:
   https://huggingface.co/rhasspy/piper-voices/tree/main/id/id_ID/news_tts/medium )

Struktur folder yang diharapkan:

    CLAY/
      models/
        id_ID-news_tts-medium.onnx
        id_ID-news_tts-medium.onnx.json
      src/
        tts.py   <-- file ini

------------------------------------------------------------
GAYA SUARA (VOICE_PRESETS)
------------------------------------------------------------

Piper resminya cuma punya SATU model suara Bahasa Indonesia
(id_ID-news_tts-medium, pria) -- tidak ada model kedua/ketiga
yang official untuk dipilih. Supaya dropdown suara di
Mode Voice Call tetap punya beberapa pilihan yang BENERAN
kedengaran beda (bukan cuma dekorasi), kita pakai parameter
sintesis Piper sendiri (SynthesisConfig) untuk bikin beberapa
"gaya bicara" dari model yang sama:

  - length_scale : kecepatan bicara (lebih besar = lebih lambat)
  - noise_scale   : variasi/ekspresi suara
  - noise_w_scale : variasi ritme bicara

Semua preset ini tetap suara PRIA yang sama, cuma tempo &
ekspresinya beda.
"""

import io
import os
import wave

from piper import PiperVoice, SynthesisConfig

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(PROJECT_ROOT, "models")
MODEL_PATH = os.path.join(MODELS_DIR, "id_ID-news_tts-medium.onnx")
CONFIG_PATH = MODEL_PATH + ".json"

# Voice di-cache di module-level supaya model ONNX (cukup berat)
# cuma dimuat SEKALI selama proses server hidup, bukan setiap kali
# ada request /api/tts.
_voice = None

# Preset gaya bicara. Key ini yang dikirim frontend lewat body
# {"voice": "<key>"} ke endpoint /api/tts (lihat dropdown
# #voiceSelect di web/templates/developer.html).
VOICE_PRESETS = {
    "normal": {
        "label": "CLAY -- Normal",
        "length_scale": 1.0,
        "noise_scale": 0.667,
        "noise_w_scale": 0.8,
    },
    "santai": {
        "label": "CLAY -- Santai",
        "length_scale": 1.15,
        "noise_scale": 0.75,
        "noise_w_scale": 0.9,
    },
    "energik": {
        "label": "CLAY -- Energik",
        "length_scale": 0.88,
        "noise_scale": 0.55,
        "noise_w_scale": 0.65,
    },
    "berwibawa": {
        "label": "CLAY -- Berwibawa",
        "length_scale": 1.08,
        "noise_scale": 0.45,
        "noise_w_scale": 0.55,
    },
}

DEFAULT_VOICE_STYLE = "normal"

# Kedalaman suara (pitch). Piper hanya punya SATU model Bahasa Indonesia dan
# suaranya terdengar kewanitaan. Supaya CLAY terdengar pria, audio hasilnya
# diputar pada sample rate lebih rendah (nada & karakter suara jadi lebih
# dalam dan berat), sambil bicaranya dipercepat setara supaya tempo tetap.
#
# Atur lewat .env:  CLAY_VOICE_DEPTH=0.82
#   1.0  = suara asli model (tanpa perubahan)
#   0.85 = sedikit lebih berat
#   0.80 = pria dewasa (default)
#   0.72 = sangat berat (mulai terdengar kurang jernih)
def voice_depth():
    try:
        value = float(os.getenv("CLAY_VOICE_DEPTH", "0.80").strip() or 0.80)
    except ValueError:
        value = 0.80

    return max(0.6, min(1.0, value))


def _get_voice():
    global _voice

    if _voice is not None:
        return _voice

    if not os.path.exists(MODEL_PATH) or not os.path.exists(CONFIG_PATH):
        raise FileNotFoundError(
            "Model suara Piper belum ada. Unduh 'id_ID-news_tts-medium' "
            f"(file .onnx + .onnx.json) dan taruh di folder: {MODELS_DIR}\n"
            "Lihat instruksi lengkap di bagian atas file src/tts.py."
        )

    _voice = PiperVoice.load(MODEL_PATH, config_path=CONFIG_PATH)
    return _voice


def synthesize_wav(text: str, style: str = DEFAULT_VOICE_STYLE) -> bytes:
    """
    Ubah teks menjadi audio WAV (bytes) pakai suara Piper yang diberatkan (lihat voice_depth),
    dengan gaya bicara sesuai `style` (lihat VOICE_PRESETS -- kalau
    key tidak dikenal, jatuh ke preset "normal").

    Dipanggil dari endpoint /api/tts di src/web.py. Kalau model
    belum diunduh, melempar FileNotFoundError dengan pesan yang
    jelas (ditangkap & dikembalikan sebagai error JSON di
    src/web.py, bukan bikin server crash).
    """

    text = (text or "").strip()
    if not text:
        return b""

    preset = VOICE_PRESETS.get(style, VOICE_PRESETS[DEFAULT_VOICE_STYLE])
    depth = voice_depth()

    voice = _get_voice()

    # length_scale dikali depth: bicara dipercepat, lalu diperlambat lagi oleh
    # sample rate yang diturunkan di bawah, jadi tempo akhirnya tetap sama.
    syn_config = SynthesisConfig(
        length_scale=preset["length_scale"] * depth,
        noise_scale=preset["noise_scale"],
        noise_w_scale=preset["noise_w_scale"],
    )

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        voice.synthesize_wav(text, wav_file, syn_config=syn_config)

    raw = buffer.getvalue()

    if depth >= 0.999:
        return raw

    # Tulis ulang WAV dengan sample rate lebih rendah -> nada lebih dalam.
    with wave.open(io.BytesIO(raw), "rb") as src:
        params = src.getparams()
        frames = src.readframes(src.getnframes())

    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setnchannels(params.nchannels)
        dst.setsampwidth(params.sampwidth)
        dst.setframerate(max(8000, int(params.framerate * depth)))
        dst.writeframes(frames)

    return out.getvalue()