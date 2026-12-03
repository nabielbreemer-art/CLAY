from config.settings import AI_NAME, AI_VERSION, AI_CREATOR

from src.memory import get_recent_memory, clear_memory

from src.memory_manager import (
    get_profile_memory,
    remove_profile_memory,
    clear_profile_memory
)


def handle_command(user_input):
    command = user_input.strip()
    command_lower = command.lower()

    # ==============================
    # HELP
    # ==============================

    if command_lower == "/help":
        return f"""
Perintah {AI_NAME}:

/help
Menampilkan daftar perintah.

/status
Menampilkan status {AI_NAME}.

/version
Menampilkan versi {AI_NAME}.

/creator
Menampilkan pembuat {AI_NAME}.

/memory
Menampilkan conversation memory.

/profile
Menampilkan profile memory.

/forget <key>
Menghapus satu profile memory.

/clear-profile
Meminta konfirmasi untuk menghapus seluruh profile memory.

/confirm-clear-profile
Menghapus seluruh profile memory.

/clear-memory
Meminta konfirmasi untuk menghapus seluruh conversation memory.

/confirm-clear-memory
Menghapus seluruh conversation memory.

/exit
Keluar dari {AI_NAME}.
"""

    # ==============================
    # STATUS
    # ==============================

    elif command_lower == "/status":
        memories = get_recent_memory()
        profile = get_profile_memory()

        return f"""
## {AI_NAME} STATUS

Nama       : {AI_NAME}
Versi      : {AI_VERSION}
Pembuat    : {AI_CREATOR}
AI Engine  : Groq
Memory     : Aktif
Profile    : {len(profile)} data
Percakapan : {len(memories)} percakapan
Status     : Online
"""

    # ==============================
    # VERSION
    # ==============================

    elif command_lower == "/version":
        return f"{AI_NAME} versi {AI_VERSION}"

    # ==============================
    # CREATOR
    # ==============================

    elif command_lower == "/creator":
        return (
            f"{AI_NAME} dibuat dan sedang dikembangkan "
            f"oleh {AI_CREATOR}."
        )

    # ==============================
    # CONVERSATION MEMORY
    # ==============================

    elif command_lower == "/memory":
        memories = get_recent_memory()

        if not memories:
            return f"{AI_NAME}: Conversation memory masih kosong."

        result = f"\nMEMORY {AI_NAME}\n"
        result += "----------------\n"

        for index, memory in enumerate(memories, start=1):
            result += (
                f"\n{index}. Kamu:\n"
                f"{memory['user']}\n\n"
                f"{AI_NAME}:\n"
                f"{memory['clay']}\n"
            )

        return result

    # ==============================
    # PROFILE MEMORY
    # ==============================

    elif command_lower == "/profile":
        profile = get_profile_memory()

        if not profile:
            return f"{AI_NAME}: Profile memory masih kosong."

        result = f"\nPROFILE MEMORY {AI_NAME}\n"
        result += "----------------------\n"

        for key, value in profile.items():
            result += f"{key}: {value}\n"

        return result

    # ==============================
    # FORGET PROFILE MEMORY
    # ==============================

    elif command_lower.startswith("/forget"):
        parts = command.split(maxsplit=1)

        if len(parts) < 2:
            return (
                "Gunakan format:\n"
                "/forget <key>\n\n"
                "Contoh:\n"
                "/forget current_learning"
            )

        key = parts[1].strip()

        if key.lower() == "all":
            return (
                "Untuk menghapus seluruh profile memory, "
                "gunakan:\n"
                "/clear-profile"
            )

        if remove_profile_memory(key):
            return (
                f"Profile memory '{key}' "
                f"berhasil dihapus."
            )

        return (
            f"Profile memory '{key}' "
            f"tidak ditemukan."
        )

    # ==============================
    # REQUEST CLEAR PROFILE
    # ==============================

    elif command_lower == "/clear-profile":
        profile = get_profile_memory()

        if not profile:
            return "Profile memory sudah kosong."

        return (
            "PERINGATAN!\n\n"
            "Semua profile memory akan dihapus.\n"
            "Data seperti nama, project, bahasa pemrograman, "
            "dan informasi lainnya akan dihapus.\n\n"
            "Jika yakin, ketik:\n"
            "/confirm-clear-profile"
        )

    # ==============================
    # CONFIRM CLEAR PROFILE
    # ==============================

    elif command_lower == "/confirm-clear-profile":
        clear_profile_memory()

        return "Semua profile memory telah dihapus."

    # ==============================
    # REQUEST CLEAR CONVERSATION
    # ==============================

    elif command_lower == "/clear-memory":
        memories = get_recent_memory()

        if not memories:
            return "Conversation memory sudah kosong."

        return (
            "PERINGATAN!\n\n"
            "Semua conversation memory akan dihapus.\n\n"
            "Jika yakin, ketik:\n"
            "/confirm-clear-memory"
        )

    # ==============================
    # CONFIRM CLEAR CONVERSATION
    # ==============================

    elif command_lower == "/confirm-clear-memory":
        clear_memory()

        return "Semua conversation memory telah dihapus."

    # ==============================
    # EXIT
    # ==============================

    elif command_lower == "/exit":
        return "EXIT"

    return None