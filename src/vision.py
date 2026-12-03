"""
CLAY VISION
================================================
Modul untuk "melihat" gambar yang dilampirkan user
di chat, memakai model multimodal Groq yang terpisah
dari model teks utama CLAY (lihat MODEL di src/brain.py).

Kenapa model terpisah?
Model utama CLAY ("openai/gpt-oss-120b") adalah model
TEKS SAJA, tidak bisa menerima input gambar. Untuk gambar,
Groq menyediakan model multimodal khusus yang menerima
gambar + teks sekaligus.

Alur:
    Gambar (base64) + pesan user
        -> VISION_MODEL (Groq, multimodal)
        -> deskripsi/jawaban tentang gambar (teks biasa)
        -> disisipkan ke pipeline think() di brain.py
           supaya tetap lewat memory, personality CLAY, dst.
"""

import base64

from groq import Groq

from src.brain import client  # reuse Groq client & api key yang sudah ada


# Model multimodal Groq (menerima gambar + teks).
# Maks 5 gambar / request, maks 20MB per gambar (per dokumentasi Groq).
VISION_MODEL = "qwen/qwen3.6-27b"

MAX_IMAGE_SIZE = 20 * 1024 * 1024  # 20 MB, sesuai batas Groq

_MIME_BY_EXTENSION = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class VisionError(Exception):
    """Dilempar kalau gambar gagal dibaca/dianalisis."""
    pass


def _guess_mime(filename):
    import os
    ext = os.path.splitext(filename or "")[1].lower()
    return _MIME_BY_EXTENSION.get(ext, "image/jpeg")


def describe_image(file_bytes, filename, user_message=""):
    """
    Kirim gambar ke model vision Groq, kembalikan deskripsi/jawaban
    dalam bentuk teks biasa.

    user_message (opsional): pesan/pertanyaan user terkait gambar
    ini (mis. "ini kenapa error?"). Kalau kosong, CLAY akan
    diminta mendeskripsikan gambar secara umum.
    """

    if len(file_bytes) > MAX_IMAGE_SIZE:
        raise VisionError(
            f"Gambar terlalu besar (maks {MAX_IMAGE_SIZE // (1024 * 1024)} MB)."
        )

    mime = _guess_mime(filename)
    b64_image = base64.b64encode(file_bytes).decode("utf-8")
    data_url = f"data:{mime};base64,{b64_image}"

    prompt_text = (
        user_message.strip()
        if user_message and user_message.strip()
        else "Tolong deskripsikan isi gambar ini secara detail."
    )

    try:
        completion = client.chat.completions.create(
            model=VISION_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": data_url},
                        },
                    ],
                }
            ],
            temperature=0.4,
            # PENTING: model vision ini (qwen/qwen3.6-27b) di Groq
            # dibatasi OTPM (output tokens per minute) 1000 untuk
            # tier gratis. Nilai di sini HARUS di bawah 1000, kalau
            # tidak setiap request vision akan selalu gagal dengan
            # error rate_limit_exceeded, walau baru 1x panggil.
            max_completion_tokens=900,
        )
    except Exception as error:
        raise VisionError(f"Gagal menganalisis gambar: {error}") from error

    return completion.choices[0].message.content.strip()