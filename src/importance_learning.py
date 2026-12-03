from src.memory_metadata import (
    get_metadata,
    get_memory_importance,
    get_learned_memory_importance,
    adjust_memory_importance,
    reset_learned_memory_importance
)


# =========================================
# IMPORTANCE LEARNING CONFIGURATION
# =========================================

MIN_RELEVANCE = 0.0
MAX_RELEVANCE = 1.0

HIGH_RELEVANCE = 0.80
MEDIUM_RELEVANCE = 0.50
LOW_RELEVANCE = 0.20


# =========================================
# NORMALIZE RELEVANCE
# =========================================

def normalize_relevance(relevance):
    """
    Memastikan nilai relevance berada
    pada rentang 0.0 - 1.0.
    """

    try:
        relevance = float(relevance)

    except (
        TypeError,
        ValueError
    ):
        relevance = 0.0

    return max(
        MIN_RELEVANCE,
        min(
            relevance,
            MAX_RELEVANCE
        )
    )


# =========================================
# GET IMPORTANCE DELTA
# =========================================

def calculate_importance_adjustment(
    relevance
):
    """
    Menghitung perubahan importance
    berdasarkan relevance memory.

    Relevance:
        1.0  -> +10
        0.5  ->  0
        0.0  -> -10
    """

    relevance = normalize_relevance(
        relevance
    )

    adjustment = (
        (relevance - 0.5)
        * 20
    )

    return round(
        adjustment,
        2
    )


# =========================================
# LEARN MEMORY IMPORTANCE
# =========================================

def learn_importance(
    key,
    relevance
):
    """
    Mempelajari importance sebuah memory
    berdasarkan relevansinya.

    Return:
        float | None
    """

    if not key:
        return None

    metadata = get_metadata(
        key
    )

    if not metadata:
        return None

    relevance = normalize_relevance(
        relevance
    )

    adjustment = calculate_importance_adjustment(
        relevance
    )

    current_importance = (
        get_learned_memory_importance(
            key
        )
    )

    if current_importance is None:
        current_importance = (
            get_memory_importance(
                key
            )
        )

    # =====================================
    # APPLY LEARNING
    # =====================================

    if adjustment != 0:

        adjust_memory_importance(
            key,
            relevance
        )

    new_importance = (
        get_learned_memory_importance(
            key
        )
    )

    if new_importance is None:
        return None

    return round(
        new_importance,
        2
    )


# =========================================
# GET LEARNING RESULT
# =========================================

def get_importance_learning_result(
    key
):
    """
    Mengambil hasil pembelajaran importance.
    """

    if not key:
        return None

    metadata = get_metadata(
        key
    )

    if not metadata:
        return None

    return {
        "key": key,

        "base_importance":
            round(
                get_memory_importance(key),
                2
            ),

        "learned_importance":
            round(
                get_learned_memory_importance(key),
                2
            ),

        "history":
            metadata.get(
                "importance_history",
                []
            )
    }


# =========================================
# RESET IMPORTANCE LEARNING
# =========================================

def reset_importance_learning(
    key
):
    """
    Mengembalikan learned importance
    ke nilai base importance.
    """

    if not key:
        return False

    metadata = get_metadata(
        key
    )

    if not metadata:
        return False

    return reset_learned_memory_importance(
        key
    )


# =========================================
# CLASSIFY RELEVANCE
# =========================================

def classify_relevance(
    relevance
):
    """
    Mengklasifikasikan tingkat relevansi
    memory.
    """

    relevance = normalize_relevance(
        relevance
    )

    if relevance >= HIGH_RELEVANCE:

        return "high"

    if relevance >= MEDIUM_RELEVANCE:

        return "medium"

    if relevance >= LOW_RELEVANCE:

        return "low"

    return "very_low"


# =========================================
# LEARN WITH CLASSIFICATION
# =========================================

def learn_importance_with_classification(
    key,
    relevance
):
    """
    Melakukan importance learning sekaligus
    mengklasifikasikan relevansi memory.
    """

    relevance = normalize_relevance(
        relevance
    )

    classification = classify_relevance(
        relevance
    )

    new_importance = learn_importance(
        key,
        relevance
    )

    return {
        "key": key,

        "relevance":
            round(
                relevance,
                4
            ),

        "classification":
            classification,

        "learned_importance":
            new_importance
    }