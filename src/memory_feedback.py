from src.memory_behavior import (
    learn_memory_behavior
)

import re


# =========================================
# CONSTANTS
# =========================================

RELEVANT_THRESHOLD = 0.65
NEUTRAL_THRESHOLD = 0.35

MAX_RELEVANCE_SCORE = 1.0


# =========================================
# NORMALIZE TEXT
# =========================================

def normalize_text(text):

    if text is None:
        return ""

    text = str(
        text
    ).lower().strip()

    text = re.sub(
        r"[^\w\s]",
        " ",
        text,
        flags=re.UNICODE
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.strip()


# =========================================
# TOKENIZE TEXT
# =========================================

def tokenize_text(text):

    normalized = normalize_text(
        text
    )

    if not normalized:
        return set()

    return set(
        normalized.split()
    )


# =========================================
# CALCULATE TEXT OVERLAP
# =========================================

def calculate_text_overlap(
    text_a,
    text_b
):

    words_a = tokenize_text(
        text_a
    )

    words_b = tokenize_text(
        text_b
    )

    if not words_a or not words_b:
        return 0.0

    intersection = (
        words_a
        &
        words_b
    )

    return round(
        len(intersection)
        /
        len(words_a),
        4
    )


# =========================================
# SAFE SCORE
# =========================================

def safe_score(
    value,
    default=0.0
):

    try:

        value = float(
            value
        )

    except (
        TypeError,
        ValueError
    ):

        value = default

    return max(
        0.0,
        value
    )


# =========================================
# NORMALIZE SEMANTIC SCORE
# =========================================

def normalize_semantic_score(
    score
):
    """
    Semantic score intelligent retrieval
    berada pada range 0.0 - 1.0.

    1.0 = sangat relevan
    0.0 = tidak relevan
    """

    score = safe_score(
        score
    )

    return max(
        0.0,
        min(
            score,
            1.0
        )
    )


# =========================================
# NORMALIZE CONTEXTUAL SCORE
# =========================================

def normalize_contextual_score(
    score
):
    """
    Contextual score berada pada range
    0.0 - 20.0.
    """

    score = safe_score(
        score
    )

    return max(
        0.0,
        min(
            score / 20.0,
            1.0
        )
    )


# =========================================
# CALCULATE MEMORY FEEDBACK
# =========================================

def calculate_memory_feedback(
    user_input,
    memory_key,
    memory_value,
    response,
    ranking=None
):
    """
    Mengevaluasi relevansi memory setelah
    CLAY menghasilkan jawaban.

    Faktor:

    1. Semantic relevance
    2. Contextual relevance
    3. Memory -> response overlap
    4. Question -> response overlap

    Bobot:

    semantic      = 40%
    contextual    = 20%
    memory        = 25%
    response      = 15%
    """

    if not memory_key:
        return None

    if memory_value is None:
        memory_value = ""

    if response is None:
        response = ""

    # =====================================
    # RANKING DATA
    # =====================================

    semantic_score = 0.0
    contextual_score = 0.0

    if isinstance(
        ranking,
        dict
    ):

        semantic_score = safe_score(
            ranking.get(
                "semantic_score",
                0
            )
        )

        contextual_score = safe_score(
            ranking.get(
                "contextual_score",
                0
            )
        )

    # =====================================
    # TEXT OVERLAP
    # =====================================

    memory_response_overlap = (
        calculate_text_overlap(
            memory_value,
            response
        )
    )

    question_response_overlap = (
        calculate_text_overlap(
            user_input,
            response
        )
    )

    # =====================================
    # NORMALIZATION
    # =====================================

    semantic_normalized = (
        normalize_semantic_score(
            semantic_score
        )
    )

    contextual_normalized = (
        normalize_contextual_score(
            contextual_score
        )
    )

    # =====================================
    # SCORE COMPONENTS
    # =====================================

    semantic_component = (
        semantic_normalized
        * 0.40
    )

    contextual_component = (
        contextual_normalized
        * 0.20
    )

    memory_component = (
        memory_response_overlap
        * 0.25
    )

    response_component = (
        question_response_overlap
        * 0.15
    )

    # =====================================
    # TOTAL RELEVANCE
    # =====================================

    relevance_score = (

        semantic_component

        +

        contextual_component

        +

        memory_component

        +

        response_component
    )

    relevance_score = max(
        0.0,
        min(
            relevance_score,
            MAX_RELEVANCE_SCORE
        )
    )

    # =====================================
    # CLASSIFICATION
    # =====================================

    if relevance_score >= RELEVANT_THRESHOLD:

        classification = "relevant"

        relevance = 1.0

    elif relevance_score >= NEUTRAL_THRESHOLD:

        classification = "neutral"

        relevance = 0.5

    else:

        classification = "irrelevant"

        relevance = 0.0

    # =====================================
    # RETURN
    # =====================================

    return {

        "memory_key":
            memory_key,

        "memory_value":
            memory_value,

        "semantic_score":
            round(
                semantic_score,
                4
            ),

        "semantic_normalized":
            round(
                semantic_normalized,
                4
            ),

        "contextual_score":
            round(
                contextual_score,
                4
            ),

        "contextual_normalized":
            round(
                contextual_normalized,
                4
            ),

        "memory_response_overlap":
            round(
                memory_response_overlap,
                4
            ),

        "question_response_overlap":
            round(
                question_response_overlap,
                4
            ),

        "semantic_component":
            round(
                semantic_component,
                4
            ),

        "contextual_component":
            round(
                contextual_component,
                4
            ),

        "memory_component":
            round(
                memory_component,
                4
            ),

        "response_component":
            round(
                response_component,
                4
            ),

        "relevance_score":
            round(
                relevance_score,
                4
            ),

        "relevance":
            relevance,

        "classification":
            classification
    }


# =========================================
# APPLY MEMORY FEEDBACK
# =========================================

def apply_memory_feedback(
    user_input,
    memory_key,
    memory_value,
    response,
    ranking=None
):
    """
    Mengevaluasi memory dan memberikan
    feedback kepada memory behavior.
    """

    if not memory_key:
        return None

    feedback = calculate_memory_feedback(
        user_input=user_input,
        memory_key=memory_key,
        memory_value=memory_value,
        response=response,
        ranking=ranking
    )

    if not feedback:
        return None

    relevance = feedback.get(
        "relevance",
        0.0
    )

    # =====================================
    # LEARN BEHAVIOR
    # =====================================

    behavior_score = (
        learn_memory_behavior(
            memory_key,
            relevance
        )
    )

    feedback[
        "behavior_score"
    ] = behavior_score

    return feedback


# =========================================
# APPLY FEEDBACK TO RANKING
# =========================================

def apply_feedback_to_ranking(
    user_input,
    response,
    ranking
):

    if not isinstance(
        ranking,
        dict
    ):
        return None

    memory_key = ranking.get(
        "key"
    )

    memory_value = ranking.get(
        "value"
    )

    if not memory_key:
        return None

    return apply_memory_feedback(
        user_input=user_input,
        memory_key=memory_key,
        memory_value=memory_value,
        response=response,
        ranking=ranking
    )


# =========================================
# FEEDBACK QUALITY
# =========================================

def get_feedback_quality(
    feedback
):

    if not isinstance(
        feedback,
        dict
    ):
        return "unknown"

    relevance_score = safe_score(
        feedback.get(
            "relevance_score",
            0
        )
    )

    if relevance_score >= 0.75:
        return "strong"

    if relevance_score >= 0.50:
        return "moderate"

    if relevance_score >= 0.25:
        return "weak"

    return "unknown"


# =========================================
# GET FEEDBACK SUMMARY
# =========================================

def get_feedback_summary(
    feedback
):

    if not isinstance(
        feedback,
        dict
    ):
        return {}

    return {

        "memory_key":
            feedback.get(
                "memory_key"
            ),

        "relevance_score":
            feedback.get(
                "relevance_score",
                0.0
            ),

        "relevance":
            feedback.get(
                "relevance",
                0.0
            ),

        "classification":
            feedback.get(
                "classification",
                "unknown"
            ),

        "behavior_score":
            feedback.get(
                "behavior_score",
                0.0
            ),

        "quality":
            get_feedback_quality(
                feedback
            )
    }