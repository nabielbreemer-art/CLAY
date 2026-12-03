import re


# =========================================
# MEMORY EXTRACTOR
# =========================================
#
# Extractor bertugas mengubah kalimat pengguna
# menjadi SATU memory profile yang paling kuat.
#
# Format:
#
# {
#     "should_save": True,
#     "key": "...",
#     "value": "...",
#     "confidence": 0.95
# }
#
# brain.py memang mengharapkan format tersebut.
# =========================================


# =========================================
# NORMALIZE TEXT
# =========================================

def normalize_text(text):
    """
    Membersihkan input pengguna.
    """

    if text is None:
        return ""

    text = str(text).strip()

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text


# =========================================
# CLEAN VALUE
# =========================================

def clean_value(value):
    """
    Membersihkan hasil ekstraksi.
    """

    if not value:
        return ""

    value = value.strip()

    # Hapus tanda baca berlebih di akhir
    value = re.sub(
        r"[,.!?;:]+$",
        "",
        value
    )

    value = re.sub(
        r"\s+",
        " ",
        value
    )

    return value.strip()


# =========================================
# EXTRACT CURRENT TASK
# =========================================

def extract_current_task(text):
    """
    Mengambil aktivitas utama yang sedang dikerjakan.

    Contoh:

    Saya sedang mengembangkan CLAY dengan Python
    -> mengembangkan CLAY

    Saya sedang membuat sistem memory agar CLAY
    -> membuat sistem memory

    Saya sedang mengembangkan sistem login agar
    pengguna dapat masuk ke CLAY
    -> mengembangkan sistem login
    """

    patterns = [

        # sedang mengembangkan X
        r"\bsaya\s+sedang\s+mengembangkan\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",

        # sedang membuat X
        r"\bsaya\s+sedang\s+membuat\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",

        # sedang mengerjakan X
        r"\bsaya\s+sedang\s+mengerjakan\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",

        # lagi mengembangkan X
        r"\bsaya\s+(?:lagi|tengah)\s+mengembangkan\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",

        # lagi membuat X
        r"\bsaya\s+(?:lagi|tengah)\s+membuat\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",

        # sedang fokus mengembangkan X
        r"\bsaya\s+sedang\s+fokus\s+mengembangkan\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",

        # sedang fokus membuat X
        r"\bsaya\s+sedang\s+fokus\s+membuat\s+(.+?)(?=\s+dengan\s+|\s+agar\s+|\s+untuk\s+|\s+karena\s+|[.!?,]|$)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if not match:
            continue

        activity = match.group(1)

        activity = clean_value(
            activity
        )

        if not activity:
            continue

        # Jangan menyimpan nilai yang terlalu umum
        if activity.lower() in {
            "sesuatu",
            "hal",
            "project",
            "proyek",
            "program",
            "aplikasi"
        }:
            continue

        # Jika hanya "CLAY", tetap valid jika memang
        # aktivitasnya mengembangkan/membuat CLAY.
        return activity

    return None


# =========================================
# EXTRACT TASK GOAL
# =========================================

def extract_task_goal(text):
    """
    Mengambil tujuan aktivitas.

    Contoh:

    Saya sedang membuat sistem memory agar CLAY
    dapat mengingat informasi pengguna

    ->
    sistem memory agar CLAY dapat mengingat informasi pengguna
    """

    patterns = [

        r"\bsaya\s+sedang\s+(?:membuat|mengembangkan|mengerjakan)\s+(.+?\s+agar\s+.+?)(?:[.!?]|$)",

        r"\bsaya\s+(?:membuat|mengembangkan|mengerjakan)\s+(.+?\s+agar\s+.+?)(?:[.!?]|$)",

        r"\bsaya\s+sedang\s+(?:membuat|mengembangkan|mengerjakan)\s+(.+?\s+untuk\s+.+?)(?:[.!?]|$)",

        r"\bsaya\s+(?:membuat|mengembangkan|mengerjakan)\s+(.+?\s+untuk\s+.+?)(?:[.!?]|$)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if not match:
            continue

        value = clean_value(
            match.group(1)
        )

        if value:
            return value

    return None


# =========================================
# EXTRACT PROJECT
# =========================================

def extract_project(text):
    """
    Mengambil nama project.

    Contoh:

    Saya sedang mengembangkan CLAY dengan Python

    ->
    CLAY
    """

    patterns = [

        r"\b(?:mengembangkan|membuat|mengerjakan)\s+([A-Z][A-Za-z0-9_-]*)",

        r"\bproject\s+(?:saya|ku|kami)?\s*(?:adalah|bernama)?\s*([A-Za-z0-9_-]+)",

        r"\bproyek\s+(?:saya|ku|kami)?\s*(?:adalah|bernama)?\s*([A-Za-z0-9_-]+)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if not match:
            continue

        value = clean_value(
            match.group(1)
        )

        if value.lower() in {
            "sistem",
            "aplikasi",
            "program",
            "dengan",
            "agar",
            "untuk"
        }:
            continue

        # CLAY selalu dianggap sebagai project
        # jika disebut eksplisit.
        if value.lower() == "clay":
            return "CLAY"

    # Fallback eksplisit
    if re.search(
        r"\bCLAY\b",
        text,
        flags=re.IGNORECASE
    ):
        return "CLAY"

    return None


# =========================================
# EXTRACT PROGRAMMING LANGUAGE
# =========================================

def extract_programming_language(text):
    """
    Mengambil bahasa pemrograman.
    """

    languages = [
        "Python",
        "JavaScript",
        "TypeScript",
        "PHP",
        "Java",
        "C++",
        "C#",
        "Go",
        "Rust",
        "Dart",
        "Kotlin",
        "Swift"
    ]

    for language in languages:

        if re.search(
            rf"\b{re.escape(language)}\b",
            text,
            flags=re.IGNORECASE
        ):

            return language

    return None


# =========================================
# EXTRACT NAME
# =========================================

def extract_name(text):
    """
    Mengambil nama pengguna.
    """

    patterns = [

        r"\bnama saya\s+([A-Za-z][A-Za-z0-9_-]*)",

        r"\bnama aku\s+([A-Za-z][A-Za-z0-9_-]*)",

        r"\bsaya bernama\s+([A-Za-z][A-Za-z0-9_-]*)",

        r"\bsaya adalah\s+([A-Za-z][A-Za-z0-9_-]*)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if match:

            value = clean_value(
                match.group(1)
            )

            if value:
                return value

    return None


# =========================================
# EXTRACT CURRENT LEARNING
# =========================================

def extract_current_learning(text):
    """
    Mengambil hal yang sedang dipelajari.
    """

    patterns = [

        r"\bsaya\s+sedang\s+belajar\s+(.+?)(?:[.!?,]|$)",

        r"\bsaya\s+sedang\s+mempelajari\s+(.+?)(?:[.!?,]|$)",

        r"\bsaya\s+lagi\s+belajar\s+(.+?)(?:[.!?,]|$)",

        r"\bsaya\s+lagi\s+mempelajari\s+(.+?)(?:[.!?,]|$)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if not match:
            continue

        value = clean_value(
            match.group(1)
        )

        if value:
            return value

    return None


# =========================================
# EXTRACT PROFILE MEMORY
# =========================================

def extract_profile_memory(user_input):
    """
    Mengekstrak SATU memory profile terkuat.

    Prioritas:

        name
        project
        programming_language
        current_learning
        task_goal
        current_task
    """

    text = normalize_text(
        user_input
    )

    if not text:
        return {}


    # =====================================
    # NAME
    # =====================================

    name = extract_name(text)

    if name:

        return {
            "should_save": True,
            "key": "name",
            "value": name,
            "confidence": 1.0
        }


    # =====================================
    # PROJECT
    # =====================================

    project = extract_project(text)

    if project:

        # Jika kalimat juga merupakan aktivitas,
        # current_task lebih penting daripada project
        # hanya jika project sudah ada secara eksplisit
        # dan bukan sekadar penyebutan biasa.

        if re.search(
            r"\bsaya\s+(?:sedang\s+)?(?:mengembangkan|membuat|mengerjakan)\s+CLAY\b",
            text,
            flags=re.IGNORECASE
        ):

            # Simpan project terlebih dahulu.
            return {
                "should_save": True,
                "key": "project",
                "value": project,
                "confidence": 1.0
            }


    # =====================================
    # PROGRAMMING LANGUAGE
    # =====================================

    language = extract_programming_language(
        text
    )

    if language:

        return {
            "should_save": True,
            "key": "programming_language",
            "value": language,
            "confidence": 0.95
        }


    # =====================================
    # CURRENT LEARNING
    # =====================================

    learning = extract_current_learning(
        text
    )

    if learning:

        return {
            "should_save": True,
            "key": "current_learning",
            "value": learning,
            "confidence": 0.95
        }


    # =====================================
    # TASK GOAL
    # =====================================

    task_goal = extract_task_goal(
        text
    )

    if task_goal:

        return {
            "should_save": True,
            "key": "task_goal",
            "value": task_goal,
            "confidence": 0.95
        }


    # =====================================
    # CURRENT TASK
    # =====================================

    current_task = extract_current_task(
        text
    )

    if current_task:

        return {
            "should_save": True,
            "key": "current_task",
            "value": current_task,
            "confidence": 0.95
        }


    # =====================================
    # NOTHING FOUND
    # =====================================

    return {
        "should_save": False,
        "key": None,
        "value": None,
        "confidence": 0.0
    }


# =========================================
# BACKWARD COMPATIBILITY
# =========================================

def extract_profile_memories(user_input):
    """
    Compatibility wrapper.

    Beberapa test lama mungkin memanggil
    extract_profile_memories().

    Fungsi ini mengembalikan list berisi
    hasil extractor tunggal.
    """

    result = extract_profile_memory(
        user_input
    )

    if not result.get(
        "should_save"
    ):
        return []

    return [
        result
    ]