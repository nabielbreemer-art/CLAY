"""
CLAY USER CONTEXT (MULTI-TENANT MEMORY ISOLATION)
====================================================

Sebelumnya seluruh sistem memory CLAY (short-term
conversation memory di memory.py, long-term profile
memory di profile_memory.py, dan metadata memory di
memory_metadata.py) membaca/menulis dari SATU file
JSON global (data/memory.json, data/user_profile.json,
data/memory_metadata.json).

Akibatnya, meskipun setiap akun sudah punya baris
Conversation/Message sendiri di database (lihat
src/models.py & src/web.py), "otak" CLAY (memory
context yang dipakai untuk menjawab) tetap dibagi rata
ke SEMUA akun -- user A bisa "mengetahui" hal yang
diceritakan user B.

Modul ini memperbaikinya dengan menyimpan user_id yang
sedang aktif secara thread-local (setiap request Flask
diproses di thread-nya sendiri, jadi ini aman dipakai
bersamaan oleh banyak user), lalu menyediakan helper
untuk mengubah nama file memory global di atas menjadi
path per-user, misalnya:

    data/users/3/memory.json
    data/users/3/user_profile.json
    data/users/3/memory_metadata.json

Modul-modul memory (memory.py, profile_memory.py,
memory_metadata.py) TIDAK PERLU tahu siapa user yang
sedang aktif secara eksplisit lewat parameter fungsi --
mereka cukup memanggil get_user_data_path(nama_file) di
sini, dan sisanya (routing ke folder user yang benar)
ditangani otomatis. Ini juga berarti seluruh modul lain
yang memanggil memory.py / profile_memory.py /
memory_metadata.py (brain.py, memory_context.py,
memory_extractor.py, dst.) tidak perlu diubah sama
sekali.

Cara pakai (lihat src/web.py):

    from src.user_context import set_current_user

    @app.before_request
    def _scope_memory_to_logged_in_user():
        if current_user.is_authenticated:
            set_current_user(current_user.id)
        else:
            set_current_user(None)

CLI (src/main.py) tidak memanggil set_current_user() sama
sekali, sehingga otomatis jatuh ke DEFAULT_USER_ID --
cukup untuk pemakaian lokal single-user di terminal.
"""

import os
import re
import threading


# =========================================
# DEFAULT USER (CLI / fallback)
# =========================================
#
# Dipakai saat tidak ada user yang login (mis. dipanggil
# dari CLI lewat main.py, atau dari script/test yang
# tidak lewat Flask). Data lama (data/memory.json dkk,
# dari sebelum sistem ini multi-user) sudah dipindahkan
# ke folder user ini supaya tidak hilang -- lihat
# data/users/local/.
#

DEFAULT_USER_ID = "local"

# Pemilik CLAY (mode personal) adalah user dengan id 1 di database --
# lihat src/models.get_owner(). CLI memakai folder data yang sama dengan
# versi web supaya memorinya satu.
OWNER_USER_ID = "1"


_state = threading.local()


# =========================================
# SET / GET CURRENT USER
# =========================================

def set_current_user(user_id):
    """
    Menandai user_id mana yang sedang aktif di thread
    (request) saat ini. Dipanggil sekali di awal setiap
    request Flask (lihat before_request di src/web.py).

    user_id=None berarti "belum login" / tidak diketahui
    -> jatuh ke DEFAULT_USER_ID supaya sistem tetap bisa
    jalan (mis. dipanggil dari luar konteks web request).
    """

    _state.user_id = (
        _sanitize_user_id(user_id)
        if user_id is not None
        else DEFAULT_USER_ID
    )


def get_current_user():
    """
    Mengambil user_id yang sedang aktif di thread ini.
    Kalau belum pernah di-set sama sekali (mis. dipanggil
    dari CLI), otomatis kembali ke DEFAULT_USER_ID.
    """

    return getattr(
        _state,
        "user_id",
        DEFAULT_USER_ID
    )


def clear_current_user():
    """
    Mengembalikan thread ini ke DEFAULT_USER_ID. Dipanggil
    di akhir setiap request (teardown) supaya thread yang
    dipakai ulang oleh server (mis. thread pool) tidak
    "mewarisi" user_id dari request sebelumnya kalau suatu
    saat ada kode yang lupa memanggil set_current_user()
    di awal request.
    """

    _state.user_id = DEFAULT_USER_ID


def _sanitize_user_id(user_id):
    """
    Mengubah user_id menjadi string yang aman dipakai
    sebagai nama folder (hanya huruf, angka, strip, dan
    underscore), supaya tidak bisa dipakai untuk path
    traversal (mis. user_id aneh berisi '../').
    """

    safe = re.sub(
        r"[^A-Za-z0-9_-]",
        "_",
        str(user_id)
    )

    return safe or DEFAULT_USER_ID


# =========================================
# PER-USER DATA PATH
# =========================================

def get_user_data_dir():
    """
    Folder data khusus untuk user yang sedang aktif,
    mis. data/users/3/. Dibuat otomatis kalau belum ada.
    """

    directory = os.path.join(
        "data",
        "users",
        get_current_user()
    )

    os.makedirs(
        directory,
        exist_ok=True
    )

    return directory


def get_user_data_path(filename):
    """
    Path lengkap ke sebuah file data milik user yang
    sedang aktif, mis. get_user_data_path("memory.json")
    -> "data/users/3/memory.json".
    """

    return os.path.join(
        get_user_data_dir(),
        filename
    )
