import json
import os
import shutil
from datetime import datetime

from src import user_context


def _memory_file():
    """
    Path file memory milik user yang SEDANG AKTIF (lihat
    src/user_context.py). Dulu ini konstanta global
    ("data/memory.json") sehingga semua akun berbagi
    memory yang sama -- sekarang setiap user punya
    file-nya sendiri di data/users/<user_id>/memory.json.
    """

    return user_context.get_user_data_path("memory.json")


# =========================================
# LOAD MEMORY (PHASE 9.4: CORRUPTED JSON)
# =========================================

def load_memory():
    """
    Membaca conversation memory.

    Jika file rusak (corrupted JSON) atau
    gagal dibaca, memory tidak langsung
    hilang: file yang rusak di-backup dulu
    (untuk forensik/pemulihan manual),
    lalu sistem tetap berjalan dengan
    memory kosong (graceful degradation)
    alih-alih crash total.
    """

    if not os.path.exists(_memory_file()):
        return []

    try:

        with open(_memory_file(), "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, list):
            return []

        # Kompatibilitas data lama: sebelum rename ke CLAY, balasan AI
        # disimpan dengan kunci "breem". Normalisasi ke "clay" saat dibaca
        # supaya seluruh modul lain cukup mengenal satu kunci.
        for entry in data:
            if isinstance(entry, dict) and "breem" in entry:
                legacy_reply = entry.pop("breem")
                entry.setdefault("clay", legacy_reply)

        return data

    except (json.JSONDecodeError, OSError, UnicodeDecodeError):

        _backup_corrupted_file(_memory_file())

        return []


def _backup_corrupted_file(path):
    """
    9.10 RECOVERY MECHANISM

    Menyimpan salinan file yang rusak dengan
    timestamp, supaya tidak langsung hilang
    dan bisa diperiksa/dipulihkan manual.
    """

    try:

        if not os.path.exists(path):
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        backup_path = f"{path}.corrupted.{timestamp}.bak"

        shutil.copy2(path, backup_path)

    except OSError:

        pass


# =========================================
# SAVE MEMORY (ATOMIC WRITE)
# =========================================

def save_memory(memory):
    """
    Menyimpan conversation memory dengan
    atomic write (tulis ke file sementara,
    lalu rename), supaya proses yang gagal
    di tengah jalan tidak meninggalkan file
    JSON setengah-tertulis yang akan
    menyebabkan corrupted JSON di load
    berikutnya.
    """

    directory = os.path.dirname(_memory_file())

    if directory:
        os.makedirs(directory, exist_ok=True)

    temp_path = f"{_memory_file()}.tmp"

    try:

        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(memory, file, indent=4, ensure_ascii=False)

        os.replace(temp_path, _memory_file())

    except OSError:

        # Gagal menulis -- jangan biarkan file
        # temp setengah jadi mengotori disk.
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass

        raise


def add_memory(user_input, response):
    memory = load_memory()

    memory.append({
        "user": user_input,
        "clay": response
    })

    save_memory(memory)


def get_recent_memory(limit=5):
    memory = load_memory()
    return memory[-limit:]


def clear_memory():
    save_memory([])
