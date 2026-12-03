"""
MEMORY LIFECYCLE (PHASE 7)
==========================

Modul ini TIDAK menggantikan modul-modul memory
yang sudah ada (memory_metadata, memory_conflict,
intelligent_retrieval, dst). Modul ini hanya
menyatukan mereka menjadi satu alur lifecycle yang
jelas, sesuai 10 sub-bagian di roadmap:

    7.1  Memory Creation
    7.2  Memory Validation
    7.3  Memory Update
    7.4  Memory Reinforcement
    7.5  Memory Consolidation
    7.6  Memory Retrieval
    7.7  Memory Decay
    7.8  Memory Expiry
    7.9  Memory Recovery      <- sebelumnya belum ada sama sekali
    7.10 Memory Deletion

Modul ini juga menjadi tempat resmi untuk
"post-response learning cycle": proses yang
menyatukan Phase 5.6 (Importance Learning) dan
Phase 6.2/6.4 (Relevance Feedback & Relationship
Intelligence) setelah CLAY selesai menjawab.

Sebelumnya, proses ini terputus / tidak pernah
dipanggil oleh pipeline aktif.
"""

from src.profile_memory import (
    get_profile,
    set_profile,
    delete_profile
)

from src.memory_metadata import (
    set_metadata,
    delete_metadata,
    get_metadata,
    get_memory_status,
    is_memory_expired,
    get_memory_decay,
    consolidate_memory,
    reinforce_memory,
    record_memory_usage,
    recover_memory,
    record_memory_relationship
)

from src.memory_conflict import (
    resolve_memory_conflict,
    check_memory_lifecycle,
    record_conflict,
    UPDATE_MEMORY,
    REJECT_MEMORY
)

from src.memory_context import (
    build_memory_context,
    get_last_selected_memories
)

from src.memory_feedback import (
    apply_memory_feedback
)

from src.importance_learning import (
    learn_importance_with_classification
)


# =========================================
# 7.2 MEMORY VALIDATION
# =========================================

VALID_CATEGORIES = {
    "identity", "project", "task", "learning",
    "technology", "preference", "goal",
    "personal", "general"
}


def validate_memory_input(key, value, confidence=0.0):
    """
    Validasi dasar sebelum sebuah memory
    dibuat/diperbarui.

    Return (is_valid: bool, reason: str)
    """

    if not key or not isinstance(key, str):
        return False, "invalid_key"

    if value is None or str(value).strip() == "":
        return False, "empty_value"

    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        return False, "invalid_confidence"

    if not (0.0 <= confidence <= 1.0):
        return False, "confidence_out_of_range"

    return True, "valid"


# =========================================
# 7.1 MEMORY CREATION
# =========================================

def create_memory(key, value, category="general", confidence=0.0):
    """
    Membuat memory baru (melewati validasi
    dan lifecycle rules di memory_conflict).
    """

    is_valid, reason = validate_memory_input(
        key, value, confidence
    )

    if not is_valid:
        return {"created": False, "reason": reason}

    result = resolve_memory_conflict(
        key,
        old_value=get_profile(key),
        new_value=value,
        new_confidence=confidence,
        apply_update=True
    )

    if result.get("updated"):
        set_metadata(key, category=category, confidence=confidence)

    return result


# =========================================
# 7.3 MEMORY UPDATE
# =========================================

def update_memory(key, value, confidence=0.0):
    """
    Memperbarui memory yang sudah ada,
    melalui conflict resolution rules.
    """

    is_valid, reason = validate_memory_input(
        key, value, confidence
    )

    if not is_valid:
        return {"updated": False, "reason": reason}

    return resolve_memory_conflict(
        key,
        old_value=get_profile(key),
        new_value=value,
        new_confidence=confidence,
        apply_update=True
    )


# =========================================
# 7.4 MEMORY REINFORCEMENT
# =========================================

def reinforce(key, relevance=1.0):
    """
    Memperkuat memory sekaligus menjalankan
    importance learning (Phase 5.6) atas
    memory tersebut.
    """

    if not key:
        return None

    reinforcement_result = reinforce_memory(key, relevance)

    importance_result = learn_importance_with_classification(
        key, relevance
    )

    return {
        "reinforcement": reinforcement_result,
        "importance": importance_result
    }


# =========================================
# 7.5 MEMORY CONSOLIDATION
# =========================================

def consolidate(key):
    """
    Menentukan tingkat konsolidasi memory.
    """

    if not key:
        return None

    return consolidate_memory(key)


# =========================================
# 7.6 MEMORY RETRIEVAL
# =========================================

def retrieve(user_input):
    """
    Mengambil memory context yang relevan
    dengan input pengguna (Phase 3-5 pipeline).
    """

    context = build_memory_context(user_input)

    return {
        "context": context,
        "selected_memories": get_last_selected_memories()
    }


# =========================================
# 7.7 MEMORY DECAY
# =========================================

def decay(key):
    """
    Mengambil faktor decay sebuah memory
    (1.0 = baru dipakai, 0.5 = sudah lama
    tidak dipakai).
    """

    if not key:
        return 1.0

    return get_memory_decay(key)


# =========================================
# 7.8 MEMORY EXPIRY
# =========================================

def check_expiry(key):
    """
    Mengecek status expiry sebuah memory.
    """

    if not key:
        return {"status": "unknown", "expired": False}

    return {
        "status": get_memory_status(key),
        "expired": is_memory_expired(key)
    }


# =========================================
# 7.9 MEMORY RECOVERY
# =========================================

def recover(key):
    """
    Memulihkan memory stale/expired.

    Hanya dijalankan jika memory memang
    sedang stale/expired -- mencegah
    recovery dipakai sembarangan untuk
    "membekukan" umur memory secara paksa.
    """

    if not key:
        return None

    status = get_memory_status(key)

    if status not in ("stale", "expired"):
        return {
            "recovered": False,
            "reason": f"memory_is_{status}"
        }

    result = recover_memory(key)

    if result is None:
        return {"recovered": False, "reason": "not_found"}

    result["recovered"] = True

    return result


# =========================================
# 7.10 MEMORY DELETION
# =========================================

def delete_memory(key):
    """
    Menghapus memory secara permanen
    (profile value + metadata-nya).
    """

    if not key:
        return False

    profile_deleted = delete_profile(key)
    metadata_deleted = delete_metadata(key)

    return bool(profile_deleted or metadata_deleted)


# =========================================
# POST-RESPONSE LEARNING CYCLE
# =========================================
#
# Dipanggil satu kali oleh brain.py setelah
# CLAY selesai menjawab. Ini adalah bagian
# yang MENYATUKAN Phase 5.6, 6.2, dan 6.4
# yang sebelumnya berjalan sendiri-sendiri
# (atau bahkan tidak berjalan sama sekali).
#

def run_post_response_learning(user_input, response, selected_memories):
    """
    selected_memories: list item hasil
    memory_context.get_last_selected_memories(),
    masing-masing dict berisi minimal
    "key", "value", "decision".

    Untuk tiap memory yang benar-benar
    dipakai (decision == USE):

        1. record usage
        2. hitung relevance feedback (6.2)
        3. reinforce + importance learning (5.1/5.6)
        4. catat hubungan antar-memory yang
           dipakai bersamaan (6.4)
    """

    if not selected_memories:
        return []

    used_keys = []
    results = []

    for memory in selected_memories:

        if not isinstance(memory, dict):
            continue

        if memory.get("decision") != "USE":
            continue

        key = memory.get("key")

        if not key:
            continue

        used_keys.append(key)

        try:
            record_memory_usage(key)
        except Exception:
            pass

        feedback = None

        try:
            feedback = apply_memory_feedback(
                user_input=user_input,
                memory_key=key,
                memory_value=memory.get("value"),
                response=response,
                ranking=memory
            )
        except Exception:
            feedback = None

        relevance = 1.0

        if isinstance(feedback, dict):
            relevance = feedback.get("relevance", 1.0)

        reinforcement_result = None

        try:
            reinforcement_result = reinforce(key, relevance)
        except Exception:
            reinforcement_result = None

        results.append({
            "key": key,
            "feedback": feedback,
            "reinforcement": reinforcement_result
        })

    # =====================================
    # RELATIONSHIP INTELLIGENCE (6.4)
    # =====================================

    for i in range(len(used_keys)):
        for j in range(i + 1, len(used_keys)):

            try:
                record_memory_relationship(
                    used_keys[i], used_keys[j]
                )
            except Exception:
                pass

    return results
