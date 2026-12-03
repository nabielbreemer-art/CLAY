from src.profile_memory import (
    get_profile,
    set_profile
)

from src.memory_metadata import (
    get_memory_confidence,
    reinforce_memory,
    load_metadata,
    save_metadata,
    get_timestamp,
    get_metadata
)


# =========================================
# MEMORY UPDATE RULES
# =========================================

MEMORY_RULES = {

    "name": {
        "minimum_confidence": 0.95
    },

    "project": {
        "minimum_confidence": 0.85
    },

    "current_task": {
        "minimum_confidence": 0.80
    },

    "current_learning": {
        "minimum_confidence": 0.80
    },

    "test_learning": {
        "minimum_confidence": 0.80
    },

    "programming_language": {
        "minimum_confidence": 0.90
    },

    "preference": {
        "minimum_confidence": 0.85
    },

    "project_goal": {
        "minimum_confidence": 0.80
    },

    "task_goal": {
        "minimum_confidence": 0.80
    },

    "occupation": {
        "minimum_confidence": 0.80
    },

    "education": {
        "minimum_confidence": 0.80
    },

    "hobby": {
        "minimum_confidence": 0.80
    },

    "technology": {
        "minimum_confidence": 0.80
    },

    "goal": {
        "minimum_confidence": 0.80
    }
}


# =========================================
# MEMORY LIFECYCLE
# =========================================

NEW_MEMORY = "NEW"
UPDATE_MEMORY = "UPDATE"
SAME_MEMORY = "SAME"
REJECT_MEMORY = "REJECT"


# =========================================
# SAFE CONFIDENCE
# =========================================

def normalize_confidence(
    confidence
):
    """
    Memastikan confidence berada
    pada rentang 0.0 - 1.0.
    """

    try:

        confidence = float(
            confidence
        )

    except (
        TypeError,
        ValueError
    ):

        confidence = 0.0

    return max(
        0.0,
        min(
            confidence,
            1.0
        )
    )


# =========================================
# MEMORY RULE
# =========================================

def get_memory_rule(
    key
):
    """
    Mengambil rule memory berdasarkan key.
    """

    return MEMORY_RULES.get(
        key,
        {
            "minimum_confidence": 1.0
        }
    )


# =========================================
# MEMORY MINIMUM CONFIDENCE
# =========================================

def get_minimum_confidence(
    key
):
    """
    Mengambil minimum confidence
    untuk memory tertentu.
    """

    rule = get_memory_rule(
        key
    )

    return normalize_confidence(
        rule.get(
            "minimum_confidence",
            1.0
        )
    )


# =========================================
# RESOLVE MEMORY CONFLICT
# =========================================

def resolve_memory_conflict(
    key,
    old_value,
    new_value,
    new_confidence=0.0,
    apply_update=True
):
    """
    Menentukan lifecycle memory:

        NEW
        UPDATE
        SAME
        REJECT

    Fungsi ini tetap mempertahankan
    struktur hasil lama agar modul lain
    tetap kompatibel.
    """

    # =====================================
    # VALIDASI KEY
    # =====================================

    if not key:

        return {
            "updated": False,
            "status": REJECT_MEMORY,
            "reason": "invalid_key"
        }


    # =====================================
    # VALIDASI VALUE
    # =====================================

    if new_value is None:

        return {
            "updated": False,
            "status": REJECT_MEMORY,
            "reason": "invalid_value"
        }


    new_value = str(
        new_value
    ).strip()


    if not new_value:

        return {
            "updated": False,
            "status": REJECT_MEMORY,
            "reason": "empty_value"
        }


    # =====================================
    # NORMALISASI CONFIDENCE
    # =====================================

    new_confidence = normalize_confidence(
        new_confidence
    )


    # =====================================
    # MEMORY BARU
    # =====================================

    if old_value is None:

        minimum_confidence = (
            get_minimum_confidence(
                key
            )
        )


        if new_confidence < minimum_confidence:

            return {
                "updated": False,
                "status": REJECT_MEMORY,
                "reason": "low_confidence",
                "old_value": None,
                "new_value": new_value,
                "confidence": new_confidence,
                "minimum_confidence":
                    minimum_confidence
            }


        if apply_update:

            set_profile(
                key,
                new_value,
                confidence=new_confidence
            )


        return {
            "updated": True,
            "status": NEW_MEMORY,
            "reason": "new_memory",
            "old_value": None,
            "new_value": new_value,
            "confidence": new_confidence,
            "minimum_confidence":
                minimum_confidence
        }


    # =====================================
    # NORMALISASI OLD VALUE
    # =====================================

    old_value = str(
        old_value
    ).strip()


    # =====================================
    # NILAI SAMA
    # =====================================

    if old_value.lower() == new_value.lower():

        old_confidence = normalize_confidence(
            get_memory_confidence(
                key
            )
        )


        # =================================
        # CONFIDENCE MENINGKAT
        # =================================

        if new_confidence > old_confidence:

            if apply_update:

                set_profile(
                    key,
                    new_value,
                    confidence=new_confidence
                )

                try:

                    reinforce_memory(
                        key
                    )

                except Exception:

                    pass


            return {
                "updated": True,
                "status": SAME_MEMORY,
                "reason":
                    "confidence_increased",
                "old_value":
                    old_value,
                "new_value":
                    new_value,
                "old_confidence":
                    old_confidence,
                "new_confidence":
                    new_confidence
            }


        # =================================
        # MEMORY BENAR-BENAR SAMA
        # =================================

        return {
            "updated": False,
            "status": SAME_MEMORY,
            "reason": "same_value",
            "old_value":
                old_value,
            "new_value":
                new_value,
            "old_confidence":
                old_confidence,
            "new_confidence":
                new_confidence
        }


    # =====================================
    # MEMORY BERBEDA
    # =====================================

    minimum_confidence = (
        get_minimum_confidence(
            key
        )
    )


    # =====================================
    # CONFIDENCE TERLALU RENDAH
    # =====================================

    if new_confidence < minimum_confidence:

        record_conflict(
            key,
            REJECT_MEMORY,
            "low_confidence"
        )

        return {
            "updated": False,
            "status": REJECT_MEMORY,
            "reason":
                "low_confidence",
            "old_value":
                old_value,
            "new_value":
                new_value,
            "confidence":
                new_confidence,
            "minimum_confidence":
                minimum_confidence
        }


    # =====================================
    # CONFIDENCE MEMORY LAMA
    # =====================================

    old_confidence = normalize_confidence(
        get_memory_confidence(
            key
        )
    )


    # =====================================
    # MEMORY BARU LEBIH LEMAH
    # =====================================

    if new_confidence < old_confidence:

        record_conflict(
            key,
            REJECT_MEMORY,
            "lower_confidence"
        )

        return {
            "updated": False,
            "status": REJECT_MEMORY,
            "reason":
                "lower_confidence",
            "old_value":
                old_value,
            "new_value":
                new_value,
            "old_confidence":
                old_confidence,
            "new_confidence":
                new_confidence
        }


    # =====================================
    # UPDATE MEMORY
    # =====================================

    if apply_update:

        set_profile(
            key,
            new_value,
            confidence=new_confidence
        )

        try:

            reinforce_memory(
                key
            )

        except Exception:

            pass

        record_conflict(
            key,
            UPDATE_MEMORY,
            "conflict_resolved"
        )


    return {
        "updated": True,
        "status": UPDATE_MEMORY,
        "reason":
            "conflict_resolved",
        "old_value":
            old_value,
        "new_value":
            new_value,
        "old_confidence":
            old_confidence,
        "new_confidence":
            new_confidence,
        "minimum_confidence":
            minimum_confidence
    }


# =========================================
# INTELLIGENT CONFLICT LEARNING (PHASE 6.5)
# =========================================
#
# Melacak seberapa sering sebuah key
# mengalami konflik nilai, dan pola mana
# (memory lama vs memory baru) yang lebih
# sering "menang" -- untuk dipakai sebagai
# sinyal seberapa stabil sebuah memory.
#

def record_conflict(key, resolution_status, reason):
    """
    Mencatat satu kejadian konflik memory
    beserta hasil resolusinya.
    """

    if not key:
        return

    metadata = load_metadata()

    if key not in metadata:
        return

    conflict_history = metadata[key].get(
        "conflict_history"
    )

    if not isinstance(conflict_history, list):
        conflict_history = []

    conflict_history.append(
        {
            "status": resolution_status,
            "reason": reason,
            "timestamp": get_timestamp()
        }
    )

    metadata[key]["conflict_history"] = (
        conflict_history[-50:]
    )

    metadata[key]["conflict_count"] = (
        metadata[key].get("conflict_count", 0) + 1
    )

    save_metadata(metadata)


def get_conflict_frequency(key):
    """
    Jumlah total konflik yang pernah
    terjadi pada sebuah memory.
    """

    metadata = get_metadata(key)

    if not metadata:
        return 0

    return metadata.get("conflict_count", 0)


def learn_conflict_pattern(key):
    """
    Mempelajari pola resolusi konflik
    sebuah memory: apakah memory ini
    cenderung stabil (jarang berubah)
    atau volatile (sering di-update/reject).

    Return salah satu:
        "stable"    -> jarang konflik
        "volatile"  -> sering update
        "contested" -> sering reject
        "unknown"   -> belum ada data
    """

    metadata = get_metadata(key)

    if not metadata:
        return "unknown"

    conflict_history = metadata.get(
        "conflict_history"
    )

    if not isinstance(conflict_history, list) or not conflict_history:
        return "unknown"

    update_count = sum(
        1 for item in conflict_history
        if item.get("status") == UPDATE_MEMORY
    )

    reject_count = sum(
        1 for item in conflict_history
        if item.get("status") == REJECT_MEMORY
    )

    total = len(conflict_history)

    if total < 3:
        return "unknown"

    if reject_count / total >= 0.6:
        return "contested"

    if update_count / total >= 0.5:
        return "volatile"

    return "stable"


# =========================================
# UPDATE MEMORY IF ALLOWED
# =========================================

def update_memory_if_allowed(
    key,
    new_value,
    new_confidence=0.0
):
    """
    Memperbarui memory jika memenuhi
    aturan confidence dan lifecycle.
    """

    old_value = get_profile(
        key
    )

    return resolve_memory_conflict(
        key,
        old_value,
        new_value,
        new_confidence,
        apply_update=True
    )


# =========================================
# CHECK MEMORY STATUS
# =========================================

def check_memory_lifecycle(
    key,
    new_value,
    new_confidence=0.0
):
    """
    Mengevaluasi memory tanpa menyimpan
    perubahan.

    Berguna untuk testing dan decision layer.
    """

    old_value = get_profile(
        key
    )

    return resolve_memory_conflict(
        key,
        old_value,
        new_value,
        new_confidence,
        apply_update=False
    )