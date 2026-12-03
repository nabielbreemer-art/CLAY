import json
import os
from datetime import datetime

from src import user_context


def _profile_file():
    """
    Path file profile memory milik user yang sedang aktif
    (lihat src/user_context.py). Dulu konstanta global
    ("data/user_profile.json") -- sekarang per user di
    data/users/<user_id>/user_profile.json.
    """

    return user_context.get_user_data_path("user_profile.json")


# =========================================
# LOAD PROFILE
# =========================================

def load_profile():
    """
    Membaca profile memory dari file JSON.
    """

    if not os.path.exists(_profile_file()):
        return {}

    try:

        with open(
            _profile_file(),
            "r",
            encoding="utf-8"
        ) as file:

            return json.load(file)

    except (
        json.JSONDecodeError,
        OSError
    ):

        return {}


# =========================================
# SAVE PROFILE
# =========================================

def save_profile(profile):
    """
    Menyimpan profile memory ke file JSON.
    """

    directory = os.path.dirname(
        _profile_file()
    )

    if directory:

        os.makedirs(
            directory,
            exist_ok=True
        )

    with open(
        _profile_file(),
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            profile,
            file,
            indent=4,
            ensure_ascii=False
        )


# =========================================
# SET PROFILE
# =========================================

def set_profile(
    key,
    value,
    category=None,
    confidence=0.0
):
    """
    Menyimpan atau memperbarui profile memory
    sekaligus mencatat metadata dan confidence.
    """

    if not key or value is None:
        return False

    value = str(
        value
    ).strip()

    if not value:
        return False

    # =====================================
    # VALIDASI CONFIDENCE
    # =====================================

    try:

        confidence = float(
            confidence
        )

    except (
        TypeError,
        ValueError
    ):

        confidence = 0.0

    confidence = max(
        0.0,
        min(
            confidence,
            1.0
        )
    )

    # =====================================
    # LOAD PROFILE
    # =====================================

    profile = load_profile()

    old_value = profile.get(
        key
    )

    profile[key] = value

    save_profile(
        profile
    )

    # =====================================
    # SIMPAN METADATA
    # =====================================

    try:

        from src.memory_metadata import (
            set_metadata,
            record_memory_history
        )

        if category is None:

            category_map = {

                "name":
                    "identity",

                "programming_language":
                    "technology",

                "project":
                    "project",

                "current_task":
                    "task",

                "current_learning":
                    "learning",

                "occupation":
                    "personal",

                "education":
                    "personal",

                "hobby":
                    "personal",

                "technology":
                    "technology",

                "preference":
                    "preference",

                "goal":
                    "goal"
            }

            category = category_map.get(
                key,
                "general"
            )

        # Simpan metadata + confidence
        set_metadata(
            key,
            category,
            confidence=confidence
        )

        # =================================
        # RECORD HISTORY
        # =================================

        if (
            old_value is not None
            and str(old_value).strip()
            != value
        ):

            record_memory_history(
                key,
                old_value,
                value
            )

    except Exception:

        # Metadata tidak boleh membuat
        # profile memory gagal disimpan.
        pass

    return True


# =========================================
# GET PROFILE
# =========================================

def get_profile(
    key,
    default=None
):
    """
    Mengambil satu profile memory.
    """

    profile = load_profile()

    return profile.get(
        key,
        default
    )


# =========================================
# GET ALL PROFILE
# =========================================

def get_all_profile():
    """
    Mengambil seluruh profile memory.
    """

    return load_profile()


# =========================================
# DELETE PROFILE
# =========================================

def delete_profile(key):
    """
    Menghapus satu profile memory
    beserta metadata-nya.
    """

    profile = load_profile()

    if key not in profile:
        return False

    del profile[key]

    save_profile(
        profile
    )

    # =====================================
    # HAPUS METADATA
    # =====================================

    try:

        from src.memory_metadata import (
            delete_metadata
        )

        delete_metadata(
            key
        )

    except Exception:

        # Metadata tidak boleh membuat
        # penghapusan profile gagal.
        pass

    return True


# =========================================
# CLEAR PROFILE
# =========================================

def clear_profile():
    """
    Menghapus seluruh profile memory.
    """

    save_profile({})


# =========================================
# UPDATE PROFILE
# =========================================

def update_profile(
    key,
    value,
    category=None,
    confidence=0.0
):
    """
    Alias untuk memperbarui profile memory.
    """

    return set_profile(
        key,
        value,
        category=category,
        confidence=confidence
    )


# =========================================
# PROFILE UPDATED AT
# =========================================

def get_profile_updated_at():
    """
    Menghasilkan timestamp saat ini.

    Digunakan sebagai fondasi untuk sistem
    Structured Memory CLAY.
    """

    return datetime.now().isoformat(
        timespec="seconds"
    )


# =========================================
# UPDATE PROFILE FROM TEXT
# =========================================

def update_profile_from_text(text):
    """
    Mendeteksi informasi profile sederhana
    dari teks pengguna.
    """

    if not text:
        return load_profile()

    lower_text = text.lower()

    # =====================================
    # NAMA
    # =====================================

    if "nama saya " in lower_text:

        name = text.split(
            "nama saya ",
            1
        )[1].strip()

        if name:

            set_profile(
                "name",
                name,
                confidence=1.0
            )

    # =====================================
    # BAHASA PEMROGRAMAN
    # =====================================

    if "menggunakan python" in lower_text:

        set_profile(
            "programming_language",
            "Python",
            confidence=0.95
        )

    # =====================================
    # PROJECT CLAY
    # =====================================

    if "membuat clay" in lower_text:

        set_profile(
            "project",
            "CLAY",
            confidence=1.0
        )

    # =====================================
    # CURRENT TASK
    # =====================================

    if "sedang mengembangkan" in lower_text:

        task = text.split(
            "sedang mengembangkan",
            1
        )[1].strip()

        if task:

            set_profile(
                "current_task",
                task,
                confidence=0.95
            )

    # =====================================
    # CURRENT LEARNING
    # =====================================

    if "sedang belajar" in lower_text:

        learning = text.split(
            "sedang belajar",
            1
        )[1].strip()

        if learning:

            set_profile(
                "current_learning",
                learning,
                confidence=0.95
            )

    return load_profile()