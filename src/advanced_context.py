from src.intelligent_retrieval import (
    find_intelligent_memory
)

from src.memory_metadata import (
    get_memory_score_with_decay,
    get_memory_status
)


# =========================================
# MEMORY LABEL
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

    "goal":
        "Tujuan",

    "technology":
        "Teknologi"
}


# =========================================
# SAFE FLOAT
# =========================================

def safe_float(
    value
):
    """
    Konversi nilai menjadi float
    secara aman.
    """

    try:

        return float(
            value
        )

    except (
        TypeError,
        ValueError
    ):

        return 0.0


# =========================================
# FORMAT MEMORY
# =========================================

def format_memory(
    key,
    value,
    score
):
    """
    Mengubah memory menjadi context
    internal untuk AI.
    """

    label = MEMORY_LABELS.get(
        key,
        key.replace(
            "_",
            " "
        ).title()
    )

    return (
        f"- {label}: {value} "
        f"(score: {score:.2f})"
    )


# =========================================
# BUILD ADVANCED CONTEXT
# =========================================

def build_advanced_context(
    user_input,
    max_memories=5
):
    """
    Membangun advanced context berdasarkan:

    1. Intelligent retrieval
    2. Memory score
    3. Memory decay
    4. Memory expiry

    Modul ini hanya menyediakan context tambahan.
    Keputusan utama penggunaan memory tetap
    berada pada memory_decision.py.
    """

    if not user_input:

        return ""


    # =====================================
    # INTELLIGENT RETRIEVAL
    # =====================================

    try:

        relevant_memory = (
            find_intelligent_memory(
                user_input
            )
        )

    except Exception:

        return ""


    if not relevant_memory:

        return ""


    if not isinstance(
        relevant_memory,
        dict
    ):

        return ""


    # =====================================
    # SCORING
    # =====================================

    scored_memories = []


    for key, value in (
        relevant_memory.items()
    ):

        if not key:

            continue


        if value is None:

            continue


        # =================================
        # MEMORY STATUS
        # =================================

        try:

            status = (
                get_memory_status(
                    key
                )
            )

        except Exception:

            status = "unknown"


        # =================================
        # EXPIRED MEMORY
        # =================================

        if status == "expired":

            continue


        # =================================
        # MEMORY DECAY SCORE
        # =================================

        try:

            score = (
                get_memory_score_with_decay(
                    key
                )
            )

        except Exception:

            score = 0.0


        score = safe_float(
            score
        )


        # =================================
        # VALIDATE SCORE
        # =================================

        if score <= 0:

            continue


        # =================================
        # STORE
        # =================================

        scored_memories.append({

            "key":
                key,

            "value":
                value,

            "score":
                score,

            "status":
                status
        })


    # =====================================
    # NO VALID MEMORY
    # =====================================

    if not scored_memories:

        return ""


    # =====================================
    # SORT
    # =====================================

    scored_memories.sort(

        key=lambda item:
            item.get(
                "score",
                0.0
            ),

        reverse=True
    )


    # =====================================
    # LIMIT
    # =====================================

    try:

        max_memories = int(
            max_memories
        )

    except (
        TypeError,
        ValueError
    ):

        max_memories = 5


    max_memories = max(
        1,
        min(
            max_memories,
            20
        )
    )


    scored_memories = (
        scored_memories[
            :max_memories
        ]
    )


    # =====================================
    # BUILD CONTEXT
    # =====================================

    lines = [

        "ADVANCED MEMORY CONTEXT:",

        "Memory tambahan berdasarkan "
        "retrieval dan memory decay:"
    ]


    for memory in scored_memories:

        formatted = format_memory(

            memory[
                "key"
            ],

            memory[
                "value"
            ],

            memory[
                "score"
            ]
        )


        if formatted:

            lines.append(
                formatted
            )


    # =====================================
    # VALIDATE
    # =====================================

    if len(lines) <= 2:

        return ""


    return "\n".join(
        lines
    )