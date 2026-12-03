from src.memory_metadata import get_metadata


# =========================================
# RELEVANCE THRESHOLDS
# =========================================

HIGH_RELEVANCE = 0.80
MEDIUM_RELEVANCE = 0.50
LOW_RELEVANCE = 0.20


# =========================================
# MEMORY KEYWORDS
# =========================================

MEMORY_KEYWORDS = {

    "name": [
        "nama",
        "siapa saya",
        "siapa aku"
    ],

    "project": [
        "project",
        "proyek",
        "projek"
    ],

    "current_learning": [
        "belajar",
        "pelajari",
        "mempelajari",
        "sedang belajar",
        "sedang mempelajari"
    ],

    "current_task": [
        "sedang mengerjakan",
        "dikerjakan",
        "tugas",
        "pekerjaan"
    ],

    "programming_language": [
        "bahasa pemrograman",
        "programming language",
        "bahasa coding"
    ],

    "project_goal": [
        "tujuan project",
        "tujuan proyek",
        "project dibuat untuk",
        "proyek dibuat untuk"
    ],

    "task_goal": [
        "tujuan tugas",
        "target tugas"
    ],

    "occupation": [
        "pekerjaan",
        "profesi",
        "kerja"
    ],

    "education": [
        "pendidikan",
        "kuliah",
        "kampus",
        "sekolah"
    ],

    "hobby": [
        "hobi",
        "kesukaan"
    ],

    "preference": [
        "preferensi",
        "suka",
        "tidak suka"
    ],

    "technology": [
        "teknologi",
        "software",
        "perangkat"
    ],

    "goal": [
        "tujuan",
        "target",
        "cita-cita"
    ]
}


# =========================================
# NORMALIZE INPUT
# =========================================

def normalize_text(text):
    """
    Menormalisasi input menjadi lowercase.
    """

    if text is None:
        return ""

    return str(
        text
    ).lower().strip()


# =========================================
# KEYWORD MATCH SCORE
# =========================================

def calculate_keyword_relevance(
    user_input,
    key
):
    """
    Menghitung relevance berdasarkan
    kecocokan keyword memory.
    """

    user_input = normalize_text(
        user_input
    )

    if not user_input:
        return 0.0

    keywords = MEMORY_KEYWORDS.get(
        key,
        []
    )

    if not keywords:
        return 0.0

    matches = 0

    for keyword in keywords:

        if keyword in user_input:
            matches += 1

    if matches == 0:
        return 0.0

    # Satu kecocokan kuat sudah dianggap
    # sangat relevan.

    if matches >= 2:
        return 1.0

    return 0.80


# =========================================
# CATEGORY RELEVANCE
# =========================================

def calculate_category_relevance(
    user_input,
    key
):
    """
    Menggunakan kategori memory sebagai
    fallback relevance.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    category = metadata.get(
        "category",
        "general"
    )

    user_input = normalize_text(
        user_input
    )

    category_keywords = {

        "identity": [
            "saya",
            "aku",
            "nama",
            "siapa"
        ],

        "project": [
            "project",
            "proyek",
            "aplikasi",
            "sistem"
        ],

        "learning": [
            "belajar",
            "pelajari",
            "mempelajari"
        ],

        "task": [
            "tugas",
            "kerjakan",
            "mengerjakan"
        ],

        "technology": [
            "teknologi",
            "software",
            "program"
        ],

        "goal": [
            "tujuan",
            "target"
        ]
    }

    keywords = category_keywords.get(
        category,
        []
    )

    for keyword in keywords:

        if keyword in user_input:
            return 0.60

    return 0.0


# =========================================
# MEMORY RELEVANCE
# =========================================

def evaluate_memory_relevance(
    user_input,
    key
):
    """
    Menghitung relevance sebuah memory
    terhadap input pengguna.
    """

    if not key:
        return 0.0

    keyword_score = (
        calculate_keyword_relevance(
            user_input,
            key
        )
    )

    category_score = (
        calculate_category_relevance(
            user_input,
            key
        )
    )

    relevance = max(
        keyword_score,
        category_score
    )

    return round(
        relevance,
        4
    )


# =========================================
# RELEVANCE CLASSIFICATION
# =========================================

def classify_relevance(
    relevance
):
    """
    Mengklasifikasikan relevance.
    """

    try:
        relevance = float(
            relevance
        )

    except (
        TypeError,
        ValueError
    ):
        relevance = 0.0

    if relevance >= HIGH_RELEVANCE:
        return "high"

    if relevance >= MEDIUM_RELEVANCE:
        return "medium"

    if relevance >= LOW_RELEVANCE:
        return "low"

    return "very_low"


# =========================================
# EVALUATE MEMORY
# =========================================

def evaluate_memory(
    user_input,
    key
):
    """
    Menghasilkan evaluasi lengkap memory.
    """

    relevance = evaluate_memory_relevance(
        user_input,
        key
    )

    return {

        "key":
            key,

        "relevance":
            relevance,

        "classification":
            classify_relevance(
                relevance
            )
    }


# =========================================
# EVALUATE ALL MEMORY
# =========================================

def evaluate_all_memory(
    user_input
):
    """
    Mengevaluasi seluruh memory yang tersedia.
    """

    from src.memory_manager import (
        get_profile_memory
    )

    profile = get_profile_memory()

    if not profile:
        return []

    results = []

    for key in profile:

        result = evaluate_memory(
            user_input,
            key
        )

        results.append(
            result
        )

    results.sort(
        key=lambda item: item[
            "relevance"
        ],
        reverse=True
    )

    return results