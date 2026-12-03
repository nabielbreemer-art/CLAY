"""
CLAY -- RATE LIMITING PER USER
================================================
Tujuan: satu GROQ_API_KEY dipakai bersama oleh SEMUA user
CLAY. Tanpa batasan, satu/dua user yang chat terus-menerus
bisa menghabiskan kuota/limit API untuk semua orang, atau
bikin biaya membengkak tak terkendali.

Cara kerja:
  1. Setiap user punya "window" pemakaian token 24 jam
     (tokens_used_window, usage_window_started_at di model
     User). Window otomatis reset begitu sudah lewat 24 jam
     sejak window itu dimulai.
  2. Kalau total token yang dipakai user dalam window
     berjalan sudah mencapai DAILY_TOKEN_LIMIT, user itu
     dikasih cooldown -- tidak bisa kirim pesan baru sampai
     COOLDOWN_MINUTES berlalu.
  3. Admin (role == "admin") DIKECUALIKAN dari limit ini,
     supaya kamu sendiri sebagai pemilik app tidak keblokir.

Konfigurasi (opsional, di .env):
  DAILY_TOKEN_LIMIT=50000     -> token maksimal per user per 24 jam
  COOLDOWN_MINUTES=60         -> lama cooldown kalau limit tercapai

Dipakai dari src/web.py di endpoint /api/chat:
  - check_quota(current_user)  SEBELUM memanggil think()
  - consume_tokens(current_user, total_tokens)  SETELAH
    think() berhasil dan usage-nya diketahui
"""

import os
from datetime import datetime, timedelta

from src.models import db


DAILY_TOKEN_LIMIT = int(os.getenv("DAILY_TOKEN_LIMIT", "50000"))
COOLDOWN_MINUTES = int(os.getenv("COOLDOWN_MINUTES", "60"))

WINDOW_DURATION = timedelta(hours=24)
COOLDOWN_DURATION = timedelta(minutes=COOLDOWN_MINUTES)


def _reset_window_if_expired(user):
    """
    Kalau window 24 jam user sudah lewat, reset hitungan
    token-nya ke 0 dan mulai window baru. Cooldown lama
    (kalau ada) juga otomatis dianggap selesai.

    Juga menangani user lama (sudah ada sebelum kolom ini
    ditambahkan lewat migrasi) yang usage_window_started_at-
    nya masih NULL di database -- window langsung dimulai
    dari sekarang, tanpa dianggap "sudah expired".
    """

    now = datetime.utcnow()

    if user.usage_window_started_at is None:
        user.usage_window_started_at = now
        return True

    if now - user.usage_window_started_at >= WINDOW_DURATION:
        user.tokens_used_window = 0
        user.usage_window_started_at = now
        user.cooldown_until = None
        return True

    return False


def check_quota(user):
    """
    Dipanggil SEBELUM mengirim pesan ke AI Engine.

    Return dict:
      {
        "allowed": bool,
        "retry_after_seconds": int | None,
        "tokens_used": int,
        "tokens_limit": int,
      }

    Kalau "allowed" False, jangan panggil think() -- langsung
    balas ke user dengan pesan cooldown + retry_after_seconds.
    """

    if user.is_admin():
        return {
            "allowed": True,
            "retry_after_seconds": None,
            "tokens_used": user.tokens_used_window or 0,
            "tokens_limit": DAILY_TOKEN_LIMIT,
        }

    changed = _reset_window_if_expired(user)

    now = datetime.utcnow()

    if user.cooldown_until and now < user.cooldown_until:
        retry_after = int((user.cooldown_until - now).total_seconds())

        if changed:
            db.session.commit()

        return {
            "allowed": False,
            "retry_after_seconds": max(retry_after, 1),
            "tokens_used": user.tokens_used_window or 0,
            "tokens_limit": DAILY_TOKEN_LIMIT,
        }

    if (user.tokens_used_window or 0) >= DAILY_TOKEN_LIMIT:
        # Kuota sudah habis tapi cooldown belum diset (mis.
        # baru pertama kali kena) -- set cooldown sekarang.
        user.cooldown_until = now + COOLDOWN_DURATION
        db.session.commit()

        return {
            "allowed": False,
            "retry_after_seconds": int(COOLDOWN_DURATION.total_seconds()),
            "tokens_used": user.tokens_used_window or 0,
            "tokens_limit": DAILY_TOKEN_LIMIT,
        }

    if changed:
        db.session.commit()

    return {
        "allowed": True,
        "retry_after_seconds": None,
        "tokens_used": user.tokens_used_window or 0,
        "tokens_limit": DAILY_TOKEN_LIMIT,
    }


def consume_tokens(user, total_tokens):
    """
    Dipanggil SETELAH think() berhasil, dengan total_tokens
    dari get_last_usage()["total_tokens"]. Menambah hitungan
    token user, dan kalau ini bikin dia lewat limit, langsung
    pasang cooldown supaya pesan BERIKUTNYA otomatis ditolak
    oleh check_quota() tanpa perlu nunggu 1 request gagal dulu.

    Admin tidak dihitung sama sekali (biar tidak bikin baris
    tokens_used_window admin membengkak tanpa arti).
    """

    if user.is_admin():
        return

    if not total_tokens:
        return

    _reset_window_if_expired(user)

    user.tokens_used_window = (user.tokens_used_window or 0) + int(total_tokens)

    if user.tokens_used_window >= DAILY_TOKEN_LIMIT and not user.cooldown_until:
        user.cooldown_until = datetime.utcnow() + COOLDOWN_DURATION

    db.session.commit()


def format_retry_message(retry_after_seconds):
    """
    Ubah detik sisa cooldown jadi teks ramah pengguna dalam
    Bahasa Indonesia, dipakai di response error /api/chat.
    """

    if retry_after_seconds is None:
        return ""

    minutes = retry_after_seconds // 60
    seconds = retry_after_seconds % 60

    if minutes >= 1:
        return f"{minutes} menit {seconds} detik" if seconds else f"{minutes} menit"

    return f"{seconds} detik"
