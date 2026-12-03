"""
PHASE 10.1 — UNIT TESTING
Metadata, scoring, confidence, importance.
"""

from src import memory_metadata as mm


def test_set_and_get_metadata(isolated_data):
    mm.set_metadata("current_task", category="task", confidence=0.9)

    data = mm.get_metadata("current_task")

    assert data is not None
    assert data["category"] == "task"
    assert data["confidence"] == 0.9
    assert data["learned_importance"] is None


def test_priority_mapping(isolated_data):
    mm.set_metadata("name", category="identity", confidence=1.0)
    data = mm.get_metadata("name")

    # identity harus punya priority tertinggi
    assert data["priority"] == 100


def test_confidence_bounds(isolated_data):
    mm.set_metadata("goal", category="goal", confidence=5.0)
    data = mm.get_metadata("goal")

    # confidence harus di-clamp ke maksimum 1.0
    assert data["confidence"] == 1.0


def test_record_memory_usage_increments_use_count(isolated_data):
    mm.set_metadata("project", category="project", confidence=0.9)

    mm.record_memory_usage("project")
    mm.record_memory_usage("project")

    data = mm.get_metadata("project")

    assert data["use_count"] == 2
    assert data["last_used_at"] is not None


def test_reinforce_memory_increases_strength(isolated_data):
    mm.set_metadata("hobby", category="hobby", confidence=0.9)

    before = mm.get_reinforcement_strength("hobby")

    mm.reinforce_memory("hobby", relevance=1.0)

    after = mm.get_reinforcement_strength("hobby")

    assert after >= before
    data = mm.get_metadata("hobby")
    assert data["reinforcement_count"] == 1


def test_learned_importance_default_falls_back_to_priority(isolated_data):
    mm.set_metadata("technology", category="technology", confidence=0.9)

    importance = mm.get_memory_importance("technology")
    priority = mm.get_priority("technology")

    # sebelum pernah dipelajari -> fallback ke priority
    assert importance == priority


def test_update_learned_importance_writes_and_bounds(isolated_data):
    mm.set_metadata("goal", category="goal", confidence=0.9)

    result = mm.update_learned_importance("goal", 500)  # di luar batas
    assert result == 100.0

    result = mm.update_learned_importance("goal", -50)  # di luar batas
    assert result == 0.0

    history = mm.get_importance_history("goal")
    assert len(history) == 2


def test_consolidate_memory_returns_valid_state(isolated_data):
    mm.set_metadata("project", category="project", confidence=0.9)

    for _ in range(5):
        mm.reinforce_memory("project", relevance=1.0)
        mm.record_memory_usage("project")

    result = mm.consolidate_memory("project")

    assert result["consolidation"] in ("weak", "medium", "strong")
    assert 0.0 <= result["consolidation_score"] <= 1.0


def test_memory_decay_starts_at_full_strength(isolated_data):
    mm.set_metadata("task", category="task", confidence=0.9)

    # belum pernah dipakai -> decay penuh (1.0)
    assert mm.get_memory_decay("task") == 1.0


def test_related_memories_co_occurrence(isolated_data):
    mm.set_metadata("project", category="project", confidence=0.9)
    mm.set_metadata("programming_language", category="technology", confidence=0.9)

    mm.record_memory_relationship("project", "programming_language")
    mm.record_memory_relationship("project", "programming_language")

    related = mm.get_related_memories("project")

    assert len(related) == 1
    assert related[0]["key"] == "programming_language"
    assert related[0]["strength"] == 2


def test_delete_metadata(isolated_data):
    mm.set_metadata("hobby", category="hobby", confidence=0.9)
    assert mm.get_metadata("hobby") is not None

    mm.delete_metadata("hobby")
    assert mm.get_metadata("hobby") is None
