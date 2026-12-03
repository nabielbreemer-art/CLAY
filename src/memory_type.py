# =========================================
# CLAY MEMORY TYPE
# =========================================

"""
Menentukan tipe memory yang digunakan CLAY.

SHORT-TERM MEMORY
-----------------
Memory percakapan yang sifatnya sementara.

LONG-TERM MEMORY
----------------
Informasi pengguna yang disimpan sebagai
profile dan dapat digunakan kembali
dalam percakapan berikutnya.
"""


# =========================================
# MEMORY TYPES
# =========================================

SHORT_TERM = "short_term"
LONG_TERM = "long_term"


# =========================================
# LONG-TERM MEMORY KEYS
# =========================================

LONG_TERM_KEYS = {

    "name",

    "programming_language",

    "project",

    "current_task",

    "current_learning",

    "project_goal",

    "task_goal",

    "preference",

    "occupation",

    "education",

    "hobby",

    "technology",

    "goal"
}


# =========================================
# SHORT-TERM MEMORY
# =========================================

def is_short_term_memory(key):
    """
    Mengecek apakah memory merupakan
    short-term memory.
    """

    if not key:
        return False

    return key not in LONG_TERM_KEYS


# =========================================
# LONG-TERM MEMORY
# =========================================

def is_long_term_memory(key):
    """
    Mengecek apakah memory merupakan
    long-term memory.
    """

    if not key:
        return False

    return key in LONG_TERM_KEYS


# =========================================
# GET MEMORY TYPE
# =========================================

def get_memory_type(key):
    """
    Mengembalikan tipe memory berdasarkan key.

    Hasil:
        short_term
        long_term
    """

    if is_long_term_memory(key):
        return LONG_TERM

    return SHORT_TERM


# =========================================
# MEMORY TYPE LABEL
# =========================================

def get_memory_type_label(key):
    """
    Mengembalikan label yang lebih mudah
    dibaca manusia.
    """

    memory_type = get_memory_type(key)

    if memory_type == LONG_TERM:
        return "Long-Term Memory"

    return "Short-Term Memory"


# =========================================
# MEMORY TYPE DESCRIPTION
# =========================================

def get_memory_type_description(key):
    """
    Mengembalikan deskripsi tipe memory.
    """

    memory_type = get_memory_type(key)

    if memory_type == LONG_TERM:

        return (
            "Informasi pengguna yang disimpan "
            "untuk digunakan kembali."
        )

    return (
        "Informasi percakapan sementara "
        "yang digunakan untuk menjaga konteks."
    )