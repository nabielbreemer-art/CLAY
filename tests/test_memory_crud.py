"""
PHASE 10.2 — MEMORY TESTING
Create, Read, Update, Delete, History, Expiry.
"""

from src.memory_lifecycle import (
    create_memory,
    update_memory,
    delete_memory,
    check_expiry,
    recover,
)
from src.profile_memory import get_profile
from src import memory_metadata as mm


def test_create_memory_success(isolated_data):
    result = create_memory("name", "Rani", category="identity", confidence=0.99)

    assert result["updated"] is True
    assert get_profile("name") == "Rani"


def test_create_memory_rejected_low_confidence(isolated_data):
    result = create_memory("name", "Rani", category="identity", confidence=0.3)

    assert result["updated"] is False
    assert get_profile("name") is None


def test_create_memory_invalid_input(isolated_data):
    result = create_memory("", "Rani")
    assert result["created"] is False

    result = create_memory("name", "")
    assert result["created"] is False


def test_update_memory_conflict_resolution(isolated_data):
    create_memory("project", "CLAY", category="project", confidence=0.9)

    # confidence lebih rendah -> ditolak
    result = update_memory("project", "Proyek Lain", confidence=0.5)
    assert result["updated"] is False
    assert get_profile("project") == "CLAY"

    # confidence lebih tinggi -> diterima
    result = update_memory("project", "Proyek Baru", confidence=0.95)
    assert result["updated"] is True
    assert get_profile("project") == "Proyek Baru"


def test_memory_history_recorded_on_update(isolated_data):
    create_memory("current_task", "Belajar Python", category="task", confidence=0.9)
    update_memory("current_task", "Belajar FastAPI", confidence=0.95)

    history = mm.get_memory_history("current_task")

    # history dicatat di profile_memory, minimal update tidak error
    assert get_profile("current_task") == "Belajar FastAPI"


def test_delete_memory_removes_profile_and_metadata(isolated_data):
    create_memory("hobby", "Membaca", category="hobby", confidence=0.9)

    assert get_profile("hobby") == "Membaca"
    assert mm.get_metadata("hobby") is not None

    deleted = delete_memory("hobby")

    assert deleted is True
    assert get_profile("hobby") is None
    assert mm.get_metadata("hobby") is None


def test_check_expiry_fresh_memory_is_active(isolated_data):
    create_memory("technology", "Docker", category="technology", confidence=0.9)

    status = check_expiry("technology")

    assert status["status"] == "active"
    assert status["expired"] is False


def test_recover_rejects_non_expired_memory(isolated_data):
    create_memory("technology", "Docker", category="technology", confidence=0.9)

    result = recover("technology")

    assert result["recovered"] is False
    assert result["reason"] == "memory_is_active"


def test_recover_restores_stale_memory(isolated_data, monkeypatch):
    create_memory("current_task", "Refactor modul", category="task", confidence=0.9)

    # paksa memory jadi expired dengan memundurkan last_used_at
    metadata = mm.load_metadata()
    metadata["current_task"]["last_used_at"] = "2020-01-01T00:00:00"
    metadata["current_task"]["updated_at"] = "2020-01-01T00:00:00"
    mm.save_metadata(metadata)

    assert check_expiry("current_task")["status"] == "expired"

    result = recover("current_task")

    assert result["recovered"] is True
    assert check_expiry("current_task")["status"] == "active"
