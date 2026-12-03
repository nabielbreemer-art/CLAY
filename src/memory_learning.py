from src.memory_behavior import (
    learn_memory_behavior,
    get_memory_behavior
)

from src.memory_metadata import (
    reinforce_memory
)


# =========================================
# NORMALIZE RELEVANCE
# =========================================

def normalize_relevance(
    relevance
):
    """
    Membatasi relevance ke range 0.0 - 1.0.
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

    return max(
        0.0,
        min(
            relevance,
            1.0
        )
    )


# =========================================
# LEARN FROM MEMORY FEEDBACK
# =========================================

def learn_from_memory_feedback(
    memory_key,
    relevance
):
    """
    Belajar dari feedback memory.

    Pipeline:

        feedback
            ↓
        behavior learning
            ↓
        reinforcement
            ↓
        updated behavior

    """

    if not memory_key:

        return None

    relevance = normalize_relevance(
        relevance
    )

    # =====================================
    # 1. BEHAVIOR LEARNING
    # =====================================

    behavior_score = (
        learn_memory_behavior(
            memory_key,
            relevance
        )
    )

    # =====================================
    # 2. REINFORCEMENT
    # =====================================

    reinforcement_result = False

    try:

        reinforcement_result = (
            reinforce_memory(
                memory_key
            )
        )

    except Exception:

        reinforcement_result = False

    # =====================================
    # NORMALIZE REINFORCEMENT RESULT
    # =====================================

    if isinstance(
        reinforcement_result,
        (int, float)
    ) and not isinstance(
        reinforcement_result,
        bool
    ):

        reinforcement_score = float(
            reinforcement_result
        )

    elif reinforcement_result:

        reinforcement_score = 1.0

    else:

        reinforcement_score = 0.0

    # =====================================
    # 3. GET UPDATED BEHAVIOR
    # =====================================

    try:

        behavior = get_memory_behavior(
            memory_key
        )

    except Exception:

        behavior = {}

    # =====================================
    # 4. RETURN
    # =====================================

    return {

        "key":
            memory_key,

        "relevance":
            relevance,

        "behavior_score":
            behavior_score,

        "reinforcement_score":
            reinforcement_score,

        "behavior":
            behavior
    }


# =========================================
# LEARN RELEVANT MEMORY
# =========================================

def learn_relevant_memory(
    memory_key
):
    """
    Shortcut untuk feedback relevan.
    """

    return learn_from_memory_feedback(
        memory_key,
        1.0
    )


# =========================================
# LEARN NEUTRAL MEMORY
# =========================================

def learn_neutral_memory(
    memory_key
):
    """
    Shortcut untuk feedback netral.
    """

    return learn_from_memory_feedback(
        memory_key,
        0.5
    )


# =========================================
# LEARN IRRELEVANT MEMORY
# =========================================

def learn_irrelevant_memory(
    memory_key
):
    """
    Shortcut untuk feedback tidak relevan.
    """

    return learn_from_memory_feedback(
        memory_key,
        0.0
    )