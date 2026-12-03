"""
CLAY -- MODEL DATABASE (MODE PERSONAL, SATU PEMILIK)
================================================
CLAY sekarang adalah AI pribadi: hanya ada SATU pemilik, dan
tidak ada lagi login email/password maupun Google. Pintu
masuknya adalah verifikasi wajah (lihat src/face_auth.py dan
src/auth.py).

Tabel `users` dipertahankan (bukan dihapus) supaya riwayat
percakapan yang sudah ada tetap tersambung lewat foreign key,
dan supaya tidak perlu migrasi skema yang berisiko. Isinya
sekarang selalu satu baris saja -- pemilik -- yang diambil/dibuat
oleh get_owner().

Kolom google_id dan password_hash TIDAK DIPAKAI lagi. Keduanya
dibiarkan ada (sebagai kolom lama) hanya agar database lama tetap
kompatibel.
"""

import os
import json
from datetime import datetime

from flask import url_for

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()


# Email placeholder untuk pemilik baru (tidak pernah dipakai untuk login).
_PLACEHOLDER_EMAIL = "owner@clay.local"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    # Kolom lama (Google login). Tidak dipakai lagi, tetap NOT NULL di
    # skema lama sehingga diisi nilai tetap untuk pemilik.
    google_id = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    avatar_url = db.Column(db.String(512))

    # Kolom lama (login password). Tidak dipakai lagi.
    password_hash = db.Column(db.String(255), nullable=True)

    # Pemilik selalu "admin": akses chat + voice/call.
    role = db.Column(db.String(20), nullable=False, default="admin")

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ==== RATE LIMITING (kuota token harian) ====
    # Pemilik (admin) dikecualikan dari batas ini -- lihat src/rate_limit.py.
    tokens_used_window = db.Column(db.Integer, nullable=False, default=0)
    usage_window_started_at = db.Column(db.DateTime, default=datetime.utcnow)
    cooldown_until = db.Column(db.DateTime, nullable=True)

    conversations = db.relationship(
        "Conversation",
        backref="user",
        cascade="all, delete-orphan",
        lazy=True,
    )

    def is_admin(self):
        return self.role == "admin"

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "avatar_url": self.avatar_url,
            "role": self.role,
            "is_admin": self.is_admin(),
        }


def get_owner():
    """
    Mengembalikan satu-satunya pemilik CLAY.

    - Kalau database sudah punya user (mis. database lama dari
      sebelum mode personal), user dengan id terkecil dianggap
      pemilik, dan dipastikan berperan "admin".
    - Kalau database kosong, pemilik dibuat otomatis. Namanya
      diambil dari OWNER_NAME di .env (default "Pemilik").
    """

    owner = User.query.order_by(User.id.asc()).first()

    if owner is None:
        owner = User(
            google_id="clay-owner",
            email=_PLACEHOLDER_EMAIL,
            name=(os.getenv("OWNER_NAME", "").strip() or "Pemilik"),
            role="admin",
        )
        db.session.add(owner)
        db.session.commit()

    elif owner.role != "admin":
        owner.role = "admin"
        db.session.commit()

    return owner


def owner_email():
    """
    Email pemilik untuk fitur opsional send_email (action tools).
    Prioritas: OWNER_EMAIL di .env, lalu email di database -- kecuali
    itu cuma placeholder, yang berarti email memang belum diketahui.
    """

    from_env = os.getenv("OWNER_EMAIL", "").strip()

    if from_env:
        return from_env

    owner = get_owner()

    if owner.email and owner.email != _PLACEHOLDER_EMAIL:
        return owner.email

    return None


class Conversation(db.Model):
    """
    Satu sesi percakapan milik satu user. User bisa punya banyak
    Conversation (ditampilkan di sidebar "chat sebelumnya"), dan
    bisa membuat Conversation baru ("Chat Baru").

    mode:
      - "chat"  -> percakapan teks biasa (user biasa & admin)
      - "voice" -> sesi Mode Voice Call (khusus Developer/admin)
    """

    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    title = db.Column(db.String(255), nullable=False, default="Percakapan Baru")
    mode = db.Column(db.String(20), nullable=False, default="chat")
    is_pinned = db.Column(db.Boolean, nullable=False, default=False)

    # Mode PROYEK (lihat src/project.py): chat ini khusus satu proyek.
    # Konteksnya terisolasi -- tidak memakai memori global maupun
    # percakapan lain, dan punya folder proyek sendiri.
    is_project = db.Column(db.Boolean, nullable=False, default=False)

    # Tujuan/misi jangka panjang untuk percakapan ini (opsional).
    # Kalau diisi, tetap "diingat" CLAY di SETIAP giliran chat
    # dalam percakapan ini -- bukan cuma sekali di prompt awal --
    # sampai user mengubah atau mengosongkannya lagi lewat PATCH
    # /api/conversations/<id> {"goal": "..."}.
    goal = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

    messages = db.relationship(
        "Message",
        backref="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
        lazy=True,
    )

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "mode": self.mode,
            "is_pinned": bool(self.is_pinned),
            "is_project": bool(self.is_project),
            "goal": self.goal,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Message(db.Model):
    """Satu baris pesan (user atau assistant) dalam sebuah Conversation."""

    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("conversations.id"), nullable=False, index=True)

    role = db.Column(db.String(20), nullable=False)  # "user" atau "assistant"
    content = db.Column(db.Text, nullable=False)

    # Path relatif (di bawah /static/...) ke gambar yang dilampirkan
    # user di pesan ini, kalau ada. NULL kalau pesan ini tidak
    # melampirkan gambar. Disimpan supaya gambar tetap terlihat
    # walau percakapan dibuka ulang nanti (lihat src/web.py: api_chat()).
    image_path = db.Column(db.String(500), nullable=True)

    # Kartu file yang dikirim CLAY di pesan ini (mode PROYEK), disimpan
    # sebagai JSON: [{"kind": "file"|"zip", "path": ..., "name": ..., ...}].
    # NULL kalau tidak ada. Supaya kartu tetap muncul saat chat dibuka ulang.
    files = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def files_list(self):
        if not self.files:
            return []
        try:
            data = json.loads(self.files)
            return data if isinstance(data, list) else []
        except ValueError:
            return []

    def to_dict(self):
        return {
            "id": self.id,
            "role": self.role,
            "content": self.content,
            "files": self.files_list(),
            "image_url": url_for("static", filename=self.image_path) if self.image_path else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }