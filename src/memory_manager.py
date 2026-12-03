from src.profile_memory import (
    get_all_profile,
    get_profile,
    set_profile,
    delete_profile,
    clear_profile
)

from src.memory import get_recent_memory

from src.memory_metadata import (
    get_metadata,
    record_memory_usage,
    get_memory_score
)


# =========================================
# PROFILE MEMORY
# =========================================

def get_profile_memory():
    """
    Mengambil seluruh profile memory pengguna.
    """
    return get_all_profile()


def get_single_profile(key, default=None):
    """
    Mengambil satu data profile berdasarkan key.
    """
    return get_profile(key, default)


def save_profile_memory(key, value):
    """
    Menyimpan atau memperbarui profile memory.
    """

    if not key or value is None:
        return False

    value = str(value).strip()

    if not value:
        return False

    set_profile(key, value)

    return True


def remove_profile_memory(key):
    """
    Menghapus satu profile memory.
    """
    return delete_profile(key)


def clear_profile_memory():
    """
    Menghapus seluruh profile memory.
    """
    clear_profile()


# =========================================
# CONVERSATION MEMORY
# =========================================

def get_conversation_memory(limit=10):
    """
    Mengambil memory percakapan terakhir.
    """
    return get_recent_memory(limit=limit)


# =========================================
# MEMORY CATEGORY
# =========================================

def get_memory_category(key):
    """
    Menentukan kategori sebuah profile memory.
    """

    categories = {

        "identity": [
            "name"
        ],

        "development": [
            "programming_language",
            "project",
            "current_task"
        ],

        "learning": [
            "current_learning"
        ],

        "goal": [
            "project_goal",
            "task_goal"
        ],

        "preference": [
            "preference"
        ]
    }

    for category, keys in categories.items():

        if key in keys:
            return category

    return "other"


# =========================================
# MEMORY PRIORITY
# =========================================

def get_memory_priority(key):
    """
    Mengambil priority sebuah profile memory
    dari metadata.
    """

    metadata = get_metadata(key)

    if metadata:

        return metadata.get(
            "priority",
            10
        )

    return 10


# =========================================
# FIND RELEVANT MEMORY
# =========================================

def find_relevant_memory(user_input):
    """
    Menentukan profile memory yang relevan
    berdasarkan keyword dan memory score.
    """

    text = user_input.lower().strip()

    profile = get_all_profile()

    if not profile:
        return {}

    keyword_map = {

        # =================================
        # TASK GOAL
        # =================================

        "task_goal": [
            "kenapa saya membuat sistem memory",
            "mengapa saya membuat sistem memory",
            "tujuan saya membuat sistem memory",
            "untuk apa saya membuat sistem memory",
            "tujuan sistem memory",
            "kenapa sistem memory dibuat",
            "mengapa sistem memory dibuat",
            "alasan saya membuat sistem memory"
        ],

        # =================================
        # PROJECT GOAL
        # =================================

        "project_goal": [
            "kenapa saya membuat clay",
            "mengapa saya membuat clay",
            "tujuan saya membuat clay",
            "untuk apa saya membuat clay",
            "tujuan project saya",
            "tujuan proyek saya",
            "tujuan clay",
            "alasan saya membuat clay",
            "alasan saya mengembangkan clay"
        ],

        # =================================
        # NAME
        # =================================

        "name": [
            "nama saya",
            "siapa saya",
            "nama aku",
            "siapa nama saya"
        ],

        # =================================
        # PROGRAMMING LANGUAGE
        # =================================

        "programming_language": [
            "bahasa pemrograman",
            "bahasa program",
            "programming language",
            "bahasa yang saya gunakan",
            "bahasa yang saya pakai"
        ],

        # =================================
        # PROJECT
        # =================================

        "project": [
            "project saya",
            "proyek saya",
            "project apa",
            "proyek apa",
            "apa project saya",
            "apa proyek saya",
            "apa yang saya buat"
        ],

        # =================================
        # CURRENT TASK
        # =================================

        "current_task": [
            "sedang saya kerjakan",
            "sedang dikerjakan",
            "yang saya kerjakan",
            "sedang saya buat",
            "sedang mengembangkan",
            "apa yang saya kerjakan",
            "current task"
        ],

        # =================================
        # CURRENT LEARNING
        # =================================

        "current_learning": [
            "sedang saya pelajari",
            "sedang belajar",
            "yang saya pelajari",
            "apa yang saya pelajari",
            "apa yang sedang saya pelajari",
            "current learning"
        ],

        # =================================
        # PREFERENCE
        # =================================

        "preference": [
            "preferensi saya",
            "kesukaan saya",
            "saya suka",
            "saya lebih suka",
            "saya tidak suka"
        ]
    }

    matched_memory = []

    # =====================================
    # CARI MEMORY YANG COCOK
    # =====================================

    for key, keywords in keyword_map.items():

        if key not in profile:
            continue

        for keyword in keywords:

            if keyword in text:

                score = get_memory_score(key)

                matched_memory.append({
                    "key": key,
                    "value": profile[key],
                    "score": score
                })

                break

    # =====================================
    # URUTKAN BERDASARKAN SCORE
    # =====================================

    matched_memory.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    # =====================================
    # CATAT PENGGUNAAN MEMORY
    # =====================================

    for memory in matched_memory:

        record_memory_usage(
            memory["key"]
        )

    # =====================================
    # HASIL AKHIR
    # =====================================

    relevant = {}

    for memory in matched_memory:

        relevant[memory["key"]] = memory["value"]

    return relevant


# =========================================
# FIND SINGLE MOST RELEVANT PROFILE
# =========================================

def find_relevant_profile_memory(query):
    """
    Mencari satu profile memory yang paling relevan
    berdasarkan pertanyaan pengguna.
    """

    profile = get_profile_memory()

    if not profile:
        return {}

    query = query.lower().strip()

    keyword_map = {

        "name": [
            "nama saya",
            "siapa nama saya",
            "nama aku",
            "siapa saya"
        ],

        "project": [
            "project saya",
            "proyek saya",
            "project apa",
            "proyek apa",
            "apa project saya",
            "apa proyek saya"
        ],

        "programming_language": [
            "bahasa pemrograman",
            "bahasa program",
            "programming language",
            "bahasa yang saya gunakan"
        ],

        "current_task": [
            "sedang saya kerjakan",
            "sedang saya buat",
            "sedang mengerjakan",
            "sedang mengembangkan",
            "apa yang saya kerjakan"
        ],

        "current_learning": [
            "sedang saya pelajari",
            "sedang saya belajar",
            "apa yang saya pelajari",
            "apa yang sedang saya pelajari",
            "yang saya pelajari"
        ],

        "project_goal": [
            "kenapa saya membuat clay",
            "mengapa saya membuat clay",
            "tujuan saya membuat clay",
            "untuk apa saya membuat clay",
            "tujuan project saya",
            "tujuan proyek saya",
            "tujuan clay",
            "alasan saya membuat clay"
        ],

        "task_goal": [
            "kenapa saya membuat sistem memory",
            "mengapa saya membuat sistem memory",
            "tujuan saya membuat sistem memory",
            "untuk apa saya membuat sistem memory",
            "tujuan sistem memory",
            "alasan saya membuat sistem memory"
        ],

        "preference": [
            "preferensi saya",
            "kesukaan saya",
            "saya suka",
            "saya lebih suka",
            "saya tidak suka"
        ]
    }

    matched_memory = []

    # =====================================
    # CARI MEMORY
    # =====================================

    for key, keywords in keyword_map.items():

        if key not in profile:
            continue

        for keyword in keywords:

            if keyword in query:

                priority = get_memory_priority(
                    key
                )

                record_memory_usage(
                    key
                )

                matched_memory.append({
                    "key": key,
                    "value": profile[key],
                    "priority": priority
                })

                break

    # =====================================
    # TIDAK ADA MEMORY
    # =====================================

    if not matched_memory:
        return {}

    # =====================================
    # URUTKAN
    # =====================================

    matched_memory.sort(
        key=lambda item: item["priority"],
        reverse=True
    )

    # =====================================
    # AMBIL MEMORY TERBAIK
    # =====================================

    best = matched_memory[0]

    return {
        best["key"]: best["value"]
    }