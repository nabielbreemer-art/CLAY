"""
CLAY -- GERBANG FACE ID
================================================
Blueprint untuk membuka dan mengunci CLAY dengan wajah. Menggantikan
seluruh sistem login email/password dan Google OAuth yang lama.

Halaman:
  /unlock   scan wajah untuk masuk
  /enroll   daftar wajah (pertama kali, atau daftar ulang)
  /lock     kunci CLAY sekarang (alias: /logout)

API:
  POST /api/face/verify   kirim frame kamera, dapat sesi kalau cocok
  POST /api/face/enroll   kirim frame kamera untuk mendaftarkan wajah
  GET  /api/face/status   status pendaftaran & lockout
  POST /api/face/track    posisi wajah (untuk animasi visual di layar scan)
  GET  /api/face/voice/<kunci>  suara CLAY untuk progres scan (kalimat tetap)

Sesi dianggap TIDAK VALID (CLAY terkunci lagi) kalau salah satu:
  1. server CLAY dimatikan lalu dinyalakan lagi (BOOT_ID berubah),
  2. browser ditutup (cookie sesi sengaja bukan cookie permanen),
  3. tidak ada aktivitas lebih dari CLAY_LOCK_MINUTES (default 30,
     isi 0 untuk mematikan),
  4. pemilik menekan tombol Kunci (/lock).
"""

import os
import secrets
import time
from datetime import datetime

from flask import (
    Blueprint,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_user, logout_user

from flask import Response

from src import face_auth
from src.models import db, get_owner

auth_bp = Blueprint("auth", __name__)

# Berubah setiap server dimulai -> sesi dari "nyala" sebelumnya tidak berlaku.
BOOT_ID = secrets.token_hex(8)

# Daftar ulang wajah hanya boleh dalam X detik setelah scan wajah terakhir.
REVERIFY_WINDOW_SECONDS = 120

MAX_UPLOAD_FRAMES = face_auth.MAX_FRAMES
MAX_FRAME_BYTES = 2 * 1024 * 1024

# Kalimat suara di layar scan (bahasa Inggris, suara pria). SENGAJA daftar
# tetap: endpoint suara ini bisa dipanggil sebelum scan wajah, jadi tidak
# boleh menerima teks bebas. Suara CLAY di dalam sistem tetap Bahasa Indonesia
# (lihat src/tts.py) dan tidak terpengaruh.
FACE_VOICE_LINES = {
    "start":        "Starting face scan.",
    "detect":       "Detecting face.",
    "analyze":      "Analyzing face.",
    "verify":       "Verifying identity.",
    "turn":         "Turn your head slowly.",
    "back":         "Face the camera.",
    "ok":           "Face matched. Welcome back.",
    "fail":         "Face not recognized. Access denied.",
    "error":        "Scan failed. Please try again.",
    "enroll_start": "Face registration started. Follow the instructions.",
    "enroll_ok":    "Face registered successfully.",
}

# Model suara pria Inggris untuk narasi scan (Piper). Unduh sekali:
#   python -m piper.download_voices en_US-ryan-medium --data-dir models --download-dir models
# Bisa diganti lewat .env, mis. CLAY_SCAN_VOICE=en_US-joe-medium
SCAN_VOICE_NAME = os.getenv("CLAY_SCAN_VOICE", "en_US-ryan-medium").strip() or "en_US-ryan-medium"
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_scan_voice = None


def _synthesize_scan_voice(text):
    """Ubah teks menjadi WAV dengan suara pria Inggris (Piper, lokal)."""

    global _scan_voice

    import io
    import wave

    from piper import PiperVoice

    if _scan_voice is None:
        model = os.path.join(_PROJECT_ROOT, "models", SCAN_VOICE_NAME + ".onnx")

        if not os.path.exists(model) or not os.path.exists(model + ".json"):
            raise FileNotFoundError(
                f"Model suara '{SCAN_VOICE_NAME}' belum ada di folder models/. "
                "Unduh dengan: python -m piper.download_voices "
                f"{SCAN_VOICE_NAME} --data-dir models --download-dir models"
            )

        _scan_voice = PiperVoice.load(model, config_path=model + ".json")

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        _scan_voice.synthesize_wav(text, wav_file)

    return buffer.getvalue()


_voice_cache = {}


# =========================================
# SESI
# =========================================

def lock_minutes():
    """Menit tanpa aktivitas sebelum CLAY terkunci lagi. 0 = nonaktif."""

    try:
        return max(0, int(os.getenv("CLAY_LOCK_MINUTES", "30").strip() or 30))
    except ValueError:
        return 30


def enforce_session_freshness():
    """
    Dipanggil sebelum setiap request (lihat web.py). Kalau sesi yang
    ada sudah basi (server restart / terlalu lama diam), user otomatis
    dikeluarkan sehingga harus scan wajah lagi.
    """

    if not current_user.is_authenticated:
        return

    now = time.time()
    minutes = lock_minutes()

    stale = session.get("boot_id") != BOOT_ID

    if not stale and minutes > 0:
        if now - float(session.get("last_seen", 0)) > minutes * 60:
            stale = True

    if stale:
        logout_user()
        session.clear()
        return

    session["last_seen"] = now


def _open_session():
    """Buka sesi untuk pemilik setelah wajahnya terverifikasi."""

    owner = get_owner()

    session.clear()
    login_user(owner, remember=False)

    now = time.time()
    session["boot_id"] = BOOT_ID
    session["verified_at"] = now
    session["last_seen"] = now

    owner.last_login_at = datetime.utcnow()
    db.session.commit()


def _recently_verified():
    return (
        current_user.is_authenticated
        and time.time() - float(session.get("verified_at", 0)) <= REVERIFY_WINDOW_SECONDS
    )


def _safe_next(value):
    """Hanya izinkan tujuan internal yang dikenal (cegah open redirect)."""

    return value if value in {"/", "/enroll"} else "/"


def _read_frames():
    frames = []

    for uploaded in request.files.getlist("frames")[:MAX_UPLOAD_FRAMES]:
        data = uploaded.read(MAX_FRAME_BYTES + 1)

        if data and len(data) <= MAX_FRAME_BYTES:
            frames.append(data)

    return frames


def _render_face_page(mode, next_url="/"):
    return render_template(
        "face.html",
        mode=mode,
        next_url=next_url,
        liveness=face_auth.liveness_enabled(),
        can_cancel=current_user.is_authenticated,
    )


# =========================================
# HALAMAN
# =========================================

@auth_bp.route("/unlock")
def unlock_page():
    next_url = _safe_next(request.args.get("next"))
    reverify = request.args.get("reverify") == "1"

    if not face_auth.is_enrolled():
        return redirect(url_for("auth.enroll_page"))

    # Sudah terbuka -> langsung masuk, kecuali memang diminta scan ulang
    # (dipakai sebelum daftar ulang wajah).
    if current_user.is_authenticated and not reverify:
        return redirect(next_url)

    return _render_face_page("unlock", next_url)


@auth_bp.route("/enroll")
def enroll_page():
    if face_auth.is_enrolled() and not _recently_verified():
        # Daftar ulang harus didahului scan wajah yang cocok.
        return redirect(url_for("auth.unlock_page", next="/enroll", reverify=1))

    return _render_face_page("enroll")


@auth_bp.route("/lock")
@auth_bp.route("/logout")
def lock_now():
    logout_user()
    session.clear()

    return redirect(url_for("auth.unlock_page"))


# =========================================
# API
# =========================================

@auth_bp.route("/api/face/status")
def api_face_status():
    return jsonify({
        "enrolled": face_auth.is_enrolled(),
        "locked_for": face_auth.lockout_remaining(),
        "liveness": face_auth.liveness_enabled(),
    })


@auth_bp.route("/api/face/verify", methods=["POST"])
def api_face_verify():
    frames = _read_frames()

    try:
        result = face_auth.verify(frames)

    except face_auth.FaceAuthError as error:
        return jsonify({"ok": False, "code": "engine", "error": str(error)}), 503

    if not result.ok:
        status = 429 if result.code == "locked" else (
            403 if result.code in {"mismatch", "liveness"} else 400
        )

        return jsonify({
            "ok": False,
            "code": result.code,
            "error": result.message,
            "retry_after": result.retry_after,
            "similarity": (result.detail or {}).get("median_sim"),
        }), status

    _open_session()

    return jsonify({
        "ok": True,
        "next": _safe_next(request.form.get("next")),
        "similarity": (result.detail or {}).get("median_sim"),
        "user": getattr(current_user, "name", None),
    })


@auth_bp.route("/api/face/enroll", methods=["POST"])
def api_face_enroll():
    # Pendaftaran pertama bebas (belum ada wajah). Kalau sudah ada wajah
    # terdaftar, mengganti hanya boleh setelah scan wajah yang baru saja cocok.
    if face_auth.is_enrolled() and not _recently_verified():
        return jsonify({
            "ok": False,
            "code": "reverify",
            "error": "Scan wajah dulu sebelum mendaftarkan ulang.",
        }), 403

    frames = _read_frames()

    try:
        result = face_auth.enroll(frames)

    except face_auth.FaceAuthError as error:
        return jsonify({"ok": False, "code": "engine", "error": str(error)}), 503

    if not result.ok:
        return jsonify({
            "ok": False,
            "code": result.code,
            "error": result.message,
        }), 400

    _open_session()

    return jsonify({"ok": True, "next": "/"})


@auth_bp.route("/api/face/track", methods=["POST"])
def api_face_track():
    """
    Posisi wajah di satu frame kecil (kotak + landmark mata/hidung/mulut),
    dipakai layar scan untuk menggambar jaring wajah yang mengikuti wajah.
    Semua diproses lokal; tidak ada yang disimpan dan tidak mempengaruhi
    lockout.
    """

    uploaded = request.files.get("frame")
    data = uploaded.read(MAX_FRAME_BYTES + 1) if uploaded else b""

    if not data or len(data) > MAX_FRAME_BYTES:
        return jsonify({"found": False})

    try:
        found = face_auth.locate_face(data)
    except Exception:
        return jsonify({"found": False})

    if not found:
        return jsonify({"found": False})

    found["found"] = True

    return jsonify(found)


@auth_bp.route("/api/face/voice/<key>")
def api_face_voice(key):
    """Suara pria Inggris (Piper, lokal) untuk kalimat tetap di FACE_VOICE_LINES."""

    text = FACE_VOICE_LINES.get(key)

    if not text:
        return jsonify({"error": "Suara tidak dikenal."}), 404

    wav = _voice_cache.get(key)

    if wav is None:
        try:
            wav = _synthesize_scan_voice(text)
        except Exception as error:
            return jsonify({"error": f"Suara belum tersedia: {error}"}), 503

        _voice_cache[key] = wav

    response = Response(wav, mimetype="audio/wav")
    response.headers["Cache-Control"] = "private, max-age=3600"

    return response