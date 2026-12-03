import threading

from src.memory_manager import (
    get_profile_memory,
    get_memory_priority
)

from src.intelligent_retrieval import (
    build_memory_candidates
)

from src.memory_metadata import (
    get_memory_type,
    consolidate_memory,
    calculate_adaptive_confidence,
    get_memory_status
)

from src.memory_type import (
    SHORT_TERM,
    LONG_TERM,
    get_memory_type as classify_memory_type
)

from src.memory_decision import (
    get_best_memory_decision
)


# =========================================
# MEMORY LABELS
# =========================================

MEMORY_LABELS = {

    "name":
        "Nama pengguna",

    "programming_language":
        "Bahasa pemrograman",

    "project":
        "Project",

    "current_task":
        "Sedang mengerjakan",

    "current_learning":
        "Sedang belajar",

    "project_goal":
        "Tujuan project",

    "task_goal":
        "Tujuan tugas",

    "preference":
        "Preferensi",

    "occupation":
        "Pekerjaan",

    "education":
        "Pendidikan",

    "hobby":
        "Hobi",

    "technology":
        "Teknologi",

    "goal":
        "Tujuan"
}


# =========================================
# SELECTED MEMORY TRACKING
# =========================================
#
# Dulu ini list global biasa (dibagi semua thread/user).
# Sekarang disimpan per-thread lewat src/user_context.py
# yang sama dipakai memory.py/profile_memory.py/
# memory_metadata.py, supaya tracking memory "yang baru
# saja dipakai untuk menjawab" milik satu user tidak
# bocor terbaca/ketimpa oleh user lain yang kebetulan
# request-nya diproses hampir bersamaan.
#

_selected_memory_state = threading.local()


def _get_selected_memories_list():
    return getattr(
        _selected_memory_state,
        "items",
        []
    )


def _set_selected_memories_list(items):
    _selected_memory_state.items = items


def get_last_selected_memories():
    """
    Mengambil memory yang benar-benar
    digunakan sebagai context.
    """

    return list(
        _get_selected_memories_list()
    )


def get_last_selected_memory():
    """
    Mengambil memory utama yang dipilih.
    """

    items = _get_selected_memories_list()

    if not items:
        return None

    return items[0]


def clear_selected_memory_tracking():
    """
    Membersihkan tracking memory.
    """

    _set_selected_memories_list([])


# =========================================
# SAFE FLOAT
# =========================================

def safe_float(
    value,
    default=0.0
):
    """
    Konversi aman ke float.
    """

    try:

        return float(
            value
        )

    except (
        TypeError,
        ValueError
    ):

        return default


# =========================================
# MEMORY LABEL
# =========================================

def format_memory(
    key,
    value
):
    """
    Mengubah memory menjadi format
    yang mudah dibaca AI.
    """

    if not key:
        return ""

    label = MEMORY_LABELS.get(
        key,
        str(key).replace(
            "_",
            " "
        ).title()
    )

    return f"- {label}: {value}"


# =========================================
# FORMAT INTELLIGENT MEMORY
# =========================================

def format_intelligent_memory(
    memory
):
    """
    Mengubah memory hasil intelligent
    retrieval menjadi context.
    """

    if not isinstance(
        memory,
        dict
    ):
        return ""

    key = memory.get(
        "key"
    )

    value = memory.get(
        "value"
    )

    if not key:
        return ""

    if value is None:
        return ""

    return format_memory(
        key,
        value
    )


# =========================================
# VALIDATE MEMORY CANDIDATE
# =========================================

def is_valid_memory_candidate(
    candidate
):
    """
    Memastikan candidate memory valid.
    """

    if not isinstance(
        candidate,
        dict
    ):
        return False

    key = candidate.get(
        "key"
    )

    if not key:
        return False

    status = candidate.get(
        "status",
        "unknown"
    )

    if status == "expired":
        return False

    semantic_score = safe_float(
        candidate.get(
            "semantic_score",
            0
        )
    )

    if semantic_score <= 0:
        return False

    return True


# =========================================
# BUILD MEMORY ITEM
# =========================================

def build_memory_item(
    candidate,
    profile
):
    """
    Mengubah candidate menjadi memory item
    lengkap dengan metadata dan decision.
    """

    if not is_valid_memory_candidate(
        candidate
    ):
        return None

    key = candidate.get(
        "key"
    )

    # =====================================
    # VALUE TERBARU
    # =====================================

    if key in profile:

        value = profile[key]

    else:

        value = candidate.get(
            "value"
        )

    if value is None:
        return None

    # =====================================
    # MEMORY TYPE
    # =====================================

    try:

        memory_type = classify_memory_type(
            key
        )

    except Exception:

        memory_type = SHORT_TERM

    # =====================================
    # METADATA MEMORY TYPE
    # =====================================

    try:

        metadata_memory_type = (
            get_memory_type(
                key
            )
        )

    except Exception:

        metadata_memory_type = memory_type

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

        consolidation_data = None

    consolidation = "unknown"
    consolidation_score = 0.0

    if isinstance(
        consolidation_data,
        dict
    ):

        consolidation = (
            consolidation_data.get(
                "consolidation",
                "unknown"
            )
        )

        consolidation_score = safe_float(
            consolidation_data.get(
                "consolidation_score",
                0
            )
        )

    # =====================================
    # ADAPTIVE CONFIDENCE
    # =====================================

    try:

        adaptive_confidence = safe_float(
            calculate_adaptive_confidence(
                key
            )
        )

    except Exception:

        adaptive_confidence = 0.0

    # =====================================
    # STATUS
    # =====================================

    try:

        status = get_memory_status(
            key
        )

    except Exception:

        status = "unknown"

    if status == "expired":
        return None

    # =====================================
    # PRIORITY
    # =====================================

    try:

        priority = safe_float(
            get_memory_priority(
                key
            )
        )

    except Exception:

        priority = 0.0

    # =====================================
    # BUILD RANKING
    # =====================================

    item = {

        "key":
            key,

        "value":
            value,

        "priority":
            priority,

        "semantic_score":
            safe_float(
                candidate.get(
                    "semantic_score",
                    0
                )
            ),

        "contextual_score":
            safe_float(
                candidate.get(
                    "contextual_score",
                    0
                )
            ),

        "final_score":
            safe_float(
                candidate.get(
                    "final_score",
                    0
                )
            ),

        "reinforcement_score":
            safe_float(
                candidate.get(
                    "reinforcement_score",
                    0
                )
            ),

        "behavior_score":
            safe_float(
                candidate.get(
                    "behavior_score",
                    0
                )
            ),

        "behavior_adaptive_bonus":
            safe_float(
                candidate.get(
                    "behavior_adaptive_bonus",
                    0
                )
            ),

        "behavior_relevance_rate":
            safe_float(
                candidate.get(
                    "behavior_relevance_rate",
                    0
                )
            ),

        "learned_importance":
            safe_float(
                candidate.get(
                    "learned_importance",
                    0
                )
            ),

        "learned_importance_bonus":
            safe_float(
                candidate.get(
                    "learned_importance_bonus",
                    0
                )
            ),

        "confidence_bonus":
            safe_float(
                candidate.get(
                    "confidence_bonus",
                    0
                )
            ),

        "memory_type":
            memory_type,

        "metadata_memory_type":
            metadata_memory_type,

        "consolidation":
            consolidation,

        "consolidation_score":
            consolidation_score,

        "adaptive_confidence":
            adaptive_confidence,

        "status":
            status
    }

    # =====================================
    # MEMORY DECISION
    # =====================================

    try:

        decision = get_best_memory_decision(
            [item]
        )

    except Exception:

        decision = {}

    if isinstance(
        decision,
        dict
    ) and decision:

        item.update({

            "decision":
                decision.get(
                    "decision",
                    "REJECT"
                ),

            "decision_score":
                safe_float(
                    decision.get(
                        "decision_score",
                        0
                    )
                ),

            "final_confidence":
                safe_float(
                    decision.get(
                        "final_confidence",
                        0
                    )
                ),

            "behavior_confidence":
                safe_float(
                    decision.get(
                        "behavior_confidence",
                        0
                    )
                ),

            "relevance_confidence":
                safe_float(
                    decision.get(
                        "relevance_confidence",
                        0
                    )
                ),

            "adaptive_use_threshold":
                safe_float(
                    decision.get(
                        "adaptive_use_threshold",
                        0
                    )
                ),

            "adaptive_maybe_threshold":
                safe_float(
                    decision.get(
                        "adaptive_maybe_threshold",
                        0
                    )
                ),

            "adaptive_trust":
                safe_float(
                    decision.get(
                        "adaptive_trust",
                        0
                    )
                ),

            "experience_factor":
                safe_float(
                    decision.get(
                        "experience_factor",
                        0
                    )
                ),

            "decision_reason":
                decision.get(
                    "reason",
                    ""
                )
        })

    else:

        item.update({

            "decision":
                "REJECT",

            "decision_score":
                0.0,

            "final_confidence":
                0.0,

            "behavior_confidence":
                0.0,

            "relevance_confidence":
                0.0,

            "adaptive_use_threshold":
                0.0,

            "adaptive_maybe_threshold":
                0.0,

            "adaptive_trust":
                0.0,

            "experience_factor":
                0.0,

            "decision_reason":
                "Memory decision gagal dihitung."
        })

    return item


# =========================================
# SHOULD USE MEMORY
# =========================================

def should_use_memory(
    memory
):
    """
    Hanya memory dengan decision USE
    yang boleh masuk context.
    """

    if not isinstance(
        memory,
        dict
    ):
        return False

    if memory.get(
        "status"
    ) == "expired":

        return False

    return (
        memory.get(
            "decision",
            "REJECT"
        ) == "USE"
    )


# =========================================
# BUILD MEMORY CONTEXT
# =========================================

def build_memory_context(
    user_input
):
    """
    Intelligent memory context.

    Pipeline:

    User Input
        ↓
    Intelligent Retrieval
        ↓
    Candidate
        ↓
    Memory Item
        ↓
    Decision Engine
        ↓
    USE / REJECT
        ↓
    Context
    """

    clear_selected_memory_tracking()

    if not user_input:
        return ""

    # =====================================
    # RETRIEVAL
    # =====================================

    try:

        candidates = build_memory_candidates(
            user_input
        )

    except Exception:

        return ""

    if not candidates:
        return ""

    # =====================================
    # PROFILE
    # =====================================

    try:

        profile = get_profile_memory()

    except Exception:

        profile = {}

    if not isinstance(
        profile,
        dict
    ):
        profile = {}

    # =====================================
    # BUILD MEMORY ITEMS
    # =====================================

    memory_items = []

    for candidate in candidates:

        item = build_memory_item(
            candidate,
            profile
        )

        if item is None:
            continue

        memory_items.append(
            item
        )

    if not memory_items:
        return ""

    # =====================================
    # ONLY USE
    # =====================================

    usable_memories = [

        memory

        for memory in memory_items

        if should_use_memory(
            memory
        )
    ]

    if not usable_memories:

        return ""

    # =====================================
    # SORT
    # =====================================

    usable_memories.sort(

        key=lambda item: (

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
            ),

            item.get(
                "semantic_score",
                0
            ),

            item.get(
                "behavior_score",
                0
            ),

            item.get(
                "adaptive_confidence",
                0
            ),

            item.get(
                "priority",
                0
            )
        ),

        reverse=True
    )

    # =====================================
    # LIMIT
    # =====================================

    usable_memories = (
        usable_memories[:5]
    )

    # =====================================
    # TRACK
    # =====================================

    _set_selected_memories_list(
        list(usable_memories)
    )

    # =====================================
    # BUILD CONTEXT
    # =====================================

    lines = [

        "MEMORY RELEVAN CLAY:",

        "Gunakan memory berikut sebagai "
        "informasi pengguna yang sudah diketahui."
    ]

    for memory in usable_memories:

        formatted = (
            format_intelligent_memory(
                memory
            )
        )

        if formatted:

            lines.append(
                formatted
            )

    if len(lines) <= 2:

        clear_selected_memory_tracking()

        return ""

    return "\n".join(
        lines
    )


# =========================================
# BUILD SHORT-TERM CONTEXT
# =========================================

def build_short_term_context(
    limit=5
):
    """
    Mengambil percakapan terbaru.
    """

    try:

        from src.memory import (
            get_recent_memory
        )

        memories = get_recent_memory(
            limit=limit
        )

    except Exception:

        return ""

    if not memories:
        return ""

    lines = [

        "SHORT-TERM MEMORY:",

        "Percakapan terbaru pengguna:"
    ]

    for memory in memories:

        if not isinstance(
            memory,
            dict
        ):
            continue

        user_message = memory.get(
            "user",
            ""
        )

        clay_response = memory.get(
            "clay",
            ""
        )

        if user_message:

            lines.append(
                f"User: {user_message}"
            )

        if clay_response:

            lines.append(
                f"CLAY: {clay_response}"
            )

    if len(lines) <= 2:
        return ""

    return "\n".join(
        lines
    )


# =========================================
# BUILD LONG-TERM CONTEXT
# =========================================

def build_long_term_context():
    """
    Mengambil profile memory yang
    dikategorikan sebagai Long-Term Memory.
    """

    try:

        profile = get_profile_memory()

    except Exception:

        return ""

    if not isinstance(
        profile,
        dict
    ):
        return ""

    if not profile:
        return ""

    memory_items = []

    for key, value in profile.items():

        # =================================
        # MEMORY TYPE
        # =================================

        try:

            memory_type = classify_memory_type(
                key
            )

        except Exception:

            memory_type = SHORT_TERM

        if memory_type != LONG_TERM:
            continue

        # =================================
        # STATUS
        # =================================

        try:

            status = get_memory_status(
                key
            )

        except Exception:

            status = "unknown"

        if status == "expired":
            continue

        # =================================
        # PRIORITY
        # =================================

        try:

            priority = safe_float(
                get_memory_priority(
                    key
                )
            )

        except Exception:

            priority = 0.0

        # =================================
        # CONFIDENCE
        # =================================

        try:

            adaptive_confidence = safe_float(
                calculate_adaptive_confidence(
                    key
                )
            )

        except Exception:

            adaptive_confidence = 0.0

        memory_items.append({

            "key":
                key,

            "value":
                value,

            "priority":
                priority,

            "adaptive_confidence":
                adaptive_confidence
        })

    if not memory_items:
        return ""

    # =====================================
    # SORT
    # =====================================

    memory_items.sort(

        key=lambda item: (

            item.get(
                "priority",
                0
            ),

            item.get(
                "adaptive_confidence",
                0
            )
        ),

        reverse=True
    )

    # =====================================
    # BUILD
    # =====================================

    lines = [

        "LONG-TERM MEMORY:",

        "Informasi pengguna yang disimpan "
        "untuk digunakan kembali:"
    ]

    for memory in memory_items:

        formatted = format_memory(
            memory["key"],
            memory["value"]
        )

        if formatted:

            lines.append(
                formatted
            )

    return "\n".join(
        lines
    )


# =========================================
# BUILD FULL MEMORY CONTEXT
# =========================================

def build_full_memory_context():
    """
    Menggabungkan Long-Term Memory
    dan Short-Term Memory.
    """

    long_term = (
        build_long_term_context()
    )

    short_term = (
        build_short_term_context(
            limit=5
        )
    )

    sections = []

    if long_term:

        sections.append(
            long_term
        )

    if short_term:

        sections.append(
            short_term
        )

    if not sections:
        return ""

    return "\n\n".join(
        sections
    )