from src.memory_manager import find_relevant_memory
from src.memory import get_recent_memory
from src.memory_lifecycle import reinforce


def _reinforce_used_key(key):
    """
    Menjalankan reinforcement + importance
    learning (Phase 5.1/5.6) untuk memory yang
    dipakai pada jalur rule-based ini.

    Sebelumnya jalur ini (profile_responder)
    sama sekali tidak menyentuh pipeline
    learning -- hanya jalur Groq/memory_context
    yang belajar. Ini membuat memory yang paling
    sering ditanya justru paling jarang "belajar".
    """

    if not key:
        return

    try:
        reinforce(key, relevance=1.0)
    except Exception:
        pass


def answer_profile_question(user_input):
    """
    Menjawab pertanyaan berdasarkan profile memory
    dan conversation memory tanpa menggunakan Groq.
    """

    text = user_input.lower().strip()

    # =========================================
    # NAMA
    # =========================================

    has_name = (
        "siapa saya" in text
        or "siapa nama saya" in text
        or "nama saya siapa" in text
        or "nama saya apa" in text
    )

    if has_name:

        memory = find_relevant_memory(
            "siapa nama saya"
        )

        if "name" in memory:
            _reinforce_used_key("name")
            return f"Nama kamu adalah {memory['name']}."

        return "Saya belum mengetahui nama kamu."

    # =========================================
    # PROJECT
    # =========================================

    has_project = (
        "apa project saya" in text
        or "project saya apa" in text
        or "apa proyek saya" in text
        or "proyek saya apa" in text
        or "project yang saya buat" in text
        or "proyek yang saya buat" in text
    )

    # =========================================
    # PROJECT GOAL
    # =========================================

    has_project_goal = (
        "kenapa saya membuat clay" in text
        or "mengapa saya membuat clay" in text
        or "apa tujuan saya membuat clay" in text
        or "tujuan saya membuat clay" in text
        or "untuk apa saya membuat clay" in text
        or "tujuan clay" in text
        or "tujuan project saya" in text
        or "tujuan proyek saya" in text
    )

    # =========================================
    # TASK GOAL
    # =========================================

    has_task_goal = (
        "kenapa saya membuat sistem memory" in text
        or "mengapa saya membuat sistem memory" in text
        or "apa tujuan saya membuat sistem memory" in text
        or "tujuan saya membuat sistem memory" in text
        or "untuk apa saya membuat sistem memory" in text
        or "tujuan sistem memory" in text
        or "kenapa sistem memory dibuat" in text
        or "mengapa sistem memory dibuat" in text
    )

    # =========================================
    # CURRENT LEARNING
    # =========================================

    has_learning = (
        "apa yang sedang saya pelajari" in text
        or "saya sedang belajar apa" in text
        or "apa yang saya pelajari" in text
        or "saya lagi belajar apa" in text
        or "apa yang lagi saya pelajari" in text
    )

    # =========================================
    # CURRENT TASK
    # =========================================

    has_task = (
        "apa yang sedang saya kerjakan" in text
        or "saya sedang mengerjakan apa" in text
        or "apa pekerjaan saya sekarang" in text
        or "apa tugas saya sekarang" in text
        or "tugas saya sekarang apa" in text
        or "pekerjaan saya sekarang apa" in text
        or "yang sedang saya kerjakan apa" in text
        or "saya sedang membuat apa" in text
        or "saya sedang membangun apa" in text
        or "saya sedang mengembangkan apa" in text
        or "apa yang saya kerjakan sekarang" in text
        or "saya lagi mengerjakan apa" in text
    )

    # =========================================
    # PROGRAMMING LANGUAGE
    # =========================================

    has_programming_language = (
        "bahasa pemrograman saya apa" in text
        or "apa bahasa pemrograman saya" in text
        or "saya menggunakan bahasa apa" in text
        or "bahasa apa yang saya gunakan" in text
    )

    # =========================================
    # PROJECT GOAL RESPONSE
    # =========================================

    if has_project_goal:

        memory = find_relevant_memory(
            "kenapa saya membuat CLAY"
        )

        if "project_goal" in memory:

            _reinforce_used_key("project_goal")

            return (
                "Kamu membuat CLAY karena "
                f"{memory['project_goal']}."
            )

        return (
            "Saya belum mengetahui tujuan "
            "utama kamu membuat CLAY."
        )

    # =========================================
    # TASK GOAL RESPONSE
    # =========================================

    if has_task_goal:

        memory = find_relevant_memory(
            "kenapa saya membuat sistem memory"
        )

        if "task_goal" in memory:

            _reinforce_used_key("task_goal")

            value = memory["task_goal"]

            # Mengubah format:
            # "sistem memory untuk CLAY agar CLAY..."
            #
            # menjadi:
            # "agar CLAY..."

            if " agar " in value:

                purpose = value.split(
                    " agar ",
                    1
                )[1]

                return (
                    "Tujuan kamu membuat sistem memory "
                    f"adalah agar {purpose}."
                )

            return (
                "Tujuan kamu membuat sistem memory "
                f"adalah {value}."
            )

        return (
            "Saya belum mengetahui tujuan "
            "kamu membuat sistem memory."
        )

    # =========================================
    # PROFILE RESPONSE
    # =========================================

    profile_parts = []

    if has_project:

        memory = find_relevant_memory(
            "apa project saya"
        )

        if "project" in memory:

            _reinforce_used_key("project")

            profile_parts.append(
                f"Project kamu adalah {memory['project']}."
            )

    if has_learning:

        memory = find_relevant_memory(
            "apa yang sedang saya pelajari"
        )

        if "current_learning" in memory:

            _reinforce_used_key("current_learning")

            profile_parts.append(
                f"Kamu sedang belajar "
                f"{memory['current_learning']}."
            )

    if has_task:

        memory = find_relevant_memory(
            "apa yang sedang saya kerjakan"
        )

        if "current_task" in memory:

            _reinforce_used_key("current_task")

            profile_parts.append(
                f"Kamu sedang mengerjakan "
                f"{memory['current_task']}."
            )

    if has_programming_language:

        memory = find_relevant_memory(
            "bahasa pemrograman saya"
        )

        if "programming_language" in memory:

            _reinforce_used_key("programming_language")

            profile_parts.append(
                f"Bahasa pemrograman yang kamu "
                f"gunakan adalah "
                f"{memory['programming_language']}."
            )

    if profile_parts:

        return " ".join(profile_parts)

    # =========================================
    # PESAN TERAKHIR
    # =========================================

    if (
        "apa yang baru saja saya katakan" in text
        or "apa yang barusan saya katakan" in text
        or "apa yang saya katakan tadi" in text
        or "pesan terakhir saya apa" in text
        or "apa pesan terakhir saya" in text
    ):

        memories = get_recent_memory(
            limit=5
        )

        if not memories:
            return "Belum ada percakapan sebelumnya."

        for memory in reversed(memories):

            previous_user_message = (
                memory.get(
                    "user",
                    ""
                ).strip()
            )

            if not previous_user_message:
                continue

            if previous_user_message.lower() == text:
                continue

            return (
                "Kamu baru saja mengatakan: "
                f"{previous_user_message}"
            )

        return "Belum ada pesan pengguna sebelumnya."

    # =========================================
    # PERCAKAPAN TERAKHIR
    # =========================================

    if (
        "apa yang kita bicarakan terakhir" in text
        or "apa yang kita bahas terakhir" in text
        or "pembicaraan terakhir kita apa" in text
        or "percakapan terakhir kita apa" in text
    ):

        memories = get_recent_memory(
            limit=3
        )

        if not memories:
            return "Belum ada percakapan sebelumnya."

        lines = []

        for memory in memories:

            lines.append(
                f"Kamu: {memory['user']}\n"
                f"CLAY: {memory['clay']}"
            )

        return "\n\n".join(lines)

    # =========================================
    # BUKAN PERTANYAAN PROFILE
    # =========================================

    return None

