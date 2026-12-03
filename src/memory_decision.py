from src.memory_behavior import (
    get_behavior_score,
    get_relevance_statistics
)

from src.memory_metadata import (
    get_memory_status,
    get_metadata
)


# =========================================
# BASE DECISION THRESHOLDS
# =========================================

BASE_THRESHOLDS = {

    "use":
        0.55,

    "maybe":
        0.35
}


# =========================================
# NORMALIZE VALUE
# =========================================

def normalize_score(
    value,
    minimum=0.0,
    maximum=100.0
):
    """
    Normalisasi nilai agar berada
    di antara minimum dan maximum.
    """

    try:

        value = float(
            value
        )

    except (
        TypeError,
        ValueError
    ):

        value = minimum

    return max(
        minimum,
        min(
            value,
            maximum
        )
    )


# =========================================
# PRIORITY WEIGHT
# =========================================

def get_priority_weight(
    key
):
    """
    Mengubah priority memory menjadi
    bobot decision engine.

    Priority:
        0 - 100

    Weight:
        0.00 - 0.10
    """

    try:

        metadata = get_metadata(
            key
        )

    except Exception:

        metadata = {}

    if not isinstance(
        metadata,
        dict
    ):

        metadata = {}

    priority = metadata.get(
        "priority",
        0
    )

    priority = normalize_score(
        priority,
        0.0,
        100.0
    )

    priority_component = (
        priority / 100.0
    )

    weight = (
        priority_component * 0.10
    )

    return round(
        weight,
        4
    )


# =========================================
# IMPORTANCE WEIGHT
# =========================================

def get_importance_weight(
    key
):
    """
    Mengubah learned importance menjadi
    bobot decision engine.

    Weight:
        0.00 - 0.10
    """

    try:

        from src.memory_metadata import (
            get_learned_memory_importance
        )

        learned_importance = (
            get_learned_memory_importance(
                key
            )
        )

    except Exception:

        learned_importance = 0.0

    learned_importance = normalize_score(
        learned_importance,
        0.0,
        100.0
    )

    importance_component = (
        learned_importance / 100.0
    )

    weight = (
        importance_component * 0.10
    )

    return round(
        weight,
        4
    )


# =========================================
# GET BEHAVIOR DATA
# =========================================

def get_behavior_data(
    key
):
    """
    Mengambil seluruh data behavior
    yang diperlukan decision engine.
    """

    try:

        behavior_score = normalize_score(
            get_behavior_score(
                key
            )
        )

    except Exception:

        behavior_score = 0.0

    try:

        statistics = (
            get_relevance_statistics(
                key
            )
        )

    except Exception:

        statistics = {}

    if not isinstance(
        statistics,
        dict
    ):

        statistics = {}

    relevance_rate = normalize_score(
        statistics.get(
            "relevance_rate",
            0
        ),
        0.0,
        1.0
    )

    try:

        total_feedback = int(
            statistics.get(
                "total",
                0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        total_feedback = 0

    total_feedback = max(
        0,
        total_feedback
    )

    return {

        "behavior_score":
            behavior_score,

        "relevance_rate":
            relevance_rate,

        "total_feedback":
            total_feedback
    }


# =========================================
# ADAPTIVE THRESHOLD
# =========================================

def get_adaptive_thresholds(
    key
):
    """
    Menghasilkan threshold adaptif
    berdasarkan pengalaman memory.
    """

    data = get_behavior_data(
        key
    )

    behavior_score = data[
        "behavior_score"
    ]

    relevance_rate = data[
        "relevance_rate"
    ]

    total_feedback = data[
        "total_feedback"
    ]

    use_threshold = (
        BASE_THRESHOLDS[
            "use"
        ]
    )

    maybe_threshold = (
        BASE_THRESHOLDS[
            "maybe"
        ]
    )

    # =====================================
    # EXPERIENCE
    # =====================================

    experience_factor = min(
        total_feedback / 10.0,
        1.0
    )

    # =====================================
    # BEHAVIOR QUALITY
    # =====================================

    behavior_factor = (
        behavior_score / 100.0
    )

    # =====================================
    # RELEVANCE QUALITY
    # =====================================

    relevance_factor = (
        relevance_rate
    )

    # =====================================
    # ADAPTIVE TRUST
    # =====================================

    adaptive_trust = (

        behavior_factor * 0.40

        +

        relevance_factor * 0.40

        +

        experience_factor * 0.20
    )

    adaptive_trust = max(
        0.0,
        min(
            adaptive_trust,
            1.0
        )
    )

    # =====================================
    # THRESHOLD REDUCTION
    # =====================================

    threshold_reduction = (
        adaptive_trust * 0.10
    )

    use_threshold = (
        use_threshold
        - threshold_reduction
    )

    maybe_reduction = (
        adaptive_trust * 0.05
    )

    maybe_threshold = (
        maybe_threshold
        - maybe_reduction
    )

    # =====================================
    # SAFETY LIMIT
    # =====================================

    use_threshold = max(
        0.45,
        min(
            use_threshold,
            0.55
        )
    )

    maybe_threshold = max(
        0.25,
        min(
            maybe_threshold,
            0.35
        )
    )

    # =====================================
    # IDENTITY THRESHOLD
    # =====================================

    try:

        metadata = get_metadata(
            key
        )

    except Exception:

        metadata = {}

    category = ""

    if isinstance(
        metadata,
        dict
    ):

        category = metadata.get(
            "category",
            ""
        )

    if category == "identity":

        use_threshold = min(
            use_threshold,
            0.50
        )

    # =====================================
    # ORDER SAFETY
    # =====================================

    if maybe_threshold >= use_threshold:

        maybe_threshold = (
            use_threshold - 0.10
        )

    return {

        "use":
            round(
                use_threshold,
                4
            ),

        "maybe":
            round(
                maybe_threshold,
                4
            ),

        "adaptive_trust":
            round(
                adaptive_trust,
                4
            ),

        "experience_factor":
            round(
                experience_factor,
                4
            )
    }


# =========================================
# BEHAVIOR CONFIDENCE
# =========================================

def get_behavior_confidence(
    key
):
    """
    Menghitung confidence berdasarkan:

    - behavior score
    - jumlah feedback
    """

    data = get_behavior_data(
        key
    )

    behavior_score = data[
        "behavior_score"
    ]

    total_feedback = data[
        "total_feedback"
    ]

    score_component = (
        behavior_score / 100.0
    )

    experience_component = min(
        total_feedback / 10.0,
        1.0
    )

    confidence = (

        score_component * 0.60

        +

        experience_component * 0.40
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
# RELEVANCE CONFIDENCE
# =========================================

def get_relevance_confidence(
    key
):
    """
    Menghitung confidence berdasarkan:

    - relevance rate
    - jumlah feedback
    """

    data = get_behavior_data(
        key
    )

    relevance_rate = data[
        "relevance_rate"
    ]

    total_feedback = data[
        "total_feedback"
    ]

    experience_factor = min(
        total_feedback / 10.0,
        1.0
    )

    confidence = (

        relevance_rate

        *

        (
            0.50
            +
            (
                experience_factor
                * 0.50
            )
        )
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
# CONFIDENCE WEIGHT
# =========================================

def get_confidence_weight(
    ranking
):
    """
    Mengubah adaptive confidence menjadi
    bobot tambahan decision engine.

    adaptive_confidence:
        0.0 -> 0.00
        0.5 -> 0.075
        1.0 -> 0.15

    Maximum weight:
        0.15
    """

    if not isinstance(
        ranking,
        dict
    ):

        return 0.0

    adaptive_confidence = normalize_score(
        ranking.get(
            "adaptive_confidence",
            0
        ),
        0.0,
        1.0
    )

    weight = (
        adaptive_confidence
        * 0.15
    )

    return round(
        weight,
        4
    )


# =========================================
# DECISION SCORE
# =========================================

def calculate_decision_score(
    ranking
):
    """
    Menghitung decision score memory.

    Score mempertimbangkan:

    - semantic match
    - contextual match
    - behavior
    - relevance
    - adaptive confidence
    - learned importance
    - reinforcement
    - consolidation
    - priority
    - semantic priority bonus
    - confidence weight
    """

    if not isinstance(
        ranking,
        dict
    ):

        return 0.0

    # =====================================
    # BEHAVIOR
    # =====================================

    behavior_score = normalize_score(
        ranking.get(
            "behavior_score",
            0
        )
    )

    behavior_component = (
        behavior_score / 100.0
    )

    # =====================================
    # RELEVANCE
    # =====================================

    relevance_rate = normalize_score(
        ranking.get(
            "behavior_relevance_rate",
            0
        ),
        0.0,
        1.0
    )

    # =====================================
    # CONFIDENCE
    # =====================================

    adaptive_confidence = normalize_score(
        ranking.get(
            "adaptive_confidence",
            0
        ),
        0.0,
        1.0
    )

    adaptive_confidence_component = (
        adaptive_confidence
    )

    # =====================================
    # IMPORTANCE
    # =====================================

    learned_importance = normalize_score(
        ranking.get(
            "learned_importance",
            0
        )
    )

    importance_component = (
        learned_importance / 100.0
    )

    # =====================================
    # REINFORCEMENT
    # =====================================

    reinforcement_score = normalize_score(
        ranking.get(
            "reinforcement_score",
            0
        ),
        0.0,
        25.0
    )

    reinforcement_component = (
        reinforcement_score / 25.0
    )

    # =====================================
    # CONSOLIDATION
    # =====================================

    consolidation_score = normalize_score(
        ranking.get(
            "consolidation_score",
            0
        ),
        0.0,
        1.0
    )

    consolidation_component = (
        consolidation_score
    )

    # =====================================
    # PRIORITY
    # =====================================

    key = ranking.get(
        "key"
    )

    priority_weight = (
        get_priority_weight(
            key
        )
    )

    # =====================================
    # SEMANTIC
    # =====================================

    semantic_score = normalize_score(
        ranking.get(
            "semantic_score",
            0
        ),
        0.0,
        10.0
    )

    semantic_component = (
        semantic_score / 10.0
    )

    # =====================================
    # STRONG SEMANTIC MATCH
    # =====================================

    semantic_priority_bonus = 0.0

    if semantic_score >= 8:

        semantic_priority_bonus = 0.15

    elif semantic_score >= 6:

        semantic_priority_bonus = 0.12

    elif semantic_score >= 4:

        semantic_priority_bonus = 0.06

    # =====================================
    # CONTEXT
    # =====================================

    contextual_score = normalize_score(
        ranking.get(
            "contextual_score",
            0
        ),
        0.0,
        20.0
    )

    contextual_component = (
        contextual_score / 20.0
    )

    # =====================================
    # CONFIDENCE WEIGHT
    # =====================================

    confidence_weight = (
        get_confidence_weight(
            ranking
        )
    )

    # =====================================
    # WEIGHTED DECISION
    # =====================================

    decision_score = (

        semantic_component * 0.15

        +

        contextual_component * 0.10

        +

        behavior_component * 0.20

        +

        relevance_rate * 0.15

        +

        adaptive_confidence_component * 0.05

        +

        importance_component * 0.05

        +

        reinforcement_component * 0.05

        +

        consolidation_component * 0.05

        +

        priority_weight

        +

        confidence_weight

        +

        semantic_priority_bonus
    )

    return round(
        max(
            0.0,
            min(
                decision_score,
                1.0
            )
        ),
        4
    )


# =========================================
# CLASSIFY DECISION
# =========================================

def classify_memory_decision(
    decision_score,
    key=None
):
    """
    Mengubah decision score menjadi:

        USE
        MAYBE
        REJECT
    """

    decision_score = normalize_score(
        decision_score,
        0.0,
        1.0
    )

    if not key:

        thresholds = (
            BASE_THRESHOLDS
        )

    else:

        thresholds = (
            get_adaptive_thresholds(
                key
            )
        )

    # =====================================
    # IDENTITY PROTECTION
    # =====================================

    if key:

        try:

            metadata = get_metadata(
                key
            )

        except Exception:

            metadata = {}

        if isinstance(
            metadata,
            dict
        ):

            category = metadata.get(
                "category",
                ""
            )

            if (
                category == "identity"
                and decision_score >= 0.45
            ):

                return "USE"

    # =====================================
    # USE
    # =====================================

    if decision_score >= (
        thresholds["use"]
    ):

        return "USE"

    # =====================================
    # MAYBE
    # =====================================

    if decision_score >= (
        thresholds["maybe"]
    ):

        return "MAYBE"

    # =====================================
    # REJECT
    # =====================================

    return "REJECT"


# =========================================
# EVALUATE MEMORY DECISION
# =========================================

def evaluate_memory_decision(
    ranking
):
    """
    Mengevaluasi satu memory secara lengkap.
    """

    if not isinstance(
        ranking,
        dict
    ):

        return {

            "decision":
                "REJECT",

            "decision_score":
                0.0,

            "final_confidence":
                0.0,

            "reason":
                "Invalid ranking"
        }

    key = ranking.get(
        "key"
    )

    if not key:

        return {

            "decision":
                "REJECT",

            "decision_score":
                0.0,

            "final_confidence":
                0.0,

            "reason":
                "Memory key tidak ditemukan"
        }

    # =====================================
    # STATUS
    # =====================================

    status = ranking.get(
        "status"
    )

    if status == "expired":

        return {

            "key":
                key,

            "decision":
                "REJECT",

            "decision_score":
                0.0,

            "final_confidence":
                0.0,

            "reason":
                "Memory expired"
        }

    # =====================================
    # SCORE
    # =====================================

    decision_score = (
        calculate_decision_score(
            ranking
        )
    )

    # =====================================
    # CLASSIFICATION
    # =====================================

    decision = (
        classify_memory_decision(
            decision_score,
            key
        )
    )

    # =====================================
    # CONFIDENCE
    # =====================================

    behavior_confidence = (
        get_behavior_confidence(
            key
        )
    )

    relevance_confidence = (
        get_relevance_confidence(
            key
        )
    )

    adaptive_confidence = normalize_score(
        ranking.get(
            "adaptive_confidence",
            0
        ),
        0.0,
        1.0
    )

    # =====================================
    # FINAL CONFIDENCE
    # =====================================

    final_confidence = (

        decision_score * 0.50

        +

        behavior_confidence * 0.25

        +

        relevance_confidence * 0.25
    )

    # =====================================
    # IDENTITY CONFIDENCE PROTECTION
    # =====================================

    try:

        metadata = get_metadata(
            key
        )

    except Exception:

        metadata = {}

    if isinstance(
        metadata,
        dict
    ):

        if (
            metadata.get(
                "category"
            ) == "identity"

            and

            ranking.get(
                "semantic_score",
                0
            ) >= 0.8

            and

            adaptive_confidence >= 0.8
        ):

            final_confidence = max(
                final_confidence,
                0.80
            )

    final_confidence = round(
        max(
            0.0,
            min(
                final_confidence,
                1.0
            )
        ),
        4
    )

    # =====================================
    # THRESHOLDS
    # =====================================

    thresholds = (
        get_adaptive_thresholds(
            key
        )
    )

    # =====================================
    # REASON
    # =====================================

    if decision == "USE":

        reason = (
            "Memory memiliki relevansi "
            "dan confidence yang cukup kuat."
        )

    elif decision == "MAYBE":

        reason = (
            "Memory memiliki sebagian "
            "sinyal relevansi tetapi "
            "belum cukup kuat."
        )

    else:

        reason = (
            "Memory tidak memiliki "
            "sinyal relevansi yang cukup."
        )

    return {

        "key":
            key,

        "decision":
            decision,

        "decision_score":
            decision_score,

        "final_confidence":
            final_confidence,

        "behavior_confidence":
            behavior_confidence,

        "relevance_confidence":
            relevance_confidence,

        "adaptive_use_threshold":
            thresholds[
                "use"
            ],

        "adaptive_maybe_threshold":
            thresholds[
                "maybe"
            ],

        "adaptive_trust":
            thresholds[
                "adaptive_trust"
            ],

        "experience_factor":
            thresholds[
                "experience_factor"
            ],

        "reason":
            reason
    }


# =========================================
# GET BEST MEMORY DECISION
# =========================================

def get_best_memory_decision(
    rankings
):
    """
    Memilih memory terbaik dari kumpulan
    ranking memory.
    """

    if not rankings:

        return {}

    evaluated = []

    for ranking in rankings:

        decision = (
            evaluate_memory_decision(
                ranking
            )
        )

        if not decision:

            continue

        item = dict(
            ranking
        )

        item.update(
            decision
        )

        evaluated.append(
            item
        )

    if not evaluated:

        return {}

    priority = {

        "USE":
            3,

        "MAYBE":
            2,

        "REJECT":
            1
    }

    evaluated.sort(

        key=lambda item: (

            priority.get(
                item.get(
                    "decision"
                ),
                0
            ),

            item.get(
                "final_confidence",
                0
            ),

            item.get(
                "decision_score",
                0
            ),

            item.get(
                "final_score",
                0
            )
        ),

        reverse=True
    )

    best = evaluated[0]

    if best.get(
        "decision"
    ) == "REJECT":

        return {}

    return best


# =========================================
# GET DECISION PROFILE
# =========================================

def get_memory_decision_profile(
    ranking
):
    """
    Mengambil profile decision memory.
    """

    decision = (
        evaluate_memory_decision(
            ranking
        )
    )

    if not decision:

        return {}

    return {

        "key":
            decision.get(
                "key"
            ),

        "decision":
            decision.get(
                "decision"
            ),

        "decision_score":
            decision.get(
                "decision_score",
                0
            ),

        "final_confidence":
            decision.get(
                "final_confidence",
                0
            ),

        "behavior_confidence":
            decision.get(
                "behavior_confidence",
                0
            ),

        "relevance_confidence":
            decision.get(
                "relevance_confidence",
                0
            ),

        "adaptive_use_threshold":
            decision.get(
                "adaptive_use_threshold",
                0
            ),

        "adaptive_maybe_threshold":
            decision.get(
                "adaptive_maybe_threshold",
                0
            ),

        "adaptive_trust":
            decision.get(
                "adaptive_trust",
                0
            ),

        "experience_factor":
            decision.get(
                "experience_factor",
                0
            ),

        "reason":
            decision.get(
                "reason",
                ""
            )
    }


# =========================================
# MEMORY USAGE DECISION
# =========================================

def decide_memory_usage(
    memory
):
    """
    USE    = memory sangat relevan
    MAYBE  = memory cukup relevan
    IGNORE = memory tidak cukup relevan
    """

    if not isinstance(
        memory,
        dict
    ):

        return "IGNORE"

    key = memory.get(
        "key"
    )

    if not key:

        return "IGNORE"

    score = (
        calculate_decision_score(
            memory
        )
    )

    decision = (
        classify_memory_decision(
            score,
            key
        )
    )

    if decision == "REJECT":

        return "IGNORE"

    return decision