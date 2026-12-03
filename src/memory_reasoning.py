from src.memory_manager import (
    get_profile_memory,
    find_relevant_memory
)


# =========================================
# MEMORY RELATION CONTEXT
# =========================================

def build_memory_relation_context(user_input):
    """
    Membangun konteks hubungan antar-memory
    berdasarkan pertanyaan pengguna.
    """

    text = user_input.lower().strip()

    profile = get_profile_memory()

    if not profile:
        return ""

    context_parts = []

    # =========================================
    # PROJECT
    # =========================================

    project = profile.get("project")

    if project:
        context_parts.append(
            f"Project utama pengguna: {project}"
        )

    # =========================================
    # PROJECT GOAL
    # =========================================

    project_goal = profile.get("project_goal")

    project_goal_keywords = [
        "kenapa saya membuat clay",
        "mengapa saya membuat clay",
        "tujuan saya membuat clay",
        "apa tujuan saya membuat clay",
        "untuk apa saya membuat clay",
        "tujuan clay",
        "tujuan project saya",
        "tujuan proyek saya",
        "tujuan utama clay",
        "alasan saya membuat clay",
        "kenapa saya membuat project",
        "mengapa saya membuat project"
    ]

    if (
        project_goal
        and any(
            keyword in text
            for keyword in project_goal_keywords
        )
    ):
        context_parts.append(
            f"Tujuan project pengguna: {project_goal}"
        )

    # =========================================
    # CURRENT TASK
    # =========================================

    current_task = profile.get("current_task")

    task_keywords = [
        "sedang saya kerjakan",
        "yang sedang saya kerjakan",
        "apa yang saya kerjakan",
        "tugas saya",
        "current task",
        "sedang saya buat",
        "sedang saya kembangkan",
        "sistem memory",
        "tugas saat ini"
    ]

    if (
        current_task
        and any(
            keyword in text
            for keyword in task_keywords
        )
    ):
        context_parts.append(
            f"Tugas saat ini: {current_task}"
        )

    # =========================================
    # TASK GOAL
    # =========================================

    task_goal = profile.get("task_goal")

    task_goal_keywords = [
        "kenapa saya membuat sistem memory",
        "mengapa saya membuat sistem memory",
        "tujuan saya membuat sistem memory",
        "apa tujuan saya membuat sistem memory",
        "untuk apa saya membuat sistem memory",
        "tujuan sistem memory",
        "kenapa sistem memory dibuat",
        "mengapa sistem memory dibuat",
        "hubungan sistem memory dengan clay",
        "hubungan memory dengan clay",
        "fungsi sistem memory"
    ]

    if (
        task_goal
        and any(
            keyword in text
            for keyword in task_goal_keywords
        )
    ):
        context_parts.append(
            f"Tujuan tugas: {task_goal}"
        )

    # =========================================
    # CURRENT LEARNING
    # =========================================

    current_learning = profile.get(
        "current_learning"
    )

    learning_keywords = [
        "sedang saya pelajari",
        "apa yang saya pelajari",
        "apa yang sedang saya pelajari",
        "sedang belajar",
        "yang sedang saya pelajari",
        "apa yang saya belajar",
        "yang saya belajar",
        "dipelajari",
        "belajar apa",
        "python"
    ]

    if (
        current_learning
        and any(
            keyword in text
            for keyword in learning_keywords
        )
    ):
        context_parts.append(
            f"Sedang dipelajari: {current_learning}"
        )

    # =========================================
    # PROGRAMMING LANGUAGE
    # =========================================

    programming_language = profile.get(
        "programming_language"
    )

    programming_keywords = [
        "bahasa pemrograman",
        "bahasa program",
        "programming language",
        "bahasa yang saya gunakan",
        "bahasa yang saya pakai",
        "python"
    ]

    if (
        programming_language
        and any(
            keyword in text
            for keyword in programming_keywords
        )
    ):
        context_parts.append(
            f"Bahasa pemrograman: "
            f"{programming_language}"
        )

    # =========================================
    # RELASI PROJECT + LEARNING
    # =========================================

    project_learning_relation = (
        project
        and current_learning
        and (
            "hubungan project saya dengan" in text
            or "hubungan proyek saya dengan" in text
            or "hubungan project dengan" in text
            or "hubungan proyek dengan" in text
            or "hubungan project saya dan" in text
            or "hubungan proyek saya dan" in text
            or "hubungan antara project" in text
            or "hubungan antara proyek" in text
        )
    )

    if project_learning_relation:

        context_parts.append(
            "Hubungan project dan pembelajaran: "
            f"Project {project} dikembangkan "
            f"dengan memanfaatkan "
            f"{current_learning} yang sedang "
            f"dipelajari pengguna."
        )

    # =========================================
    # RELASI MEMORY + PROJECT
    # =========================================

    memory_project_relation = (
        project
        and task_goal
        and (
            "hubungan sistem memory dengan clay"
            in text
            or "hubungan memory dengan clay"
            in text
            or "hubungan sistem memory dan clay"
            in text
            or "hubungan memory dan clay"
            in text
            or "fungsi sistem memory" in text
            or "peran sistem memory" in text
        )
    )

    if memory_project_relation:

        context_parts.append(
            "Hubungan sistem memory dan project: "
            f"Sistem memory merupakan bagian dari "
            f"project {project} dan bertujuan "
            f"agar {project} dapat mengingat "
            f"informasi pengguna."
        )

    # =========================================
    # PROJECT + GOAL + TASK
    # =========================================

    complete_project_relation = (
        project
        and project_goal
        and current_task
        and task_goal
        and (
            "jelaskan project saya" in text
            or "jelaskan proyek saya" in text
            or "project saya secara lengkap" in text
            or "proyek saya secara lengkap" in text
            or "ceritakan project saya" in text
            or "ceritakan proyek saya" in text
        )
    )

    if complete_project_relation:

        context_parts.append(
            "Hubungan keseluruhan project: "
            f"{project} adalah project utama pengguna. "
            f"Tujuannya adalah {project_goal}. "
            f"Saat ini pengguna sedang mengerjakan "
            f"{current_task}, dengan tujuan "
            f"{task_goal}. "
            f"Pengguna sedang mempelajari "
            f"{current_learning} untuk mendukung "
            f"pengembangan project tersebut."
        )

    # =========================================
    # FALLBACK: MEMORY RELEVAN
    # =========================================

    if not context_parts:

        relevant = find_relevant_memory(
            user_input
        )

        for key, value in relevant.items():

            if key == "project":
                context_parts.append(
                    f"Project utama pengguna: {value}"
                )

            elif key == "project_goal":
                context_parts.append(
                    f"Tujuan project pengguna: {value}"
                )

            elif key == "current_task":
                context_parts.append(
                    f"Tugas saat ini: {value}"
                )

            elif key == "task_goal":
                context_parts.append(
                    f"Tujuan tugas: {value}"
                )

            elif key == "current_learning":
                context_parts.append(
                    f"Sedang dipelajari: {value}"
                )

            elif key == "programming_language":
                context_parts.append(
                    f"Bahasa pemrograman: {value}"
                )

    # =========================================
    # HASIL
    # =========================================

    return "\n".join(
        context_parts
    )
