from src.memory import (
    get_recent_memory
)

from src.memory_metadata import (
    get_memory_score_with_decay,
    record_memory_usage,
    get_memory_status,
    get_metadata,
    reinforce_memory,
    get_reinforcement_score,
    calculate_adaptive_confidence,
    get_memory_type,
    consolidate_memory,
    get_learned_memory_importance
)

from src.memory_behavior import (
    get_behavior_score,
    get_relevance_statistics
)

from src.memory_type import (
    get_memory_type as resolve_memory_type
)


# =========================================
# SEMANTIC KEYWORD MAP
# =========================================

SEMANTIC_MAP = {

    # =========================================
    # IDENTITY
    # =========================================

    "name": [
        "nama",
        "siapa saya",
        "siapa nama saya",
        "nama saya",
        "panggilan",
        "identitas saya",
        "identitas pengguna",
    ],

    # =========================================
    # PROGRAMMING LANGUAGE
    # =========================================

    "programming_language": [
        "bahasa pemrograman",
        "bahasa coding",
        "bahasa yang saya gunakan",
        "bahasa yang saya pakai",
        "programming language",
        "coding language",
    ],

    # =========================================
    # PROJECT
    # =========================================

    "project": [
        "project saya",
        "proyek saya",
        "project apa",
        "proyek apa",
        "nama project",
        "nama proyek",
        "sedang membuat apa",
        "sedang mengembangkan apa",
        "aplikasi yang saya buat",
        "project yang saya buat",
        "proyek yang saya buat",
    ],

    # =========================================
    # CURRENT TASK
    # =========================================

    "current_task": [
        "tugas saya",
        "tugas saya sekarang",
        "apa tugas saya",
        "apa tugas saya sekarang",
        "tugas sekarang",
        "pekerjaan saya",
        "pekerjaan saya sekarang",
        "pekerjaan sekarang",
        "yang sedang saya kerjakan",
        "sedang saya kerjakan",
        "sedang dikerjakan",
        "yang sedang saya buat",
        "sedang saya buat",
        "yang sedang saya kembangkan",
        "sedang saya kembangkan",
        "current task",
        "task saya",
        "task sekarang",
    ],

    # =========================================
    # CURRENT LEARNING
    # =========================================

    "current_learning": [
        "sedang belajar",
        "sedang saya pelajari",
        "apa yang saya pelajari",
        "apa yang sedang saya pelajari",
        "yang sedang saya pelajari",
        "pelajaran saya",
        "yang saya pelajari",
        "belajar apa",
        "sedang belajar apa",
        "apa yang sedang saya belajar",
        "current learning",
        "pembelajaran saya",
    ],

    # =========================================
    # TASK GOAL
    # =========================================

    "task_goal": [
        "tujuan tugas",
        "tujuan task",
        "tujuan pekerjaan",
        "target tugas",
        "target pekerjaan",
        "apa tujuan tugas saya",
        "apa target tugas saya",
        "task goal",
        "goal tugas",
    ],

    # =========================================
    # PROJECT GOAL
    # =========================================

    "project_goal": [
        "tujuan project",
        "tujuan proyek",
        "tujuan project saya",
        "tujuan proyek saya",
        "apa tujuan project saya",
        "apa tujuan proyek saya",
        "goal project",
        "goal proyek",
        "project goal",
        "target project",
        "target proyek",
        "target project saya",
        "target proyek saya",
        "untuk apa project saya",
        "untuk apa proyek saya",
        "project ini dibuat untuk apa",
        "proyek ini dibuat untuk apa",
        "project dibuat untuk",
        "proyek dibuat untuk",
    ],
}

# =========================================
# MEMORY CATEGORY MAP
# =========================================

CATEGORY_MAP = {

    "name":
        "identity",

    "project":
        "project",

    "current_task":
        "task",

    "current_learning":
        "learning",

    "programming_language":
        "technology",

    "task_goal":
        "goal",

    "project_goal":
        "goal",

    "preference":
        "preference"
}


# =========================================
# NORMALIZE TEXT
# =========================================

def normalize_text(
    text
):
    if text is None:
        return ""

    return str(
        text
    ).lower().strip()


# =========================================
# SEMANTIC SCORE
# =========================================

def calculate_semantic_score(
    user_input,
    key
):
    text = normalize_text(
        user_input
    )

    keywords = SEMANTIC_MAP.get(
        key,
        []
    )

    if not text:
        return 0

    score = 0

    for keyword in keywords:

        if keyword in text:

            if len(keyword) >= 8:
                score += 2

            else:
                score += 1

    if score <= 0:
        return 0

    return min(
        score,
        10
    )


# =========================================
# CONTEXTUAL SCORE
# =========================================

def calculate_contextual_score(
    user_input,
    key
):
    text = normalize_text(
        user_input
    )

    if not text:
        return 0

    context_keywords = {

        "name": [
            "saya",
            "aku",
            "nama",
            "siapa"
        ],

        "project": [
            "project",
            "proyek",
            "projek"
        ],

        "current_task": [
            "sedang",
            "dikerjakan",
            "tugas"
        ],

        "current_learning": [
            "belajar",
            "dipelajari",
            "mempelajari"
        ],

        "programming_language": [
            "bahasa",
            "pemrograman",
            "coding"
        ]
    }

    keywords = context_keywords.get(
        key,
        []
    )

    score = 0

    for keyword in keywords:

        if keyword in text:
            score += 1

    return min(
        score,
        20
    )


# =========================================
# GET MEMORY CATEGORY
# =========================================

def get_memory_category(
    key
):
    metadata = get_metadata(
        key
    )

    if isinstance(
        metadata,
        dict
    ):

        category = metadata.get(
            "category"
        )

        if category:
            return category

    return CATEGORY_MAP.get(
        key,
        "general"
    )


# =========================================
# GET BEHAVIOR DATA
# =========================================

def get_behavior_data(
    key
):
    try:

        behavior_score = float(
            get_behavior_score(
                key
            )
        )

    except (
        TypeError,
        ValueError,
        Exception
    ):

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

    try:

        relevance_rate = float(
            statistics.get(
                "relevance_rate",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        relevance_rate = 0.0

    return {

        "behavior_score":
            max(
                0.0,
                min(
                    behavior_score,
                    100.0
                )
            ),

        "relevance_rate":
            max(
                0.0,
                min(
                    relevance_rate,
                    1.0
                )
            )
    }


# =========================================
# GET MEMORY VALUE
# =========================================

def get_memory_value(
    key
):
    try:

        from src.memory_manager import (
            get_profile_memory
        )

        profile = (
            get_profile_memory()
        )

        if isinstance(
            profile,
            dict
        ):
            return profile.get(
                key
            )

    except Exception:
        pass

    return None


# =========================================
# MEMORY TYPE BONUS
# =========================================

def get_memory_type_bonus(
    memory_type
):
    if memory_type == "long_term":
        return 10

    if memory_type == "short_term":
        return 3

    return 0


# =========================================
# CONSOLIDATION BONUS
# =========================================

def get_consolidation_bonus(
    consolidation
):
    if consolidation == "core":
        return 5

    if consolidation == "long_term":
        return 3

    if consolidation == "medium":
        return 0

    return 0


# =========================================
# CONSOLIDATION SCORE BONUS
# =========================================

def get_consolidation_score_bonus(
    consolidation_score
):
    try:

        score = float(
            consolidation_score
        )

    except (
        TypeError,
        ValueError
    ):

        score = 0.0

    return round(
        max(
            0.0,
            min(
                score,
                1.0
            )
        )
        * 0.10,
        2
    )


# =========================================
# BEHAVIOR ADAPTIVE BONUS
# =========================================

def get_behavior_adaptive_bonus(
    key
):
    data = get_behavior_data(
        key
    )

    behavior_score = (
        data["behavior_score"]
    )

    relevance_rate = (
        data["relevance_rate"]
    )

    adaptive_bonus = (

        behavior_score
        * 0.10
        *

        (
            0.50
            +
            relevance_rate
        )
    )

    return {

        "behavior_score":
            round(
                behavior_score,
                2
            ),

        "behavior_adaptive_bonus":
            round(
                adaptive_bonus,
                2
            ),

        "behavior_relevance_rate":
            round(
                relevance_rate,
                4
            )
    }


# =========================================
# BUILD MEMORY CANDIDATE
# =========================================

def build_memory_candidate(
    user_input,
    key,
    value
):
    if not key:
        return None

    # =====================================
    # CATEGORY
    # =====================================

    category = (
        get_memory_category(
            key
        )
    )

    # =====================================
    # SEMANTIC
    # =====================================

    semantic_score = (
        calculate_semantic_score(
            user_input,
            key
        )
    )

    # =====================================
    # CONTEXT
    # =====================================

    contextual_score = (
        calculate_contextual_score(
            user_input,
            key
        )
    )

    # =====================================
    # MEMORY SCORE
    # =====================================

    memory_score = (
        get_memory_score_with_decay(
            key
        )
    )

    # =====================================
    # REINFORCEMENT
    # =====================================

    reinforcement_score = (
        get_reinforcement_score(
            key
        )
    )

    # =====================================
    # BEHAVIOR
    # =====================================

    behavior_data = (
        get_behavior_adaptive_bonus(
            key
        )
    )

    behavior_score = (
        behavior_data[
            "behavior_score"
        ]
    )

    behavior_adaptive_bonus = (
        behavior_data[
            "behavior_adaptive_bonus"
        ]
    )

    behavior_relevance_rate = (
        behavior_data[
            "behavior_relevance_rate"
        ]
    )

    # =====================================
    # CONFIDENCE
    # =====================================

    adaptive_confidence = (
        calculate_adaptive_confidence(
            key
        )
    )

    # =====================================
    # LEARNED IMPORTANCE
    # =====================================

    try:

        learned_importance = float(
            get_learned_memory_importance(
                key
            )
        )

    except (
        TypeError,
        ValueError,
        Exception
    ):

        learned_importance = 0.0

    learned_importance = max(
        0.0,
        min(
            learned_importance,
            100.0
        )
    )

    learned_importance_bonus = (
        round(
            learned_importance
            * 0.20,
            2
        )
    )

    # =====================================
    # MEMORY TYPE
    # =====================================

    try:

        memory_type = (
            resolve_memory_type(
                key
            )
        )

    except Exception:

        try:

            memory_type = (
                get_memory_type(
                    key
                )
            )

        except Exception:

            memory_type = "unknown"

    # =====================================
    # CONSOLIDATION
    # =====================================

    try:

        consolidation_data = (
            consolidate_memory(
                key
            )
        )

    except Exception:

        consolidation_data = {}

    if not isinstance(
        consolidation_data,
        dict
    ):
        consolidation_data = {}

    consolidation = (
        consolidation_data.get(
            "consolidation",
            "medium"
        )
    )

    try:

        consolidation_score = float(
            consolidation_data.get(
                "consolidation_score",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        consolidation_score = 0.0

    # =====================================
    # BONUSES
    # =====================================

    memory_type_bonus = (
        get_memory_type_bonus(
            memory_type
        )
    )

    consolidation_bonus = (
        get_consolidation_bonus(
            consolidation
        )
    )

    consolidation_score_bonus = (
        get_consolidation_score_bonus(
            consolidation_score
        )
    )

    confidence_bonus = round(
        adaptive_confidence
        * 10,
        2
    )

    # =====================================
    # STATUS
    # =====================================

    status = get_memory_status(
        key
    )

    # =====================================
    # FINAL SCORE
    # =====================================

    semantic_weight = (
        semantic_score * 20
    )

    contextual_weight = (
        contextual_score * 5
    )

    reinforcement_bonus = min(
        reinforcement_score,
        25
    )

    final_score = (

        semantic_weight

        +

        contextual_weight

        +

        memory_score

        +

        reinforcement_bonus

        +

        behavior_adaptive_bonus

        +

        memory_type_bonus

        +

        consolidation_bonus

        +

        consolidation_score_bonus

        +

        confidence_bonus

        +

        learned_importance_bonus
    )

    return {

        "key":
            key,

        "category":
            category,

        "semantic_score":
            semantic_score,

        "contextual_score":
            contextual_score,

        "memory_score":
            memory_score,

        "reinforcement_score":
            reinforcement_score,

        "behavior_score":
            round(
                behavior_score,
                2
            ),

        "behavior_adaptive_bonus":
            round(
                behavior_adaptive_bonus,
                2
            ),

        "behavior_relevance_rate":
            round(
                behavior_relevance_rate,
                4
            ),

        "adaptive_confidence":
            round(
                adaptive_confidence,
                4
            ),

        "learned_importance":
            round(
                learned_importance,
                2
            ),

        "learned_importance_bonus":
            learned_importance_bonus,

        "memory_type":
            memory_type,

        "consolidation":
            consolidation,

        "consolidation_score":
            round(
                consolidation_score,
                4
            ),

        "memory_type_bonus":
            memory_type_bonus,

        "consolidation_bonus":
            consolidation_bonus,

        "consolidation_score_bonus":
            consolidation_score_bonus,

        "confidence_bonus":
            confidence_bonus,

        "status":
            status,

        "final_score":
            round(
                final_score,
                2
            ),

        "value":
            value
    }


# =========================================
# BUILD MEMORY CANDIDATES
# =========================================

def build_memory_candidates(
    user_input
):
    """
    Membangun seluruh kandidat memory
    yang relevan terhadap user input.
    """

    if not user_input:
        return []

    profile = {}

    try:

        from src.memory_manager import (
            get_profile_memory
        )

        profile = (
            get_profile_memory()
        )

    except Exception:

        profile = {}

    if not isinstance(
        profile,
        dict
    ):
        profile = {}

    candidates = []

    for key, value in profile.items():

        semantic_score = (
            calculate_semantic_score(
                user_input,
                key
            )
        )

        contextual_score = (
            calculate_contextual_score(
                user_input,
                key
            )
        )

        # =================================
        # FILTER RELEVANCE
        # =================================

        if (
            semantic_score <= 0
            and contextual_score <= 0
        ):
            continue

        candidate = (
            build_memory_candidate(
                user_input,
                key,
                value
            )
        )

        if candidate:

            candidates.append(
                candidate
            )

    # =====================================
    # SORT
    # =====================================

    candidates.sort(
        key=lambda item:
            item.get(
                "final_score",
                0
            ),
        reverse=True
    )

    return candidates


# =========================================
# INTELLIGENT MEMORY SEARCH
# =========================================

def find_intelligent_memory(
    user_input
):
    candidates = (
        build_memory_candidates(
            user_input
        )
    )

    if not candidates:
        return {}

    best = candidates[0]

    return {
        best["key"]:
            best["value"]
    }


# =========================================
# GET BEST INTELLIGENT MEMORY
# =========================================

def get_best_intelligent_memory(
    user_input
):
    candidates = (
        build_memory_candidates(
            user_input
        )
    )

    if not candidates:
        return {}

    return candidates[0]


# =========================================
# RECORD INTELLIGENT MEMORY USAGE
# =========================================

def record_intelligent_memory_usage(
    memory
):
    if not isinstance(
        memory,
        dict
    ):
        return False

    key = memory.get(
        "key"
    )

    if not key:
        return False

    return record_memory_usage(
        key
    )


# =========================================
# REINFORCE INTELLIGENT MEMORY
# =========================================

def reinforce_intelligent_memory(
    key,
    relevance=1.0
):
    if not key:
        return False

    return reinforce_memory(
        key,
        relevance
    )