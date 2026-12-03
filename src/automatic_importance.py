from src.relevance_evaluator import (
    evaluate_memory_relevance,
    classify_relevance
)

from src.importance_learning import (
    learn_importance
)

from src.memory_metadata import (
    get_metadata,
    get_learned_memory_importance
)


# =========================================
# CONFIGURATION
# =========================================

MIN_LEARNING_RELEVANCE = 0.20


# =========================================
# LEARN SINGLE MEMORY
# =========================================

def learn_memory_from_input(
    user_input,
    key
):
    """
    Mengevaluasi relevansi memory terhadap
    input pengguna kemudian melakukan
    importance learning secara otomatis.
    """

    if not user_input:
        return None

    if not key:
        return None

    metadata = get_metadata(
        key
    )

    if not metadata:
        return None

    # =====================================
    # EVALUATE RELEVANCE
    # =====================================

    relevance = evaluate_memory_relevance(
        user_input,
        key
    )

    classification = classify_relevance(
        relevance
    )

    # =====================================
    # ABAIKAN MEMORY YANG TIDAK RELEVAN
    # =====================================

    if relevance < MIN_LEARNING_RELEVANCE:

        return {
            "key":
                key,

            "relevance":
                relevance,

            "classification":
                classification,

            "learned":
                False,

            "importance":
                get_learned_memory_importance(
                    key
                )
        }

    # =====================================
    # APPLY IMPORTANCE LEARNING
    # =====================================

    learned_importance = learn_importance(
        key,
        relevance
    )

    return {

        "key":
            key,

        "relevance":
            relevance,

        "classification":
            classification,

        "learned":
            True,

        "importance":
            learned_importance
    }


# =========================================
# LEARN ALL MEMORY
# =========================================

def learn_all_memory_from_input(
    user_input
):
    """
    Mengevaluasi dan mempelajari importance
    seluruh memory pengguna.
    """

    from src.memory_manager import (
        get_profile_memory
    )

    profile = get_profile_memory()

    if not profile:
        return []

    results = []

    for key in profile:

        result = learn_memory_from_input(
            user_input,
            key
        )

        if result:

            results.append(
                result
            )

    # =====================================
    # SORT BERDASARKAN RELEVANCE
    # =====================================

    results.sort(
        key=lambda item: (
            item["relevance"],
            item["importance"]
            if item["importance"] is not None
            else 0
        ),
        reverse=True
    )

    return results


# =========================================
# LEARN RELEVANT MEMORY ONLY
# =========================================

def learn_relevant_memory(
    user_input,
    minimum_relevance=0.20
):
    """
    Hanya melakukan learning terhadap memory
    yang relevan dengan input pengguna.
    """

    from src.memory_manager import (
        get_profile_memory
    )

    profile = get_profile_memory()

    if not profile:
        return []

    results = []

    for key in profile:

        relevance = evaluate_memory_relevance(
            user_input,
            key
        )

        if relevance < minimum_relevance:
            continue

        result = learn_memory_from_input(
            user_input,
            key
        )

        if result:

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


# =========================================
# GET AUTOMATIC LEARNING SUMMARY
# =========================================

def get_learning_summary(
    user_input
):
    """
    Menghasilkan ringkasan proses automatic
    importance learning.
    """

    results = learn_relevant_memory(
        user_input
    )

    if not results:

        return {
            "input":
                user_input,

            "learned_count":
                0,

            "results":
                []
        }

    return {

        "input":
            user_input,

        "learned_count":
            len(results),

        "results":
            results
    }