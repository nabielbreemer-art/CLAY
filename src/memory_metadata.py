import json
import os
import shutil
from datetime import datetime

from src import user_context


def _metadata_file():
    """
    Path file metadata memory milik user yang sedang
    aktif (lihat src/user_context.py). Dulu konstanta
    global ("data/memory_metadata.json") -- sekarang per
    user di data/users/<user_id>/memory_metadata.json.
    """

    return user_context.get_user_data_path("memory_metadata.json")


# =========================================
# BACKUP CORRUPTED FILE (PHASE 9.10)
# =========================================

def _backup_corrupted_metadata():
    """
    Menyimpan salinan file metadata yang
    rusak sebelum sistem "menyerah" dan
    mulai dari dict kosong, supaya data
    lama tidak hilang begitu saja dan bisa
    diperiksa/dipulihkan manual.
    """

    try:

        if not os.path.exists(_metadata_file()):
            return

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        backup_path = (
            f"{_metadata_file()}.corrupted."
            f"{timestamp}.bak"
        )

        shutil.copy2(_metadata_file(), backup_path)

    except OSError:

        pass


# =========================================
# LOAD METADATA (PHASE 9.4: CORRUPTED JSON)
# =========================================

def load_metadata():
    """
    Membaca metadata memory.

    Jika file rusak, file lama di-backup
    dulu sebelum sistem melanjutkan dengan
    dict kosong (graceful degradation,
    bukan crash).
    """

    if not os.path.exists(_metadata_file()):
        return {}

    try:

        with open(
            _metadata_file(),
            "r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

        if not isinstance(data, dict):

            _backup_corrupted_metadata()

            return {}

        return data

    except (
        json.JSONDecodeError,
        OSError,
        UnicodeDecodeError
    ):

        _backup_corrupted_metadata()

        return {}


# =========================================
# SAVE METADATA (ATOMIC WRITE)
# =========================================

def save_metadata(metadata):
    """
    Menyimpan metadata memory dengan atomic
    write (tulis ke file sementara lalu
    rename), supaya proses yang terhenti di
    tengah jalan tidak meninggalkan JSON
    setengah-tertulis yang akan menjadi
    "corrupted JSON" pada load berikutnya.
    """

    directory = os.path.dirname(
        _metadata_file()
    )

    if directory:

        os.makedirs(
            directory,
            exist_ok=True
        )

    temp_path = f"{_metadata_file()}.tmp"

    try:

        with open(
            temp_path,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                metadata,
                file,
                indent=4,
                ensure_ascii=False
            )

        os.replace(temp_path, _metadata_file())

    except OSError:

        if os.path.exists(temp_path):

            try:
                os.remove(temp_path)
            except OSError:
                pass

        raise


# =========================================
# TIMESTAMP
# =========================================

def get_timestamp():
    """
    Menghasilkan timestamp saat ini.
    """

    return datetime.now().isoformat(
        timespec="microseconds"
    )


# =========================================
# PRIORITY
# =========================================

def get_priority(category):
    """
    Menentukan priority berdasarkan kategori.
    """

    priority_map = {

        "identity": 100,

        "project": 90,

        "task": 80,

        "learning": 70,

        "technology": 60,

        "preference": 50,

        "goal": 50,

        "personal": 40,

        "general": 10
    }

    return priority_map.get(
        category,
        10
    )


# =========================================
# SET METADATA
# =========================================

def set_metadata(
    key,
    category="general",
    confidence=0.0
):
    """
    Membuat atau memperbarui metadata memory.
    """

    if not key:
        return False

    metadata = load_metadata()

    now = get_timestamp()

    priority = get_priority(
        category
    )

    try:

        confidence = float(
            confidence
        )

    except (
        TypeError,
        ValueError
    ):

        confidence = 0.0

    confidence = max(
        0.0,
        min(
            confidence,
            1.0
        )
    )

    # =====================================
    # NEW MEMORY
    # =====================================

    if key not in metadata:

        metadata[key] = {

            "category":
                category,

            "priority":
                priority,

            "created_at":
                now,

            "updated_at":
                now,

            "use_count":
                0,

            "last_used_at":
                None,

            "confidence":
                confidence,

            "reinforcement_count":
                0,

            "reinforcement_strength":
                0.0,

            "last_reinforced_at":
                None,

            "last_reinforcement_relevance":
                None,

            "reinforcement_history":
                [],

            "history":
                [],

            "importance_history":
                [],

            "learned_importance":
                None,

            "last_importance_learning_at":
                None,

            "behavior_score":
                None,

            "relevance_history":
                []
        }

    # =====================================
    # EXISTING MEMORY
    # =====================================

    else:

        metadata[key][
            "category"
        ] = category

        metadata[key][
            "priority"
        ] = priority

        metadata[key][
            "updated_at"
        ] = now

        defaults = {

            "use_count":
                0,

            "last_used_at":
                None,

            "confidence":
                confidence,

            "reinforcement_count":
                0,

            "reinforcement_strength":
                0.0,

            "last_reinforced_at":
                None,

            "last_reinforcement_relevance":
                None,

            "reinforcement_history":
                [],

            "history":
                [],

            "importance_history":
                [],

            "learned_importance":
                None,

            "last_importance_learning_at":
                None,

            "behavior_score":
                None,

            "relevance_history":
                []
        }

        for field, default_value in defaults.items():

            if field not in metadata[key]:

                metadata[key][field] = (
                    default_value
                )

    save_metadata(
        metadata
    )

    return True


# =========================================
# RECORD MEMORY USAGE
# =========================================

def record_memory_usage(key):
    """
    Mencatat penggunaan memory.
    """

    if not key:
        return False

    metadata = load_metadata()

    if key not in metadata:
        return False

    try:

        current_count = max(
            0,
            int(
                metadata[key].get(
                    "use_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        current_count = 0

    now = get_timestamp()

    metadata[key][
        "use_count"
    ] = current_count + 1

    metadata[key][
        "last_used_at"
    ] = now

    metadata[key][
        "updated_at"
    ] = now

    save_metadata(
        metadata
    )

    return True


# =========================================
# GET METADATA
# =========================================

def get_metadata(key):
    """
    Mengambil metadata berdasarkan key.
    """

    metadata = load_metadata()

    return metadata.get(
        key
    )


# =========================================
# GET ALL METADATA
# =========================================

def get_all_metadata():
    """
    Mengambil seluruh metadata.
    """

    return load_metadata()


# =========================================
# DELETE METADATA
# =========================================

def delete_metadata(key):
    """
    Menghapus metadata sebuah memory.
    """

    metadata = load_metadata()

    if key not in metadata:
        return False

    del metadata[key]

    save_metadata(
        metadata
    )

    return True


# =========================================
# CLEAR METADATA
# =========================================

def clear_metadata():
    """
    Menghapus seluruh metadata.
    """

    save_metadata({})


# =========================================
# RECENT PROFILE MEMORY
# =========================================

def get_recent_profile_memory(limit=5):
    """
    Mengambil memory yang paling baru diperbarui.
    """

    metadata = load_metadata()

    if not metadata:
        return {}

    sorted_metadata = sorted(
        metadata.items(),
        key=lambda item:
            item[1].get(
                "updated_at",
                ""
            ),
        reverse=True
    )

    return dict(
        sorted_metadata[:limit]
    )


# =========================================
# MOST USED MEMORY
# =========================================

def get_most_used_memory(limit=5):
    """
    Mengambil memory yang paling sering digunakan.
    """

    metadata = load_metadata()

    if not metadata:
        return {}

    sorted_metadata = sorted(
        metadata.items(),
        key=lambda item:
            item[1].get(
                "use_count",
                0
            ),
        reverse=True
    )

    return dict(
        sorted_metadata[:limit]
    )


# =========================================
# REINFORCEMENT SCORE
# =========================================

def get_reinforcement_score(key):
    """
    Menghitung reinforcement score adaptif.

    Faktor:

    - reinforcement count
    - reinforcement strength
    - last relevance

    Maksimal score = 50.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    # =====================================
    # COUNT
    # =====================================

    try:

        reinforcement_count = max(
            0,
            int(
                metadata.get(
                    "reinforcement_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        reinforcement_count = 0

    # =====================================
    # STRENGTH
    # =====================================

    try:

        reinforcement_strength = float(
            metadata.get(
                "reinforcement_strength",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        reinforcement_strength = 0.0

    reinforcement_strength = max(
        0.0,
        min(
            reinforcement_strength,
            1.0
        )
    )

    # =====================================
    # LAST RELEVANCE
    # =====================================

    try:

        last_relevance = float(
            metadata.get(
                "last_reinforcement_relevance",
                reinforcement_strength
            )
        )

    except (
        TypeError,
        ValueError
    ):

        last_relevance = reinforcement_strength

    last_relevance = max(
        0.0,
        min(
            last_relevance,
            1.0
        )
    )

    # =====================================
    # COUNT BONUS
    # =====================================

    count_bonus = min(
        reinforcement_count * 1.5,
        15.0
    )

    # =====================================
    # STRENGTH BONUS
    # =====================================

    strength_bonus = (
        reinforcement_strength * 25.0
    )

    # =====================================
    # RELEVANCE BONUS
    # =====================================

    relevance_bonus = (
        last_relevance * 10.0
    )

    # =====================================
    # TOTAL
    # =====================================

    score = (
        count_bonus
        + strength_bonus
        + relevance_bonus
    )

    return round(
        min(
            score,
            50.0
        ),
        2
    )


# =========================================
# MEMORY CONFIDENCE
# =========================================

def get_memory_confidence(key):
    """
    Mengambil confidence dasar.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    try:

        confidence = float(
            metadata.get(
                "confidence",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        return 0.0

    return max(
        0.0,
        min(
            confidence,
            1.0
        )
    )


# =========================================
# SET MEMORY CONFIDENCE
# =========================================

def set_memory_confidence(
    key,
    confidence
):
    """
    Menetapkan confidence memory.
    """

    if not key:
        return False

    metadata = load_metadata()

    if key not in metadata:
        return False

    try:

        confidence = float(
            confidence
        )

    except (
        TypeError,
        ValueError
    ):

        return False

    confidence = max(
        0.0,
        min(
            confidence,
            1.0
        )
    )

    metadata[key][
        "confidence"
    ] = round(
        confidence,
        4
    )

    metadata[key][
        "updated_at"
    ] = get_timestamp()

    save_metadata(
        metadata
    )

    return True


# =========================================
# ADAPTIVE MEMORY CONFIDENCE
# =========================================

def calculate_adaptive_confidence(key):
    """
    Menghitung confidence adaptif berdasarkan:

    - confidence dasar
    - reinforcement
    - penggunaan
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    base_confidence = (
        get_memory_confidence(
            key
        )
    )

    try:

        reinforcement_count = max(
            0,
            int(
                metadata.get(
                    "reinforcement_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        reinforcement_count = 0

    try:

        use_count = max(
            0,
            int(
                metadata.get(
                    "use_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        use_count = 0

    try:

        reinforcement_strength = float(
            metadata.get(
                "reinforcement_strength",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        reinforcement_strength = 0.0

    reinforcement_strength = max(
        0.0,
        min(
            reinforcement_strength,
            1.0
        )
    )

    reinforcement_bonus = min(
        reinforcement_count * 0.005,
        0.05
    )

    strength_bonus = (
        reinforcement_strength * 0.10
    )

    usage_bonus = min(
        use_count * 0.001,
        0.05
    )

    adaptive_confidence = (
        base_confidence
        + reinforcement_bonus
        + strength_bonus
        + usage_bonus
    )

    return round(
        max(
            0.0,
            min(
                adaptive_confidence,
                1.0
            )
        ),
        4
    )


# =========================================
# GET ADAPTIVE MEMORY CONFIDENCE
# =========================================

def get_adaptive_memory_confidence(key):
    """
    Mengambil confidence adaptif.
    """

    return calculate_adaptive_confidence(
        key
    )


# =========================================
# MEMORY SCORE
# =========================================

def get_memory_score(key):
    """
    Menghitung score memory.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    try:

        priority = float(
            metadata.get(
                "priority",
                10
            )
        )

    except (
        TypeError,
        ValueError
    ):

        priority = 10.0

    try:

        use_count = max(
            0,
            int(
                metadata.get(
                    "use_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        use_count = 0

    usage_score = min(
        use_count * 5,
        50
    )

    reinforcement_score = (
        get_reinforcement_score(
            key
        )
    )

    confidence_score = round(
        calculate_adaptive_confidence(
            key
        ) * 50,
        2
    )

    score = (
        priority
        + usage_score
        + reinforcement_score
        + confidence_score
    )

    return round(
        score,
        2
    )


# =========================================
# MEMORY DECAY
# =========================================

def get_memory_decay(key):
    """
    Menghitung faktor decay.

    Minimum decay = 0.50.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 1.0

    last_used_at = metadata.get(
        "last_used_at"
    )

    if not last_used_at:
        return 1.0

    try:

        last_used = datetime.fromisoformat(
            last_used_at
        )

        elapsed_seconds = (
            datetime.now()
            - last_used
        ).total_seconds()

        elapsed_days = (
            elapsed_seconds / 86400
        )

        decay = (
            1.0
            - (
                elapsed_days
                * 0.05
            )
        )

        return round(
            max(
                decay,
                0.50
            ),
            4
        )

    except (
        ValueError,
        TypeError
    ):

        return 1.0


# =========================================
# MEMORY SCORE WITH DECAY
# =========================================

def get_memory_score_with_decay(key):
    """
    Mengambil score memory setelah decay.
    """

    score = get_memory_score(
        key
    )

    decay = get_memory_decay(
        key
    )

    return round(
        score * decay,
        2
    )


# =========================================
# MEMORY EXPIRY DAYS
# =========================================

def get_expiry_days(category):
    """
    Menentukan batas expiry berdasarkan kategori.
    """

    expiry_map = {

        "identity":
            None,

        "project":
            180,

        "task":
            30,

        "learning":
            90,

        "technology":
            120,

        "preference":
            180,

        "goal":
            120,

        "personal":
            180,

        "general":
            30
    }

    return expiry_map.get(
        category,
        30
    )


# =========================================
# MEMORY AGE
# =========================================

def get_memory_age_days(key):
    """
    Menghitung umur memory.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    timestamp = (
        metadata.get(
            "last_used_at"
        )
        or
        metadata.get(
            "updated_at"
        )
    )

    if not timestamp:
        return 0.0

    try:

        last_activity = (
            datetime.fromisoformat(
                timestamp
            )
        )

        elapsed_seconds = (
            datetime.now()
            - last_activity
        ).total_seconds()

        return max(
            elapsed_seconds / 86400,
            0.0
        )

    except (
        ValueError,
        TypeError
    ):

        return 0.0


# =========================================
# MEMORY EXPIRY CHECK
# =========================================

def is_memory_expired(key):
    """
    Mengecek apakah memory expired.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return False

    category = metadata.get(
        "category",
        "general"
    )

    expiry_days = (
        get_expiry_days(
            category
        )
    )

    if expiry_days is None:
        return False

    return (
        get_memory_age_days(key)
        >= expiry_days
    )


# =========================================
# MEMORY STATUS
# =========================================

def get_memory_status(key):
    """
    Status:

    active
    stale
    expired
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return "unknown"

    category = metadata.get(
        "category",
        "general"
    )

    expiry_days = (
        get_expiry_days(
            category
        )
    )

    if expiry_days is None:
        return "active"

    age_days = (
        get_memory_age_days(
            key
        )
    )

    stale_threshold = (
        expiry_days * 0.70
    )

    if age_days >= expiry_days:
        return "expired"

    if age_days >= stale_threshold:
        return "stale"

    return "active"


# =========================================
# MEMORY RECOVERY (PHASE 7.9)
# =========================================
#
# Sebelumnya tidak ada mekanisme untuk
# "menghidupkan kembali" memory yang sudah
# stale/expired selain menunggu update baru
# dari conflict resolution. Fungsi ini
# menyediakan jalur pemulihan eksplisit,
# misalnya ketika user kembali menyebut
# fakta lama yang sudah mulai memudar.
#

def recover_memory(key):
    """
    Memulihkan memory yang berstatus
    stale/expired dengan me-reset umurnya
    (last_used_at & updated_at -> sekarang),
    tanpa mengubah value/confidence-nya.

    Return dict berisi status recovery,
    atau None jika key tidak ditemukan.
    """

    metadata = load_metadata()

    if key not in metadata:
        return None

    previous_status = get_memory_status(key)

    now = get_timestamp()

    metadata[key]["updated_at"] = now
    metadata[key]["last_used_at"] = now

    history = metadata[key].get("history")

    if not isinstance(history, list):
        history = []

    history.append(
        {
            "event": "recovered",
            "previous_status": previous_status,
            "timestamp": now
        }
    )

    metadata[key]["history"] = history[-50:]

    save_metadata(metadata)

    return {
        "key": key,
        "previous_status": previous_status,
        "new_status": "active",
        "recovered_at": now
    }


# =========================================
# MEMORY HISTORY
# =========================================

def record_memory_history(
    key,
    old_value,
    new_value
):
    """
    Mencatat perubahan memory.
    """

    if not key or new_value is None:
        return False

    metadata = load_metadata()

    if key not in metadata:
        return False

    if "history" not in metadata[key]:

        metadata[key][
            "history"
        ] = []

    metadata[key][
        "history"
    ].append({

        "old_value":
            old_value,

        "new_value":
            new_value,

        "changed_at":
            get_timestamp()
    })

    metadata[key][
        "history"
    ] = metadata[key][
        "history"
    ][-20:]

    metadata[key][
        "updated_at"
    ] = get_timestamp()

    save_metadata(
        metadata
    )

    return True


# =========================================
# GET MEMORY HISTORY
# =========================================

def get_memory_history(key):
    """
    Mengambil history perubahan memory.
    """

    metadata = load_metadata()

    if key not in metadata:
        return []

    return metadata[key].get(
        "history",
        []
    )


# =========================================
# MEMORY REINFORCEMENT
# =========================================

def reinforce_memory(
    key,
    relevance=1.0
):
    """
    Memperkuat atau melemahkan memory
    berdasarkan feedback relevansi.

    relevance:

        0.0 = irrelevant
        0.5 = neutral
        1.0 = relevant

    Menggunakan adaptive weighted update.
    """

    if not key:
        return False

    metadata = load_metadata()

    if key not in metadata:
        return False

    # =====================================
    # NORMALIZE
    # =====================================

    try:

        relevance = float(
            relevance
        )

    except (
        TypeError,
        ValueError
    ):

        relevance = 0.5

    relevance = max(
        0.0,
        min(
            relevance,
            1.0
        )
    )

    # =====================================
    # CURRENT COUNT
    # =====================================

    try:

        current_count = max(
            0,
            int(
                metadata[key].get(
                    "reinforcement_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        current_count = 0

    # =====================================
    # CURRENT STRENGTH
    # =====================================

    try:

        current_strength = float(
            metadata[key].get(
                "reinforcement_strength",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        current_strength = 0.0

    current_strength = max(
        0.0,
        min(
            current_strength,
            1.0
        )
    )

    # =====================================
    # ADAPTIVE LEARNING RATE
    # =====================================

    if current_count <= 0:

        learning_rate = 1.0

    else:

        learning_rate = max(
            0.05,
            1.0 / (
                current_count + 1
            )
        )

        learning_rate = min(
            learning_rate,
            0.20
        )

    # =====================================
    # UPDATE STRENGTH
    # =====================================

    new_strength = (
        current_strength
        + (
            (
                relevance
                - current_strength
            )
            * learning_rate
        )
    )

    new_strength = max(
        0.0,
        min(
            new_strength,
            1.0
        )
    )

    # =====================================
    # TIMESTAMP
    # =====================================

    now = get_timestamp()

    new_count = (
        current_count + 1
    )

    # =====================================
    # UPDATE
    # =====================================

    metadata[key][
        "reinforcement_count"
    ] = new_count

    metadata[key][
        "reinforcement_strength"
    ] = round(
        new_strength,
        4
    )

    metadata[key][
        "last_reinforcement_relevance"
    ] = round(
        relevance,
        4
    )

    metadata[key][
        "last_reinforced_at"
    ] = now

    metadata[key][
        "updated_at"
    ] = now

    # =====================================
    # HISTORY
    # =====================================

    history = metadata[key].get(
        "reinforcement_history",
        []
    )

    if not isinstance(
        history,
        list
    ):

        history = []

    history.append({

        "relevance":
            round(
                relevance,
                4
            ),

        "strength":
            round(
                new_strength,
                4
            ),

        "count":
            new_count,

        "learning_rate":
            round(
                learning_rate,
                4
            ),

        "reinforced_at":
            now
    })

    metadata[key][
        "reinforcement_history"
    ] = history[-50:]

    # =====================================
    # SAVE
    # =====================================

    save_metadata(
        metadata
    )

    return True


# =========================================
# REINFORCEMENT STRENGTH
# =========================================

def get_reinforcement_strength(key):
    """
    Mengambil reinforcement strength.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    try:

        strength = float(
            metadata.get(
                "reinforcement_strength",
                0.0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        return 0.0

    return max(
        0.0,
        min(
            strength,
            1.0
        )
    )


# =========================================
# REINFORCEMENT STATISTICS
# =========================================

def get_reinforcement_statistics(key):
    """
    Mengambil statistik reinforcement memory.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return {}

    history = metadata.get(
        "reinforcement_history",
        []
    )

    if not isinstance(
        history,
        list
    ):

        history = []

    relevant = 0
    neutral = 0
    irrelevant = 0

    for item in history:

        if not isinstance(
            item,
            dict
        ):
            continue

        try:

            relevance = float(
                item.get(
                    "relevance",
                    0.5
                )
            )

        except (
            TypeError,
            ValueError
        ):

            relevance = 0.5

        if relevance >= 0.75:

            relevant += 1

        elif relevance <= 0.25:

            irrelevant += 1

        else:

            neutral += 1

    total = (
        relevant
        + neutral
        + irrelevant
    )

    if total > 0:

        relevance_rate = (
            relevant / total
        )

    else:

        relevance_rate = 0.0

    return {

        "key":
            key,

        "total":
            total,

        "relevant":
            relevant,

        "neutral":
            neutral,

        "irrelevant":
            irrelevant,

        "relevance_rate":
            round(
                relevance_rate,
                4
            ),

        "strength":
            get_reinforcement_strength(
                key
            ),

        "score":
            get_reinforcement_score(
                key
            )
    }


# =========================================
# MEMORY TYPE
# =========================================

def get_memory_type(key):
    """
    Mengambil tipe memory berdasarkan metadata.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return "unknown"

    return metadata.get(
        "memory_type",
        metadata.get(
            "type",
            "unknown"
        )
    )


# =========================================
# CONSOLIDATION
# =========================================

def consolidate_memory(key):
    """
    Menentukan tingkat consolidation memory.

    Berdasarkan:

    - use_count
    - reinforcement
    - confidence
    """

    metadata = get_metadata(
        key
    )

    if not metadata:

        return {

            "consolidation":
                "unknown",

            "consolidation_score":
                0.0
        }

    try:

        use_count = max(
            0,
            int(
                metadata.get(
                    "use_count",
                    0
                )
            )
        )

    except (
        TypeError,
        ValueError
    ):

        use_count = 0

    reinforcement_strength = (
        get_reinforcement_strength(
            key
        )
    )

    confidence = (
        calculate_adaptive_confidence(
            key
        )
    )

    usage_score = min(
        use_count / 100,
        1.0
    )

    score = (
        usage_score * 0.30
        + reinforcement_strength * 0.40
        + confidence * 0.30
    )

    score = round(
        score,
        4
    )

    if score >= 0.80:

        consolidation = "strong"

    elif score >= 0.50:

        consolidation = "medium"

    else:

        consolidation = "weak"

    return {

        "consolidation":
            consolidation,

        "consolidation_score":
            score
    }


# =========================================
# LEARNED MEMORY IMPORTANCE
# =========================================

def get_learned_memory_importance(key):
    """
    Mengambil learned importance memory.
    """

    metadata = get_metadata(
        key
    )

    if not metadata:
        return 0.0

    value = metadata.get(
        "learned_importance",
        0.0
    )

    if value is None:
        return 0.0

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
# MEMORY IMPORTANCE
# =========================================

def get_memory_importance(key):
    """
    Mengambil learned importance memory.

    Jika belum pernah dipelajari,
    menggunakan priority sebagai fallback.
    """

    metadata = get_metadata(key)

    if not metadata:
        return 0.0

    learned_importance = metadata.get(
        "learned_importance"
    )

    # =====================================
    # LEARNED IMPORTANCE
    # =====================================

    if learned_importance is not None:

        try:

            return float(
                learned_importance
            )

        except (
            TypeError,
            ValueError
        ):

            pass

    # =====================================
    # FALLBACK PRIORITY
    # =====================================

    try:

        priority = float(
            metadata.get(
                "priority",
                0
            )
        )

    except (
        TypeError,
        ValueError
    ):

        priority = 0.0

    return priority


# =========================================
# SET / UPDATE LEARNED IMPORTANCE (PHASE 5.6)
# =========================================
#
# Ini adalah bagian yang sebelumnya HILANG
# dari pipeline aktif: nilai learned_importance
# hanya bisa dibaca, tidak pernah ditulis oleh
# kode yang benar-benar berjalan.
#
# Fungsi ini menyatukan proses pembelajaran
# importance (sebelumnya di importance_learning.py
# yang orphan) ke dalam layer metadata resmi,
# lengkap dengan riwayatnya.
#

def update_learned_importance(
    key,
    new_importance,
    reason="importance_learning"
):
    """
    Menulis learned_importance baru ke metadata,
    sekaligus mencatat riwayatnya di
    importance_history.
    """

    metadata = load_metadata()

    if key not in metadata:
        return None

    try:

        new_importance = float(
            new_importance
        )

    except (
        TypeError,
        ValueError
    ):

        return None

    new_importance = max(
        0.0,
        min(
            100.0,
            new_importance
        )
    )

    old_importance = metadata[key].get(
        "learned_importance"
    )

    metadata[key]["learned_importance"] = (
        new_importance
    )

    metadata[key]["last_importance_learning_at"] = (
        get_timestamp()
    )

    history = metadata[key].get(
        "importance_history"
    )

    if not isinstance(history, list):
        history = []

    history.append(
        {
            "old_importance": old_importance,
            "new_importance": new_importance,
            "reason": reason,
            "timestamp": get_timestamp()
        }
    )

    # Batasi riwayat agar file tidak membengkak
    metadata[key]["importance_history"] = (
        history[-50:]
    )

    save_metadata(metadata)

    return new_importance


def adjust_memory_importance(
    key,
    relevance,
    step=10.0
):
    """
    Menyesuaikan learned_importance berdasarkan
    sinyal relevance (0.0 - 1.0).

    relevance 1.0 -> importance naik penuh (+step)
    relevance 0.5 -> tidak berubah
    relevance 0.0 -> importance turun penuh (-step)

    Ini adalah fungsi yang sebelumnya di-import
    oleh importance_learning.py namun tidak pernah
    benar-benar ada, sehingga Phase 5.6 tidak
    pernah bisa berjalan.
    """

    metadata = get_metadata(key)

    if not metadata:
        return None

    try:
        relevance = float(relevance)
    except (TypeError, ValueError):
        relevance = 0.5

    relevance = max(0.0, min(1.0, relevance))

    current = metadata.get("learned_importance")

    if current is None:
        current = get_memory_importance(key)

    try:
        current = float(current)
    except (TypeError, ValueError):
        current = 0.0

    adjustment = (relevance - 0.5) * 2 * step

    new_importance = current + adjustment

    return update_learned_importance(
        key,
        new_importance,
        reason=f"relevance={round(relevance, 2)}"
    )


def reset_learned_memory_importance(key):
    """
    Mengembalikan learned_importance ke None,
    sehingga sistem kembali fallback ke priority
    (lihat get_memory_importance).
    """

    metadata = load_metadata()

    if key not in metadata:
        return False

    metadata[key]["learned_importance"] = None
    metadata[key]["last_importance_learning_at"] = (
        get_timestamp()
    )

    save_metadata(metadata)

    return True


# =========================================
# MEMORY RELATIONSHIP INTELLIGENCE (PHASE 6.4)
# =========================================
#
# Mencatat memory mana yang sering
# dipakai bersamaan dalam satu percakapan,
# lalu menggunakannya sebagai sinyal
# hubungan antar-memory (co-occurrence).
#

def record_memory_relationship(key_a, key_b):
    """
    Mencatat bahwa dua memory dipakai
    bersamaan dalam satu turn percakapan.
    """

    if (
        not key_a
        or not key_b
        or key_a == key_b
    ):
        return

    metadata = load_metadata()

    for source, target in (
        (key_a, key_b),
        (key_b, key_a)
    ):

        if source not in metadata:
            continue

        related = metadata[source].get(
            "related_memories"
        )

        if not isinstance(related, dict):
            related = {}

        related[target] = (
            related.get(target, 0) + 1
        )

        metadata[source]["related_memories"] = (
            related
        )

    save_metadata(metadata)


def get_related_memories(key, limit=5):
    """
    Mengambil memory-memory yang paling
    sering berhubungan (co-occur) dengan
    sebuah memory, diurutkan dari
    yang paling kuat hubungannya.
    """

    metadata = get_metadata(key)

    if not metadata:
        return []

    related = metadata.get(
        "related_memories"
    )

    if not isinstance(related, dict) or not related:
        return []

    ranked = sorted(
        related.items(),
        key=lambda item: item[1],
        reverse=True
    )

    return [
        {"key": related_key, "strength": count}
        for related_key, count in ranked[:limit]
    ]


def get_memory_relationship_score(key_a, key_b):
    """
    Skor kekuatan hubungan (0.0 - 1.0)
    antara dua memory berdasarkan
    frekuensi co-occurrence relatif
    terhadap hubungan terkuat key_a.
    """

    related = get_related_memories(key_a, limit=999)

    if not related:
        return 0.0

    max_strength = max(
        item["strength"] for item in related
    )

    for item in related:

        if item["key"] == key_b:

            if max_strength == 0:
                return 0.0

            return round(
                item["strength"] / max_strength,
                4
            )

    return 0.0


def group_related_memories(key, limit=5):
    """
    Mengelompokkan memory yang berhubungan
    dengan sebuah memory menjadi satu grup
    konteks (untuk Advanced Contextual
    Retrieval / grouping).
    """

    related = get_related_memories(key, limit)

    group = [key] + [
        item["key"] for item in related
    ]

    # Hilangkan duplikat, jaga urutan
    seen = set()
    ordered_group = []

    for item_key in group:

        if item_key in seen:
            continue

        seen.add(item_key)
        ordered_group.append(item_key)

    return ordered_group


def get_importance_history(key):
    """
    Mengambil riwayat pembelajaran importance
    sebuah memory.
    """

    metadata = get_metadata(key)

    if not metadata:
        return []

    history = metadata.get(
        "importance_history"
    )

    if not isinstance(history, list):
        return []

    return history