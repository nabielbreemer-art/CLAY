"""
Konfigurasi bersama untuk seluruh test CLAY (Phase 10).

Fixture `isolated_data` mengarahkan seluruh modul
penyimpanan (memory.py, memory_metadata.py,
profile_memory.py) ke file sementara di tmp_path,
supaya test TIDAK PERNAH menyentuh data produksi
di data/users/<user_id>/*.json.

Sejak perbaikan multi-tenant memory (setiap akun punya
memory sendiri -- lihat src/user_context.py), path file
tidak lagi berupa konstanta MEMORY_FILE/METADATA_FILE/
PROFILE_FILE per modul, melainkan dihitung lewat
src.user_context.get_user_data_path(). Jadi untuk
mengisolasi test, kita arahkan get_user_data_path itu
sendiri ke tmp_path, ditambah set_current_user() dengan
id user unik per test supaya test yang berjalan paralel
(atau berurutan tanpa dibersihkan) tidak saling bocor.
"""

import sys
import os
import uuid

sys.path.insert(
    0,
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

import pytest

from src import user_context


@pytest.fixture
def isolated_data(tmp_path, monkeypatch):
    """
    Mengarahkan seluruh path data user (memory, metadata,
    profile) ke direktori sementara yang unik per-test,
    lalu membersihkan cache internal memory_context
    (selected memory tracking) agar antar-test tidak
    saling bocor state.
    """

    memory_file = tmp_path / "memory.json"
    metadata_file = tmp_path / "memory_metadata.json"
    profile_file = tmp_path / "user_profile.json"

    file_map = {
        "memory.json": str(memory_file),
        "memory_metadata.json": str(metadata_file),
        "user_profile.json": str(profile_file),
    }

    def fake_get_user_data_path(filename):
        return file_map[filename]

    # Setiap test dapat user_id unik miliknya sendiri,
    # di atas path yang sudah kita arahkan ke tmp_path.
    monkeypatch.setattr(
        user_context, "get_user_data_path", fake_get_user_data_path
    )
    user_context.set_current_user(f"test-{uuid.uuid4().hex}")

    from src import memory_context
    memory_context.clear_selected_memory_tracking()

    yield {
        "memory_file": memory_file,
        "metadata_file": metadata_file,
        "profile_file": profile_file
    }

    memory_context.clear_selected_memory_tracking()
    user_context.clear_current_user()


@pytest.fixture
def seeded_memory(isolated_data):
    """
    Menyiapkan satu memory profile lengkap
    (value + metadata) siap pakai untuk test
    retrieval/adaptive/lifecycle.
    """

    from src.memory_lifecycle import create_memory

    create_memory(
        "programming_language",
        "Python",
        category="technology",
        confidence=0.95
    )

    return "programming_language"
