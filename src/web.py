"""
CLAY WEB (MODE PERSONAL + FACE ID)
================================================
Server web CLAY. CLAY ini AI pribadi: hanya satu pemilik, tanpa
login email/Google. Pintu masuknya adalah scan wajah (lihat
src/auth.py dan src/face_auth.py).

Jalankan dari root folder project:

    python src/web.py

Browser akan terbuka otomatis ke:

    http://127.0.0.1:5000

Server sengaja hanya mendengarkan 127.0.0.1 (laptop ini saja).
"""

import json
import sys
import os
import secrets
import tempfile
import threading
import time as _time
import uuid
import webbrowser
from datetime import datetime
from functools import wraps

# =========================================
# PROJECT ROOT
# =========================================

sys.path.append(
    os.path.dirname(
        os.path.dirname(
            os.path.abspath(__file__)
        )
    )
)

from flask import Flask, request, jsonify, render_template, redirect, url_for, Response, send_file
from flask_login import (
    LoginManager,
    login_required,
    current_user,
)
from dotenv import load_dotenv

load_dotenv()

from sqlalchemy import inspect, text

from src.brain import think, get_last_usage
from src.rate_limit import check_quota, consume_tokens, format_retry_message
from src.models import db, User, Conversation, Message, get_owner, owner_email
from src.auth import auth_bp, enforce_session_freshness, lock_minutes
from src import face_auth
from src.user_context import set_current_user, clear_current_user
from src.memory import clear_memory
from src.profile_memory import clear_profile
from src.memory_metadata import clear_metadata
from src.memory_context import clear_selected_memory_tracking
from src.file_reader import (
    extract_text,
    is_image,
    is_supported_document,
    FileReadError,
)
from src.vision import describe_image, VisionError
from src import project as proj
from src import scheduler
from src.intent import wants_project_mode


# =========================================
# APP SETUP
# =========================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

app = Flask(
    __name__,
    template_folder=os.path.join(PROJECT_ROOT, "web", "templates"),
    static_folder=os.path.join(PROJECT_ROOT, "web", "static"),
)

def _load_secret_key():
    """
    SECRET_KEY dari .env kalau diisi. Kalau kosong, dibuatkan otomatis
    sekali lalu disimpan di data/.secret_key (cukup untuk pemakaian
    pribadi di satu laptop).
    """

    from_env = os.getenv("SECRET_KEY", "").strip()

    if from_env and from_env != "ganti-dengan-string-acak-panjang":
        return from_env

    key_path = os.path.join(PROJECT_ROOT, "data", ".secret_key")

    try:
        with open(key_path, "r", encoding="utf-8") as handle:
            saved = handle.read().strip()

        if saved:
            return saved

    except OSError:
        pass

    new_key = secrets.token_hex(32)

    os.makedirs(os.path.dirname(key_path), exist_ok=True)

    with open(key_path, "w", encoding="utf-8") as handle:
        handle.write(new_key)

    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass

    return new_key


app.secret_key = _load_secret_key()

# Cookie sesi: bukan cookie permanen (hilang saat browser ditutup), tidak
# bisa dibaca JavaScript, dan tidak ikut terkirim dari situs lain.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(
    PROJECT_ROOT, "data", "clay.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Batas ukuran body request.
# - /api/chat (lampiran biasa: gambar/dokumen) tetap dibatasi 20 MB, sesuai
#   batas gambar Groq vision (lihat src/vision.py dan cek di api_chat()).
# - Unggahan proyek (ZIP/RAR/dst.) boleh sampai 200 MB (src/project.py).
CHAT_UPLOAD_LIMIT = 20 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = proj.MAX_ARCHIVE_BYTES + 10 * 1024 * 1024


@app.errorhandler(413)
def _too_large(_error):
    limit_mb = proj.MAX_ARCHIVE_BYTES // (1024 * 1024)
    return jsonify({
        "error": f"File terlalu besar. Batas unggahan proyek {limit_mb} MB.",
    }), 413

db.init_app(app)
app.register_blueprint(auth_bp)

login_manager = LoginManager()
login_manager.login_view = "auth.unlock_page"
login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@login_manager.unauthorized_handler
def _unauthorized():
    """
    Belum scan wajah / sesi terkunci. Untuk halaman -> arahkan ke
    /unlock. Untuk API -> balas 401 JSON (frontend akan mengarahkan
    ke /unlock sendiri).
    """

    if request.path.startswith("/api/"):
        return jsonify({
            "error": "CLAY terkunci. Scan wajah dulu.",
            "locked": True,
        }), 401

    return redirect(url_for("auth.unlock_page"))


@app.before_request
def _gatekeeper():
    """
    Dijalankan sebelum SETIAP request:

    1. Kunci sesi yang sudah basi (server restart / terlalu lama
       tidak ada aktivitas) -> harus scan wajah lagi.
    2. Lindungi file privat (lampiran chat & foto profil) supaya
       tidak bisa dibuka lewat URL langsung sebelum scan wajah.
    3. Arahkan memory (short-term, profil, metadata -- lihat
       src/user_context.py) ke folder pemilik.
    """

    enforce_session_freshness()

    if request.endpoint == "static":
        filename = (request.view_args or {}).get("filename", "")

        if filename.startswith(("uploads/", "avatars/")) and not current_user.is_authenticated:
            return jsonify({"error": "CLAY terkunci. Scan wajah dulu."}), 401

    if current_user.is_authenticated:
        set_current_user(current_user.id)
    else:
        set_current_user(None)


@app.after_request
def _no_cache_for_private_pages(response):
    """
    Halaman & API CLAY tidak boleh disimpan cache browser, supaya
    tombol Back setelah CLAY dikunci tidak menampilkan isi chat lama.
    """

    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"

    return response


@app.teardown_request
def _unscope_memory_after_request(exception=None):
    """
    Reset kembali ke user default setelah request selesai,
    supaya thread yang dipakai ulang oleh server (mis.
    thread pool di deployment production) tidak pernah
    "mewarisi" user_id dari request sebelumnya.
    """

    clear_current_user()


def admin_required(view):
    """
    Membatasi route hanya untuk user dengan role admin.
    Kalau bukan admin (atau belum login), redirect ke
    halaman chat biasa.
    """

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            return redirect(url_for("index"))
        return view(*args, **kwargs)

    return wrapped


def _get_owned_conversation(conversation_id):
    """
    Ambil Conversation berdasarkan id, HANYA kalau itu milik
    user yang sedang login. Kalau tidak ada / bukan miliknya,
    return None (supaya user tidak bisa baca chat user lain).
    """

    convo = db.session.get(Conversation, conversation_id)

    if convo is None or convo.user_id != current_user.id:
        return None

    return convo


def _auto_title(message):
    message = message.strip().replace("\n", " ")
    if len(message) <= 40:
        return message
    return message[:40].rstrip() + "…"


def _ensure_schema():
    """
    Migrasi ringan untuk database SQLite yang sudah ada sebelum
    Phase email+password (kolom `password_hash` di tabel `users`
    belum ada). db.create_all() sendiri hanya membuat tabel yang
    belum ada (mis. `conversations`, `messages`) dan TIDAK akan
    menambah kolom baru ke tabel `users` yang sudah ada, jadi kita
    tambahkan manual lewat ALTER TABLE kalau perlu.
    """

    db.create_all()

    inspector = inspect(db.engine)

    if "users" not in inspector.get_table_names():
        return

    existing_columns = {col["name"] for col in inspector.get_columns("users")}

    if "password_hash" not in existing_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)")
            )

    if "tokens_used_window" not in existing_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE users "
                    "ADD COLUMN tokens_used_window INTEGER NOT NULL DEFAULT 0"
                )
            )

    if "usage_window_started_at" not in existing_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE users ADD COLUMN usage_window_started_at DATETIME")
            )

    if "cooldown_until" not in existing_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE users ADD COLUMN cooldown_until DATETIME")
            )

    if "conversations" in inspector.get_table_names():
        conversation_columns = {
            col["name"] for col in inspector.get_columns("conversations")
        }

        if "goal" not in conversation_columns:
            with db.engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE conversations ADD COLUMN goal TEXT")
                )

        existing_convo_columns = {
            col["name"] for col in inspector.get_columns("conversations")
        }

        if "is_pinned" not in existing_convo_columns:
            with db.engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE conversations "
                        "ADD COLUMN is_pinned BOOLEAN NOT NULL DEFAULT 0"
                    )
                )

    if "conversations" in inspector.get_table_names():
        _convo_cols_now = {
            col["name"] for col in inspector.get_columns("conversations")
        }

        if "is_project" not in _convo_cols_now:
            with db.engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE conversations "
                        "ADD COLUMN is_project BOOLEAN NOT NULL DEFAULT 0"
                    )
                )

    if "messages" in inspector.get_table_names():
        existing_message_columns = {
            col["name"] for col in inspector.get_columns("messages")
        }

        if "image_path" not in existing_message_columns:
            with db.engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE messages "
                        "ADD COLUMN image_path VARCHAR(500)"
                    )
                )

        if "files" not in existing_message_columns:
            with db.engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE messages ADD COLUMN files TEXT")
                )


with app.app_context():
    os.makedirs(os.path.join(PROJECT_ROOT, "data"), exist_ok=True)
    _ensure_schema()
    get_owner()  # pastikan pemilik ada


# =========================================
# LAMPIRAN GAMBAR (disimpan permanen di server)
# =========================================
#
# Gambar yang dilampirkan user di chat disimpan ke
# web/static/uploads/<user_id>/, supaya thumbnail-nya
# tetap terlihat walau user keluar-masuk percakapan
# (sebelumnya cuma disimpan sementara di memori browser
# lewat URL.createObjectURL, yang hilang setelah reload).

UPLOADS_DIR = os.path.join(PROJECT_ROOT, "web", "static", "uploads")
AVATARS_DIR = os.path.join(PROJECT_ROOT, "web", "static", "avatars")

ALLOWED_AVATAR_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_AVATAR_SIZE = 5 * 1024 * 1024  # 5 MB


def _save_uploaded_image(uploaded_file, file_bytes):
    """
    Simpan bytes gambar ke disk dengan nama unik (UUID, supaya
    tidak bentrok antar user/upload), kembalikan path relatif
    (di bawah static/) yang disimpan ke Message.image_path.
    """

    ext = os.path.splitext(uploaded_file.filename or "")[1].lower() or ".jpg"

    user_dir = os.path.join(UPLOADS_DIR, str(current_user.id))
    os.makedirs(user_dir, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex}{ext}"

    with open(os.path.join(user_dir, unique_name), "wb") as out_file:
        out_file.write(file_bytes)

    return f"uploads/{current_user.id}/{unique_name}"


def _save_avatar_image(uploaded_file, file_bytes):
    """
    Sama seperti _save_uploaded_image tapi khusus foto profil
    (disimpan di folder terpisah, web/static/avatars/<user_id>/).
    Kalau user sebelumnya sudah punya avatar hasil upload manual
    (bukan foto dari Google), file lamanya dihapus supaya tidak
    menumpuk file yatim di disk.
    """

    ext = os.path.splitext(uploaded_file.filename or "")[1].lower()

    if ext not in ALLOWED_AVATAR_EXTENSIONS:
        raise ValueError(
            "Format foto tidak didukung. Gunakan PNG, JPG, WEBP, atau GIF."
        )

    if len(file_bytes) > MAX_AVATAR_SIZE:
        raise ValueError("Ukuran foto terlalu besar (maks 5 MB).")

    user_dir = os.path.join(AVATARS_DIR, str(current_user.id))
    os.makedirs(user_dir, exist_ok=True)

    old_avatar_url = current_user.avatar_url or ""
    if old_avatar_url.startswith("avatars/"):
        old_path = os.path.join(PROJECT_ROOT, "web", "static", old_avatar_url)
        if os.path.isfile(old_path):
            try:
                os.remove(old_path)
            except OSError:
                pass

    unique_name = f"{uuid.uuid4().hex}{ext}"

    with open(os.path.join(user_dir, unique_name), "wb") as out_file:
        out_file.write(file_bytes)

    return f"avatars/{current_user.id}/{unique_name}"


def resolve_avatar_url(avatar_url):
    """
    avatar_url yang tersimpan di database bisa dua bentuk:
    - URL lengkap (https://...) -- misalnya foto profil Google
    - path relatif di bawah static/ -- misalnya "avatars/3/x.png"
      hasil upload manual lewat /api/settings/avatar

    Kalau dipakai apa adanya di template tanpa dibedakan, path
    relatif jadi salah resolve di browser (bukan diarahkan ke
    /static/avatars/... tapi ke path saat ini), makanya gambar
    jadi "rusak" setelah refresh walau file-nya ada di disk.
    Fungsi ini menyamakan keduanya jadi URL yang benar-benar
    bisa diakses browser.
    """

    if not avatar_url:
        return None

    if avatar_url.startswith("http://") or avatar_url.startswith("https://"):
        return avatar_url

    return url_for("static", filename=avatar_url)


app.jinja_env.globals["resolve_avatar_url"] = resolve_avatar_url


# =========================================
# ROUTES
# =========================================

@app.route("/")
@login_required
def index():
    """
    Halaman chat utama. Wajib lolos scan wajah.
    """

    return render_template(
        "clay.html",
        lock_minutes=lock_minutes(),
    )


@app.route("/api/me")
@login_required
def api_me():
    """
    Info user yang sedang login + role-nya.
    Dipakai frontend untuk tahu apakah user ini
    admin (untuk fitur voice/call & panel admin
    di Phase berikutnya).
    """

    return jsonify(current_user.to_dict())


@app.route("/api/conversations", methods=["GET"])
@login_required
def api_conversations_list():
    """
    Daftar percakapan (chat) milik user yang login, buat
    ditampilkan di sidebar "chat sebelumnya". Bisa difilter
    dengan ?mode=chat (index.html mengirim ini secara default).
    """

    mode = request.args.get("mode")

    query = Conversation.query.filter_by(user_id=current_user.id)

    if mode in ("chat", "voice"):
        query = query.filter_by(mode=mode)

    conversations = query.order_by(
        Conversation.is_pinned.desc(),
        Conversation.updated_at.desc(),
    ).all()

    return jsonify({
        "conversations": [c.to_dict() for c in conversations]
    })


@app.route("/api/conversations", methods=["POST"])
@login_required
def api_conversations_create():
    """
    Bikin percakapan baru (tombol "Chat Baru").
    Body opsional: {"mode": "chat" | "voice"}
    """

    data = request.get_json(silent=True) or {}

    mode = data.get("mode", "chat")
    if mode not in ("chat", "voice"):
        mode = "chat"

    is_project = bool(data.get("project"))

    convo = Conversation(
        user_id=current_user.id,
        title="Proyek Baru" if is_project else "Percakapan Baru",
        mode=mode,
        is_project=is_project,
    )

    custom_title = str(data.get("title") or "").strip()
    if custom_title:
        convo.title = custom_title[:255]

    db.session.add(convo)
    db.session.commit()

    return jsonify(convo.to_dict())


@app.route("/api/conversations/<int:conversation_id>", methods=["DELETE"])
@login_required
def api_conversations_delete(conversation_id):
    """Hapus satu percakapan (beserta semua pesan di dalamnya)."""

    convo = _get_owned_conversation(conversation_id)

    if convo is None:
        return jsonify({"error": "Percakapan tidak ditemukan."}), 404

    proj.delete_project(current_user.id, convo.id)

    db.session.delete(convo)
    db.session.commit()

    return jsonify({"ok": True})


@app.route("/api/conversations/<int:conversation_id>", methods=["PATCH"])
@login_required
def api_conversations_update(conversation_id):
    """
    Update sebagian data percakapan: dipakai untuk menu titik-tiga
    di sidebar (Rename & Sematkan/Pin).

    Body opsional:
      {"title": "Judul baru"}       -> ganti judul (Rename)
      {"is_pinned": true|false}     -> sematkan / lepas sematan (Pin)
      {"goal": "..." atau null}     -> set/ubah tujuan jangka panjang
                                        percakapan ini (kosongkan
                                        dengan null atau string kosong)
    Semua boleh dikirim sekaligus.
    """

    convo = _get_owned_conversation(conversation_id)

    if convo is None:
        return jsonify({"error": "Percakapan tidak ditemukan."}), 404

    data = request.get_json(silent=True) or {}

    if "title" in data:
        new_title = (data.get("title") or "").strip()
        if not new_title:
            return jsonify({"error": "Judul tidak boleh kosong."}), 400
        convo.title = new_title[:255]

    if "is_pinned" in data:
        convo.is_pinned = bool(data.get("is_pinned"))

    if "is_project" in data:
        convo.is_project = bool(data.get("is_project"))

    if "goal" in data:
        new_goal = (data.get("goal") or "").strip()
        convo.goal = new_goal[:2000] if new_goal else None

    db.session.commit()

    return jsonify(convo.to_dict())


@app.route("/api/conversations/<int:conversation_id>/messages")
@login_required
def api_conversation_messages(conversation_id):
    """Ambil semua pesan dalam satu percakapan (untuk dibuka dari sidebar)."""

    convo = _get_owned_conversation(conversation_id)

    if convo is None:
        return jsonify({"error": "Percakapan tidak ditemukan."}), 404

    return jsonify({
        "conversation": convo.to_dict(),
        "messages": [m.to_dict() for m in convo.messages],
    })


_DEFAULT_TITLES = ("Percakapan Baru", "Proyek Baru")


def _safe_unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass


@app.route("/api/conversations/<int:conversation_id>/project", methods=["GET"])
@login_required
def api_project_info(conversation_id):
    """
    Info proyek milik percakapan ini (jumlah file, ukuran, jenis proyek).
    ?tree=1 menambahkan daftar struktur folder.
    """

    convo = _get_owned_conversation(conversation_id)

    if convo is None:
        return jsonify({"error": "Percakapan tidak ditemukan."}), 404

    if not convo.is_project:
        return jsonify({"is_project": False})

    root = proj.project_dir(current_user.id, convo.id)

    if not proj.project_exists(root):
        return jsonify({
            "is_project": True,
            "title": convo.title,
            "info": {"files": 0, "size": 0, "size_text": "0 B", "kinds": [], "tree": ""},
        })

    with_tree = request.args.get("tree") in ("1", "true")

    return jsonify({
        "is_project": True,
        "title": convo.title,
        "info": proj.project_info(root, with_tree=with_tree),
    })


@app.route("/api/conversations/<int:conversation_id>/project/upload", methods=["POST"])
@login_required
def api_project_upload(conversation_id):
    """
    Unggah proyek (ZIP/RAR/7Z/TAR, maks. 200 MB) ke percakapan ini.
    Percakapan otomatis menjadi mode PROYEK. Mengunggah lagi MENGGANTI
    isi proyek sebelumnya.
    """

    convo = _get_owned_conversation(conversation_id)

    if convo is None:
        return jsonify({"error": "Percakapan tidak ditemukan."}), 404

    uploaded = request.files.get("file")

    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "Tidak ada file yang diunggah."}), 400

    name = os.path.basename(uploaded.filename)

    if not proj.is_archive_name(name):
        return jsonify({
            "error": f"Format tidak didukung. Gunakan: {proj.ARCHIVE_HELP}."
        }), 400

    fd, tmp_path = tempfile.mkstemp(suffix=".upload")
    os.close(fd)

    try:
        uploaded.save(tmp_path)

        root = proj.project_dir(current_user.id, convo.id)
        info = proj.import_archive(tmp_path, name, root)

    except proj.ProjectError as error:
        return jsonify({"error": str(error)}), 400

    except Exception as error:
        return jsonify({"error": f"Gagal memproses arsip: {error}"}), 500

    finally:
        _safe_unlink(tmp_path)

    convo.is_project = True

    if convo.title in _DEFAULT_TITLES:
        stem = os.path.splitext(name)[0]
        if stem.lower().endswith(".tar"):
            stem = stem[:-4]
        convo.title = (stem.strip() or "Proyek")[:255]

    convo.updated_at = datetime.utcnow()
    db.session.commit()

    return jsonify({"conversation": convo.to_dict(), "info": info})


@app.route("/api/conversations/<int:conversation_id>/project/file", methods=["GET"])
@login_required
def api_project_file(conversation_id):
    """
    Satu file di proyek ini.
      ?path=src/a.lua              -> JSON isi file (untuk jendela pratinjau)
      ?path=src/a.lua&download=1   -> unduh file itu
    """

    convo = _get_owned_conversation(conversation_id)

    if convo is None or not convo.is_project:
        return jsonify({"error": "Proyek tidak ditemukan."}), 404

    root = proj.project_dir(current_user.id, convo.id)
    rel = request.args.get("path", "")

    if request.args.get("download") in ("1", "true"):
        full = proj.resolve_file(root, rel)

        if full is None:
            return jsonify({"error": "File tidak ditemukan di proyek ini."}), 404

        return send_file(full, as_attachment=True, download_name=os.path.basename(full))

    try:
        return jsonify(proj.view_file(root, rel))
    except proj.ProjectError as error:
        return jsonify({"error": str(error)}), 404


@app.route("/api/conversations/<int:conversation_id>/project/download", methods=["GET"])
@login_required
def api_project_download(conversation_id):
    """Unduh seluruh isi proyek (termasuk file buatan CLAY) sebagai ZIP."""

    convo = _get_owned_conversation(conversation_id)

    if convo is None or not convo.is_project:
        return jsonify({"error": "Proyek tidak ditemukan."}), 404

    root = proj.project_dir(current_user.id, convo.id)

    if not proj.project_exists(root):
        return jsonify({"error": "Proyek ini masih kosong."}), 404

    fd, tmp_path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)

    # Semua file ditaruh di dalam SATU folder induk (nama proyek) supaya saat
    # di-extract tidak berserakan di luar folder.
    folder_name = proj.zip_folder_name(convo.title)

    try:
        proj.make_zip(root, tmp_path, folder_name)
    except Exception as error:
        _safe_unlink(tmp_path)
        return jsonify({"error": f"Gagal membuat ZIP: {error}"}), 500

    download_name = folder_name + ".zip"

    response = send_file(
        tmp_path,
        as_attachment=True,
        download_name=download_name,
        mimetype="application/zip",
    )
    response.call_on_close(lambda: _safe_unlink(tmp_path))

    return response


def _augment_message_with_attachment(user_input, uploaded_file):
    """
    Kalau user melampirkan file di chat, fungsi ini
    membangun teks tambahan yang disisipkan ke pesan
    sebelum dikirim ke think() (src/brain.py), supaya
    CLAY tetap memakai satu pipeline teks yang sama
    (memory, personality, dst).

    - Gambar  -> dianalisis dulu lewat src/vision.py
                 (model multimodal Groq terpisah), hasil
                 analisisnya disisipkan sebagai teks. File
                 gambarnya sendiri DISIMPAN ke disk (lihat
                 _save_uploaded_image) supaya thumbnail-nya
                 tetap terlihat kalau percakapan dibuka lagi
                 nanti.
    - Dokumen -> teksnya diekstrak lewat src/file_reader.py,
                 lalu disisipkan langsung. Filenya sendiri
                 TIDAK disimpan (cukup teksnya).

    Return: (engine_text, image_path)
        image_path adalah path relatif di bawah static/ kalau
        lampirannya gambar, atau None kalau dokumen.

    Melempar FileReadError / VisionError kalau gagal --
    ditangkap di api_chat() dan dikembalikan sebagai
    error 400 yang jelas ke user.
    """

    filename = uploaded_file.filename or "file"
    file_bytes = uploaded_file.read()

    if not file_bytes:
        raise FileReadError("File kosong atau gagal terbaca.")

    if is_image(filename):
        vision_answer = describe_image(
            file_bytes,
            filename,
            user_message=user_input,
        )

        image_path = _save_uploaded_image(uploaded_file, file_bytes)

        engine_text = (
            f"[User mengirim gambar bernama '{filename}']\n"
            f"Pesan user terkait gambar: "
            f"{user_input or '(tidak ada pesan tambahan, deskripsikan gambarnya)'}\n"
            f"Hasil analisis visual otomatis atas gambar tersebut:\n"
            f"{vision_answer}\n\n"
            "Tanggapi user berdasarkan pesan dan hasil analisis gambar "
            "di atas, seolah kamu sendiri yang melihat gambarnya secara "
            "langsung (jangan sebut kata 'analisis visual otomatis' ke user)."
        )

        return engine_text, image_path

    if is_supported_document(filename):
        doc_text = extract_text(filename, file_bytes)

        engine_text = (
            f"[User melampirkan file dokumen '{filename}']\n"
            f"Pesan user: "
            f"{user_input or '(tidak ada pesan tambahan, ringkas/jelaskan isi file ini)'}\n\n"
            f"Isi dokumen:\n\"\"\"\n{doc_text}\n\"\"\""
        )

        return engine_text, None

    raise FileReadError(
        "Tipe file tidak didukung. Format yang didukung: "
        "gambar (PNG/JPG/WEBP/GIF), PDF, DOCX, TXT, MD."
    )


@app.route("/api/chat", methods=["POST"])
@login_required
def api_chat():
    """
    Endpoint utama chat. Menerima satu pesan user (opsional
    disertai SATU file lampiran -- gambar atau dokumen),
    mengembalikan satu balasan CLAY, dan menyimpan keduanya
    ke percakapan (Conversation) milik user yang sedang login.

    Dua cara mengirim body:

    1) JSON biasa (tanpa lampiran), seperti sebelumnya:
       {
           "message": "...",
           "conversation_id": <opsional, int>,
           "mode": "chat" | "voice",
           "language": "..."
       }

    2) multipart/form-data (dengan lampiran file), field:
       message, conversation_id, mode, language (sama seperti
       di atas, tapi sebagai form field, bukan JSON), plus:
       file: <gambar atau dokumen>
    """

    if request.content_length and request.content_length > CHAT_UPLOAD_LIMIT + 1024 * 1024:
        return jsonify({
            "error": (
                "Lampiran chat maksimal 20 MB. Untuk proyek besar (sampai "
                f"{proj.MAX_ARCHIVE_BYTES // (1024 * 1024)} MB) kirim sebagai ZIP/RAR "
                "lewat tombol lampiran di halaman utama CLAY."
            )
        }), 413

    is_multipart = request.content_type and "multipart/form-data" in request.content_type

    if is_multipart:
        data = request.form
        uploaded_file = request.files.get("file")
    else:
        data = request.get_json(silent=True) or {}
        uploaded_file = None

    user_input = str(data.get("message", "")).strip()
    conversation_id = data.get("conversation_id")
    ui_language = str(data.get("language") or "").strip() or None
    # Hanya klien yang bisa menampilkan kartu file (halaman CLAY) yang mengirim ini.
    supports_files = str(data.get("supports_files") or "").lower() in ("1", "true", "yes")

    if not user_input and not uploaded_file:

        return jsonify({
            "error": "Pesan tidak boleh kosong."
        }), 400

    quota = check_quota(current_user)

    if not quota["allowed"]:
        retry_text = format_retry_message(quota["retry_after_seconds"])
        return jsonify({
            "error": (
                f"Kamu sudah mencapai batas penggunaan harian. "
                f"Coba lagi dalam {retry_text}."
            ),
            "rate_limited": True,
            "retry_after_seconds": quota["retry_after_seconds"],
            "tokens_used": quota["tokens_used"],
            "tokens_limit": quota["tokens_limit"],
        }), 429

    # Pesan yang DITAMPILKAN di chat bubble user -- tetap pesan
    # asli yang diketik. Untuk dokumen (tanpa thumbnail) ditambah
    # catatan nama file; untuk gambar TIDAK perlu catatan karena
    # thumbnail-nya sendiri (image_path, lihat di bawah) sudah
    # menunjukkan lampirannya.
    display_message = user_input
    image_path = None

    # Pesan yang benar-benar DIKIRIM ke AI Engine -- kalau ada
    # lampiran, ini sudah termasuk hasil analisis gambar /
    # ekstraksi teks dokumen (lihat _augment_message_with_attachment).
    engine_input = user_input

    if uploaded_file:
        try:
            engine_input, image_path = _augment_message_with_attachment(
                user_input, uploaded_file
            )
        except (FileReadError, VisionError) as error:
            return jsonify({"error": str(error)}), 400

        if image_path is None:
            # Dokumen (bukan gambar) -- tidak ada thumbnail,
            # jadi tetap tampilkan nama filenya sebagai teks.
            attachment_note = f"\U0001F4CE {uploaded_file.filename}"
            display_message = (
                f"{user_input}\n\n{attachment_note}"
                if user_input else attachment_note
            )

    if conversation_id:
        convo = _get_owned_conversation(conversation_id)
        if convo is None:
            return jsonify({"error": "Percakapan tidak ditemukan."}), 404
    else:
        mode = data.get("mode", "chat")
        if mode not in ("chat", "voice"):
            mode = "chat"
        convo = Conversation(user_id=current_user.id, title="Percakapan Baru", mode=mode)
        db.session.add(convo)
        db.session.commit()

    # Chat biasa yang meminta ZIP / dikirim per file (atau dibuatkan sistem lalu
    # dikirim sebagai file) otomatis menjadi chat PROYEK, supaya CLAY punya
    # folder dan tool untuk benar-benar membuat file -- bukan menempel kode.
    project_started = False

    # (BARU) Bisa dimatikan dengan CLAY_PROYEK_FILE=off (kode dijawab langsung di chat).
    if proj.proyek_file_aktif() and supports_files and not convo.is_project and wants_project_mode(user_input):
        convo.is_project = True
        project_started = True

    _think_started = _time.perf_counter()

    try:

        project_kwargs = {}

        if convo.is_project:
            # MODE PROYEK: hanya konteks percakapan ini + folder proyeknya.
            project_kwargs = {
                "project_root": proj.project_dir(current_user.id, convo.id),
                "project_title": convo.title,
                "history": proj.build_history(convo.messages),
                "delivery_hint": proj.delivery_hint(user_input),
            }

        response = think(
            engine_input,
            ui_language=ui_language,
            user_email=owner_email(),
            mission_goal=convo.goal,
            **project_kwargs,
        )

    except Exception as error:

        return jsonify({
            "error": (
                "CLAY mengalami masalah internal: "
                f"{error}"
            )
        }), 500

    print(
        f"[Waktu] Total jawaban chat: {_time.perf_counter() - _think_started:.1f} dtk",
        flush=True
    )

    consume_tokens(current_user, get_last_usage().get("total_tokens", 0))

    db.session.add(Message(
        conversation_id=convo.id,
        role="user",
        content=display_message,
        image_path=image_path,
    ))
    # Kartu file yang dikirim CLAY lewat tool project_send_file/zip (mode proyek).
    sent_files = (
        proj.finalize_sent(proj.project_dir(current_user.id, convo.id), user_input)
        if convo.is_project else []
    )

    db.session.add(Message(
        conversation_id=convo.id,
        role="assistant",
        content=response,
        files=json.dumps(sent_files, ensure_ascii=False) if sent_files else None,
    ))

    if convo.title in _DEFAULT_TITLES:
        convo.title = _auto_title(display_message or "\U0001F4F7 Gambar")

    convo.updated_at = datetime.utcnow()

    db.session.commit()

    return jsonify({
        "response": response,
        "conversation_id": convo.id,
        "conversation_title": convo.title,
        "usage": get_last_usage(),
        "image_url": url_for("static", filename=image_path) if image_path else None,
        "files": sent_files,
        "project_started": project_started,
    })



@app.route("/api/sysinfo")
@login_required
def api_sysinfo():
    """Info statis untuk panel SYSTEM INFO di tampilan HUD."""

    from src import brain as _brain
    from config.settings import AI_NAME, AI_VERSION, AI_CREATOR

    return jsonify({
        "name": AI_NAME,
        "version": AI_VERSION,
        "creator": "NnaellL",
        "creator_full": AI_CREATOR,
        "engine": "Groq",
        "model": getattr(_brain, "MODEL", "-").split("/")[-1],
        "proyek_file": proj.proyek_file_aktif(),
    })


@app.route("/api/tts/voices")
@login_required
def api_tts_voices():
    """Daftar gaya suara Piper (lihat VOICE_PRESETS di src/tts.py)."""

    try:
        from src import tts
    except ImportError as error:
        return jsonify({"error": f"Piper TTS belum terpasang: {error}"}), 503

    return jsonify({
        "voices": [
            {"key": key, "label": preset["label"]}
            for key, preset in tts.VOICE_PRESETS.items()
        ],
        "default": tts.DEFAULT_VOICE_STYLE,
    })


@app.route("/api/tts", methods=["POST"])
@login_required
def api_tts():
    """
    Ubah teks menjadi suara CLAY (Piper, jalan LOKAL, tanpa internet).

    Body JSON: { "text": "...", "voice": "normal" }
    Balasan  : audio/wav
    """

    data = request.get_json(silent=True) or {}
    text = str(data.get("text", "")).strip()
    style = str(data.get("voice") or "normal")

    if not text:
        return jsonify({"error": "Teks kosong."}), 400

    # Batasi panjang supaya satu request tidak menahan server terlalu lama.
    text = text[:1200]

    try:
        from src import tts

        _tts_started = _time.perf_counter()
        wav_bytes = tts.synthesize_wav(text, style)
        print(
            f"[Waktu] Suara ({len(text)} huruf): "
            f"{_time.perf_counter() - _tts_started:.1f} dtk",
            flush=True
        )

    except ImportError as error:
        return jsonify({"error": f"Piper TTS belum terpasang: {error}"}), 503

    except FileNotFoundError as error:
        return jsonify({"error": str(error)}), 503

    except Exception as error:
        return jsonify({"error": f"Gagal membuat suara: {error}"}), 500

    return Response(wav_bytes, mimetype="audio/wav")


@app.route("/api/usage")
@login_required
def api_usage():
    """
    Mengembalikan info token usage dari balasan
    AI Engine terakhir, dipakai header/sidebar untuk
    menampilkan progress bar persentase token terpakai.
    """
    return jsonify(get_last_usage())


@app.route("/api/memory/clear", methods=["POST"])
@login_required
def api_memory_clear():
    """
    Menghapus seluruh memory CLAY milik user yang sedang
    login: short-term conversation memory (memory.py),
    long-term profile memory (profile_memory.py), dan
    metadata memory (memory_metadata.py) -- lihat
    src/user_context.py untuk bagaimana ini sudah
    otomatis terisolasi per akun.

    Setelah dipanggil, CLAY tidak akan mengingat apa pun
    dari percakapan sebelumnya milik user ini lagi. Ini
    TIDAK menghapus riwayat chat (Conversation/Message) di
    sidebar -- itu murni transkrip, terpisah dari memory
    yang dipakai CLAY untuk "mengingat".
    """

    try:
        clear_memory()
        clear_profile()
        clear_metadata()
        clear_selected_memory_tracking()
    except Exception as error:
        return jsonify({
            "error": f"Gagal menghapus memori: {error}"
        }), 500

    return jsonify({"ok": True})


# =========================================
# PENGATURAN (Settings)
# =========================================

@app.route("/api/settings/profile", methods=["PATCH"])
@login_required
def api_settings_profile():
    """
    Ubah nama tampilan pemilik.

    Body JSON: { "name": "..." }

    (Email & password tidak ada lagi -- CLAY dibuka dengan wajah.)
    """

    data = request.get_json(silent=True) or {}

    new_name = data.get("name")

    if new_name is None:
        return jsonify({"error": "Tidak ada yang diubah."}), 400

    new_name = str(new_name).strip()

    if not new_name:
        return jsonify({"error": "Nama tidak boleh kosong."}), 400

    if len(new_name) > 255:
        return jsonify({"error": "Nama terlalu panjang."}), 400

    current_user.name = new_name
    db.session.commit()

    return jsonify({"ok": True, "user": current_user.to_dict()})


@app.route("/api/settings/avatar", methods=["POST"])
@login_required
def api_settings_avatar():
    """
    Ganti foto profil. Menerima multipart/form-data dengan
    field 'file' (gambar). File disimpan permanen di
    web/static/avatars/<user_id>/.
    """

    uploaded_file = request.files.get("file")

    if uploaded_file is None or not uploaded_file.filename:
        return jsonify({"error": "Tidak ada file yang dikirim."}), 400

    file_bytes = uploaded_file.read()

    if not file_bytes:
        return jsonify({"error": "File kosong atau gagal terbaca."}), 400

    try:
        avatar_path = _save_avatar_image(uploaded_file, file_bytes)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    current_user.avatar_url = avatar_path
    db.session.commit()

    return jsonify({
        "ok": True,
        "avatar_url": url_for("static", filename=avatar_path),
    })


@app.route("/api/conversations/clear_all", methods=["POST"])
@login_required
def api_conversations_clear_all():
    """
    Menghapus SEMUA percakapan (dan semua pesan di dalamnya)
    milik user yang sedang login. Tidak memengaruhi memory
    CLAY (lihat /api/memory/clear untuk itu) ataupun akun
    user lain.
    """

    conversations = Conversation.query.filter_by(user_id=current_user.id).all()

    for convo in conversations:
        proj.delete_project(current_user.id, convo.id)
        db.session.delete(convo)

    db.session.commit()

    return jsonify({"ok": True, "deleted": len(conversations)})


# =========================================
# ENTRY POINT
# =========================================

# =========================================
# JADWAL & NOTIFIKASI (LIHAT src/scheduler.py)
# =========================================

_JADWAL_FIELD = (
    "judul", "isi", "jenis", "ulang", "jam", "tanggal",
    "menit_lagi", "hari", "interval_menit",
)


@app.route("/api/jadwal", methods=["GET"])
@login_required
def api_jadwal_list():

    tugas = scheduler.daftar_tugas(current_user.id)

    return jsonify({
        "sekarang": scheduler.format_waktu(scheduler._now()),
        "tugas": [dict(t, deskripsi=scheduler.deskripsi_jadwal(t)) for t in tugas],
    })


@app.route("/api/jadwal", methods=["POST"])
@login_required
def api_jadwal_create():

    data = request.get_json(silent=True) or {}
    kwargs = {k: data.get(k) for k in _JADWAL_FIELD if k in data}

    hasil = scheduler.buat_tugas(user_id=current_user.id, **kwargs)

    if not hasil.get("success"):
        return jsonify({"error": hasil.get("error", "Gagal membuat jadwal.")}), 400

    return jsonify({
        "tugas": dict(hasil["tugas"], deskripsi=scheduler.deskripsi_jadwal(hasil["tugas"])),
        "pesan": hasil["pesan"],
    }), 201


@app.route("/api/jadwal/<ref>", methods=["PATCH"])
@login_required
def api_jadwal_update(ref):

    data = request.get_json(silent=True) or {}

    if "aktif" not in data:
        return jsonify({"error": "Tidak ada yang diubah."}), 400

    hasil = scheduler.ubah_aktif(ref, bool(data["aktif"]))

    if not hasil.get("success"):
        return jsonify({"error": hasil.get("error", "Gagal mengubah jadwal.")}), 400

    return jsonify({"tugas": dict(hasil["tugas"], deskripsi=scheduler.deskripsi_jadwal(hasil["tugas"]))})


@app.route("/api/jadwal/<ref>", methods=["DELETE"])
@login_required
def api_jadwal_delete(ref):

    hasil = scheduler.hapus_tugas(ref)

    if not hasil.get("success"):
        return jsonify({"error": hasil.get("error", "Gagal menghapus jadwal.")}), 404

    return jsonify({"pesan": hasil["pesan"]})


@app.route("/api/jadwal/<ref>/jalankan", methods=["POST"])
@login_required
def api_jadwal_run(ref):
    """Tes manual: jalankan tugas itu sekarang (jadwalnya tidak berubah)."""

    hasil = scheduler.jalankan_sekarang(app, ref)

    if not hasil.get("success"):
        return jsonify({"error": hasil.get("error", "Gagal menjalankan tugas.")}), 404

    return jsonify({"notifikasi": hasil["notifikasi"]})


@app.route("/api/notifikasi", methods=["GET"])
@login_required
def api_notifikasi_list():

    belum = scheduler.daftar_notifikasi(True, current_user.id)

    return jsonify({"notifikasi": belum, "jumlah": len(belum)})


@app.route("/api/notifikasi/baca", methods=["POST"])
@login_required
def api_notifikasi_read():

    data = request.get_json(silent=True) or {}
    ids = data.get("ids") if isinstance(data.get("ids"), list) else []

    n = scheduler.tandai_dibaca(ids=[str(i) for i in ids], semua=bool(data.get("semua")))

    return jsonify({"ditandai": n})


def _warm_up_face_engine():
    """
    Siapkan mesin wajah sebelum server menerima request: mengunduh
    model kalau belum ada (hanya sekali) dan memastikan semuanya bisa
    dimuat. Kalau gagal, server tetap jalan dan halaman scan akan
    menampilkan penyebabnya.
    """

    try:
        face_auth.get_engine()
        print("[Face ID] Mesin wajah siap.")

        if not face_auth.is_enrolled():
            print("[Face ID] Wajah belum didaftarkan -- kamu akan diminta "
                  "mendaftarkan wajah saat CLAY dibuka.")

    except face_auth.FaceAuthError as error:
        print("\n[Face ID] PERINGATAN: mesin wajah belum siap.")
        print(error)
        print("Server tetap dijalankan, tetapi scan wajah belum bisa dipakai.\n")


def _warm_up_tts():
    """
    Muat model suara Piper sekali di awal (di thread terpisah), supaya
    kalimat pertama CLAY tidak menunggu model dimuat dari disk.
    """

    try:
        from src import tts

        started = _time.perf_counter()
        tts.synthesize_wav("Halo.", "normal")
        print(f"[Suara] Piper siap ({_time.perf_counter() - started:.1f} dtk).")

    except Exception as error:
        print(f"[Suara] Piper belum siap: {error}")


if __name__ == "__main__":

    HOST = "127.0.0.1"
    PORT = 5000

    print("=" * 40)
    print("      CLAY AI -- Web Server")
    print("=" * 40)

    _warm_up_face_engine()
    threading.Thread(target=_warm_up_tts, daemon=True).start()

    # (BARU) Penjadwal: pengingat & tugas terjadwal. Matikan dengan CLAY_JADWAL=off di .env.
    if os.getenv("CLAY_JADWAL", "on").strip().lower() not in {"0", "false", "no", "off"}:
        scheduler.mulai(app)

    # (BARU) Bersihkan proyek di folder sementara yang sudah lama tidak disentuh.
    try:
        _n_bersih = proj.bersihkan_proyek_lama()
        if _n_bersih:
            print(f"[Proyek] {_n_bersih} folder proyek lama dibersihkan.", flush=True)
    except Exception as _e_bersih:
        print(f"[Proyek] pembersihan dilewati: {_e_bersih}", flush=True)

    print(f"Buka browser ke: http://{HOST}:{PORT}")
    print("Tekan CTRL+C untuk berhenti.")
    print("=" * 40)

    if os.getenv("CLAY_OPEN_BROWSER", "true").strip().lower() not in {"0", "false", "no", "off"}:
        threading.Timer(1.2, webbrowser.open, args=[f"http://{HOST}:{PORT}"]).start()

    app.run(
        host=HOST,
        port=PORT,
        debug=False
    )