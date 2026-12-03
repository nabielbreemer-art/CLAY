from src.memory_metadata import (
    get_metadata,
    load_metadata,
    save_metadata,
    get_memory_importance,
    get_timestamp
)


# =========================================
# BEHAVIOR ADJUSTMENT
# =========================================

def calculate_behavior_adjustment(
    relevance
):
    """
    Menghitung perubahan behavior score.

    relevance:
        1.0 = sangat relevan
        0.5 = netral
        0.0 = tidak relevan

    Hasil:
        1.0 -> +5
        0.5 ->  0
        0.0 -> -3
    """

    try:

        relevance = float(
            relevance
        )

    except (
        TypeError,
        ValueError
    ):

        relevance = 0.5

    relevance = max(
        0.0,
        min(
            relevance,
            1.0
        )
    )

    if relevance >= 0.75:

        return 5.0

    if relevance <= 0.25:

        return -3.0

    return 0.0


# =========================================
# GET BEHAVIOR SCORE
# =========================================

def get_behavior_score(
    key
):
    """
    Mengambil behavior score memory.

    Prioritas:

    1. behavior_score
    2. learned_importance
    3. importance dasar
    """

    metadata = get_metadata(
        key
    )

    if not metadata:

        return 0.0

    behavior_score = metadata.get(
        "behavior_score"
    )

    if behavior_score is None:

        behavior_score = metadata.get(
            "learned_importance"
        )

    if behavior_score is None:

        behavior_score = get_memory_importance(
            key
        )

    try:

        behavior_score = float(
            behavior_score
        )

    except (
        TypeError,
        ValueError
    ):

        behavior_score = 0.0

    return round(
        max(
            0.0,
            min(
                behavior_score,
                100.0
            )
        ),
        2
    )


# =========================================
# GET RELEVANCE HISTORY
# =========================================

def get_relevance_history(
    key
):
    """
    Mengambil seluruh riwayat behavior memory.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:

        return []

    history = metadata.get(
        "behavior_history",
        []
    )

    if not isinstance(
        history,
        list
    ):

        return []

    return history


# =========================================
# GET RELEVANCE STATISTICS
# =========================================

def get_relevance_statistics(
    key
):
    """
    Menghitung statistik pembelajaran behavior.
    """

    history = get_relevance_history(
        key
    )

    total = len(
        history
    )

    relevant = 0
    neutral = 0
    irrelevant = 0

    for item in history:

        if not isinstance(
            item,
            dict
        ):

            continue

        classification = item.get(
            "classification"
        )

        if classification == "relevant":

            relevant += 1

        elif classification == "neutral":

            neutral += 1

        elif classification == "irrelevant":

            irrelevant += 1

    if total > 0:

        relevance_rate = (
            relevant / total
        )

    else:

        relevance_rate = 0.0

    return {

        "key":
            key,

        "total":
            total,

        "relevant":
            relevant,

        "neutral":
            neutral,

        "irrelevant":
            irrelevant,

        "relevance_rate":
            round(
                relevance_rate,
                4
            )
    }


# =========================================
# GET BEHAVIOR STATUS
# =========================================

def get_behavior_status(
    key
):
    """
    Menentukan tingkat kualitas behavior memory.

    Status:

        weak
        moderate
        strong
        trusted

    Status mempertimbangkan:

        - behavior score
        - relevance rate
        - jumlah feedback
    """

    behavior_score = get_behavior_score(
        key
    )

    statistics = get_relevance_statistics(
        key
    )

    total = statistics.get(
        "total",
        0
    )

    relevance_rate = statistics.get(
        "relevance_rate",
        0.0
    )

    # =====================================
    # BELUM CUKUP DATA
    # =====================================

    if total == 0:

        return "weak"

    # =====================================
    # TRUSTED
    # =====================================

    if (
        total >= 5
        and behavior_score >= 75
        and relevance_rate >= 0.80
    ):

        return "trusted"

    # =====================================
    # STRONG
    # =====================================

    if (
        behavior_score >= 60
        and relevance_rate >= 0.60
    ):

        return "strong"

    # =====================================
    # MODERATE
    # =====================================

    if (
        behavior_score >= 40
        or relevance_rate >= 0.50
    ):

        return "moderate"

    # =====================================
    # WEAK
    # =====================================

    return "weak"


# =========================================
# GET BEHAVIOR CONFIDENCE
# =========================================

def get_behavior_confidence(
    key
):
    """
    Menghitung confidence terhadap hasil
    behavior learning.

    Confidence dipengaruhi oleh:

        1. jumlah feedback
        2. konsistensi relevansi
        3. behavior score
    """

    behavior_score = get_behavior_score(
        key
    )

    statistics = get_relevance_statistics(
        key
    )

    total = statistics.get(
        "total",
        0
    )

    relevance_rate = statistics.get(
        "relevance_rate",
        0.0
    )

    # =====================================
    # DATA CONFIDENCE
    # =====================================

    data_confidence = min(
        total / 10.0,
        1.0
    )

    # =====================================
    # SCORE CONFIDENCE
    # =====================================

    score_confidence = (
        behavior_score / 100.0
    )

    # =====================================
    # RELEVANCE CONFIDENCE
    # =====================================

    relevance_confidence = (
        relevance_rate
    )

    # =====================================
    # FINAL CONFIDENCE
    # =====================================

    confidence = (

        data_confidence * 0.30

        + score_confidence * 0.30

        + relevance_confidence * 0.40
    )

    return round(
        max(
            0.0,
            min(
                confidence,
                1.0
            )
        ),
        4
    )


# =========================================
# GET BEHAVIOR PROFILE
# =========================================

def get_behavior_profile(
    key
):
    """
    Mengambil profil behavior lengkap
    sebuah memory.
    """

    statistics = get_relevance_statistics(
        key
    )

    return {

        "key":
            key,

        "behavior_score":
            get_behavior_score(
                key
            ),

        "total_feedback":
            statistics.get(
                "total",
                0
            ),

        "relevant":
            statistics.get(
                "relevant",
                0
            ),

        "neutral":
            statistics.get(
                "neutral",
                0
            ),

        "irrelevant":
            statistics.get(
                "irrelevant",
                0
            ),

        "relevance_rate":
            statistics.get(
                "relevance_rate",
                0.0
            ),

        "status":
            get_behavior_status(
                key
            ),

        "confidence":
            get_behavior_confidence(
                key
            )
    }


# =========================================
# LEARN MEMORY BEHAVIOR
# =========================================

def learn_memory_behavior(
    key,
    relevance
):
    """
    Mempelajari behavior memory
    berdasarkan relevansi penggunaannya.

    Setiap pembelajaran:

        1. Mengubah behavior score
        2. Menyimpan history
        3. Mengelompokkan hasil
        4. Memperbarui metadata
    """

    if not key:

        return False

    metadata = load_metadata()

    if key not in metadata:

        return False

    try:

        relevance = float(
            relevance
        )

    except (
        TypeError,
        ValueError
    ):

        return False

    relevance = max(
        0.0,
        min(
            relevance,
            1.0
        )
    )

    # =====================================
    # CURRENT SCORE
    # =====================================

    current_score = get_behavior_score(
        key
    )

    # =====================================
    # ADJUSTMENT
    # =====================================

    adjustment = (
        calculate_behavior_adjustment(
            relevance
        )
    )

    new_score = (
        current_score
        + adjustment
    )

    new_score = max(
        0.0,
        min(
            new_score,
            100.0
        )
    )

    # =====================================
    # CLASSIFICATION
    # =====================================

    if relevance >= 0.75:

        classification = "relevant"

    elif relevance <= 0.25:

        classification = "irrelevant"

    else:

        classification = "neutral"

    # =====================================
    # HISTORY
    # =====================================

    if "behavior_history" not in metadata[key]:

        metadata[key][
            "behavior_history"
        ] = []

    history = metadata[key][
        "behavior_history"
    ]

    history.append({

        "score":
            round(
                new_score,
                2
            ),

        "relevance":
            round(
                relevance,
                4
            ),

        "adjustment":
            round(
                adjustment,
                2
            ),

        "classification":
            classification,

        "learned_at":
            get_timestamp()
    })

    # Simpan maksimal 50 history
    metadata[key][
        "behavior_history"
    ] = history[-50:]

    # =====================================
    # UPDATE SCORE
    # =====================================

    metadata[key][
        "behavior_score"
    ] = round(
        new_score,
        2
    )

    metadata[key][
        "updated_at"
    ] = get_timestamp()

    # =====================================
    # SAVE
    # =====================================

    save_metadata(
        metadata
    )

    return round(
        new_score,
        2
    )


# =========================================
# GET MEMORY BEHAVIOR
# =========================================

def get_memory_behavior(
    key
):
    """
    Mengambil keseluruhan behavior memory.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:

        return {}

    history = get_relevance_history(
        key
    )

    statistics = get_relevance_statistics(
        key
    )

    return {

        "key":
            key,

        "behavior_score":
            get_behavior_score(
                key
            ),

        "relevance_count":
            statistics[
                "relevant"
            ],

        "neutral_count":
            statistics[
                "neutral"
            ],

        "irrelevance_count":
            statistics[
                "irrelevant"
            ],

        "total_count":
            statistics[
                "total"
            ],

        "relevance_rate":
            statistics[
                "relevance_rate"
            ],

        "history":
            history
    }


# =========================================
# GET BEHAVIOR SUMMARY
# =========================================

def get_behavior_summary(
    key
):
    """
    Ringkasan behavior memory.
    """

    statistics = get_relevance_statistics(
        key
    )

    return {

        "key":
            key,

        "behavior_score":
            get_behavior_score(
                key
            ),

        "total_feedback":
            statistics.get(
                "total",
                0
            ),

        "relevant":
            statistics.get(
                "relevant",
                0
            ),

        "neutral":
            statistics.get(
                "neutral",
                0
            ),

        "irrelevant":
            statistics.get(
                "irrelevant",
                0
            ),

        "relevance_rate":
            statistics.get(
                "relevance_rate",
                0.0
            ),

        "status":
            get_behavior_status(
                key
            )
    }


# =========================================
# RESET MEMORY BEHAVIOR
# =========================================

def reset_memory_behavior(
    key
):
    """
    Mengembalikan behavior memory
    ke learned importance awal.

    History behavior dihapus.
    """

    if not key:

        return False

    metadata = load_metadata()

    if key not in metadata:

        return False

    learned_importance = metadata[key].get(
        "learned_importance"
    )

    if learned_importance is None:

        learned_importance = get_memory_importance(
            key
        )

    try:

        learned_importance = float(
            learned_importance
        )

    except (
        TypeError,
        ValueError
    ):

        learned_importance = 0.0

    learned_importance = max(
        0.0,
        min(
            learned_importance,
            100.0
        )
    )

    # =====================================
    # RESET SCORE
    # =====================================

    metadata[key][
        "behavior_score"
    ] = round(
        learned_importance,
        2
    )

    # =====================================
    # RESET HISTORY
    # =====================================

    metadata[key][
        "behavior_history"
    ] = []

    metadata[key][
        "updated_at"
    ] = get_timestamp()

    save_metadata(
        metadata
    )

    return True