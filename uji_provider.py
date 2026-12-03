"""
uji_provider.py -- alat uji kecil untuk Gemini (versi 2, BARU)

Letakkan di folder CLAY (sejajar dengan folder src dan file .env), lalu:
    python uji_provider.py

Skrip ini TIDAK mengubah apa pun. Ia hanya membaca .env, mengirim pesan
pendek ke beberapa model Gemini, lalu (kalau berhasil) menguji juga apakah
model itu bisa dipakai bersama "tools" seperti yang dilakukan CLAY.
Kunci tidak pernah dicetak. Provider yang kuncinya kosong dilewati.
"""

import os
import time

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
MISTRAL_URL = "https://api.mistral.ai/v1"

# Batas tunggu per uji (detik)
BATAS_WAKTU = 25.0

# Tool palsu, hanya untuk menguji apakah model menerima "tools"
TOOL_UJI = [
    {
        "type": "function",
        "function": {
            "name": "cek_waktu",
            "description": "Mengembalikan waktu sekarang.",
            "parameters": {"type": "object", "properties": {}}
        }
    }
]


def buat_klien(env_key, base_url):
    """Buat klien OpenAI-compatible, atau None kalau key kosong."""

    kunci = os.getenv(env_key, "").strip()

    if not kunci:
        print(f"[{env_key}] DILEWATI: kosong di .env")
        return None

    return OpenAI(api_key=kunci, base_url=base_url)


def tampilkan_header_limit(error):
    """Cetak header batas/antrean dari error (kalau ada)."""

    respons = getattr(error, "response", None)
    header = getattr(respons, "headers", None)

    if not header:
        return

    for nama, nilai in header.items():
        if "limit" in nama.lower() or "retry" in nama.lower():
            print(f"    header {nama}: {nilai}")


def uji_chat(nama, klien, model, dengan_tools=False):
    """Kirim satu pesan pendek. Mengembalikan True kalau berhasil."""

    if klien is None:
        return False

    jenis = "tools" if dengan_tools else "chat "
    mulai = time.perf_counter()

    try:

        parameter = dict(
            model=model,
            messages=[{"role": "user", "content": "Balas satu kata: halo"}],
            max_tokens=200,
            timeout=BATAS_WAKTU
        )

        if dengan_tools:
            parameter["tools"] = TOOL_UJI
            parameter["tool_choice"] = "auto"

        respons = klien.chat.completions.create(**parameter)

        isi = respons.choices[0].message.content

        print(
            f"[{nama}] OK    {jenis} model={model} "
            f"({time.perf_counter() - mulai:.1f} dtk): {isi!r}"
        )

        return True

    except Exception as error:

        print(
            f"[{nama}] GAGAL {jenis} model={model}: "
            f"{type(error).__name__}: {str(error)[:300]}"
        )

        tampilkan_header_limit(error)

        return False


if __name__ == "__main__":

    print("=== UJI PROVIDER CLAY (v2) ===")

    gemini = buat_klien("GEMINI_API_KEY", GEMINI_URL)
    mistral = buat_klien("MISTRAL_API_KEY", MISTRAL_URL)

    # model Gemini yang diuji (BARU): beberapa kandidat sekaligus
    model_gemini = [
        "gemini-flash-latest",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
        "gemini-3.8-flash",
    ]

    for m in model_gemini:

        if uji_chat("Gemini", gemini, m):
            # BARU: kalau chat biasa berhasil, uji juga dengan tools
            uji_chat("Gemini", gemini, m, dengan_tools=True)

    uji_chat(
        "Mistral",
        mistral,
        os.getenv("MISTRAL_MODEL", "mistral-small-latest").strip()
    )

    print("=== SELESAI ===")