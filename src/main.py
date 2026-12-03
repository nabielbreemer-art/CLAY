import sys
import os


# =========================================
# PROJECT ROOT
# =========================================

sys.path.append(
    os.path.dirname(
        os.path.dirname(
            os.path.abspath(__file__)
        )
    )
)


# =========================================
# CONFIG
# =========================================

from config.settings import (
    AI_NAME,
    WELCOME_MESSAGE
)


# =========================================
# BRAIN
# =========================================

from src.brain import (
    think
)


# =========================================
# MEMORY
# =========================================
#
# add_memory() TIDAK lagi dipanggil di sini.
# Sejak Phase 8 (Brain Integration), brain.py
# yang bertanggung jawab penuh menyimpan
# percakapan (8.9) dan menjalankan post-response
# learning cycle (8.10) -- lihat src/brain.py.
# Ini membuat main.py murni jadi CLI adapter,
# dan pipeline yang sama bisa dipakai ulang oleh
# interface lain (mis. Web Backend di Phase 11)
# tanpa duplikasi logic.
#

from src.memory import (
    get_recent_memory
)


# =========================================
# COMMAND SYSTEM
# =========================================

from src.commands import (
    handle_command
)


# =========================================
# MEMORY CONTEXT
# =========================================

from src.memory_context import (
    build_memory_context
)


# =========================================
# FACE ID (CLI JUGA TERKUNCI)
# =========================================

from src.face_cli import require_face_unlock
from src.user_context import set_current_user, OWNER_USER_ID

if not require_face_unlock():

    sys.exit(1)

# CLI memakai data pemilik yang sama dengan versi web.
set_current_user(OWNER_USER_ID)


# =========================================
# START
# =========================================

print(
    WELCOME_MESSAGE
)


# =========================================
# MAIN LOOP
# =========================================

while True:

    user_input = input(
        "Kamu: "
    )

    command = (
        user_input
        .lower()
        .strip()
    )


    # =====================================
    # EMPTY INPUT
    # =====================================

    if not command:

        continue


    # =====================================
    # COMMAND SYSTEM
    # =====================================

    if command.startswith("/"):

        command_response = (
            handle_command(
                user_input
            )
        )

        if command_response == "EXIT":

            print(
                f"{AI_NAME}: "
                "Sampai jumpa!"
            )

            break

        if command_response:

            print(
                f"{AI_NAME}: "
                f"{command_response}"
            )

            continue


    # =====================================
    # PERINTAH KELUAR
    # =====================================

    if command == "keluar":

        print(
            f"{AI_NAME}: "
            "Sampai jumpa!"
        )

        break


    # =====================================
    # LIHAT MEMORI
    # =====================================

    if command == "lihat memori":

        memories = get_recent_memory()

        if not memories:

            print(
                f"{AI_NAME}: "
                "Belum ada memori."
            )

        else:

            print(
                f"\n{AI_NAME}: "
                "Berikut memori terakhir saya:"
            )

            for memory in memories:

                print(
                    f"Kamu: "
                    f"{memory['user']}"
                )

                print(
                    f"{AI_NAME}: "
                    f"{memory['clay']}"
                )

                print()

        continue


    # =====================================
    # BUILD MEMORY CONTEXT (MANUAL/EXTERNAL)
    # =====================================
    #
    # brain.think() sudah membangun memory
    # context-nya sendiri secara internal
    # (memory context gateway). Argumen ini
    # tersedia untuk menyisipkan context
    # tambahan dari luar bila diperlukan.
    #

    memory_context = (
        build_memory_context(
            user_input
        )
    )


    # =====================================
    # THINK
    # =====================================
    #
    # Seluruh pipeline (retrieval, ranking,
    # context construction, AI reasoning,
    # response generation, memory update,
    # reinforcement) dijalankan di dalam
    # brain.py -- lihat Phase 8.
    #

    response = think(
        user_input,
        memory_context
    )


    # =====================================
    # DISPLAY RESPONSE
    # =====================================

    print(
        f"{AI_NAME}: "
        f"{response}"
    )
