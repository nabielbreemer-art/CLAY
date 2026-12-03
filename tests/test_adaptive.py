"""
PHASE 10.4 — ADAPTIVE TESTING
Reinforcement, importance learning, confidence
learning, decay over multiple cycles.
"""

from src.memory_lifecycle import create_memory, reinforce, decay
from src.importance_learning import learn_importance_with_classification
from src import memory_metadata as mm


def test_reinforcement_strengthens_over_multiple_uses(isolated_data):
    create_memory("current_learning", "Machine Learning", category="learning", confidence=0.9)

    strengths = []

    for _ in range(5):
        mm.reinforce_memory("current_learning", relevance=1.0)
        strengths.append(mm.get_reinforcement_strength("current_learning"))

    # kekuatan reinforcement tidak boleh menurun seiring pemakaian
    assert strengths == sorted(strengths)

    # reinforcement_count harus terus bertambah tiap dipanggil
    data = mm.get_metadata("current_learning")
    assert data["reinforcement_count"] == 5


def test_importance_learning_increases_with_high_relevance(isolated_data):
    create_memory("goal", "Menguasai AI Engineering", category="goal", confidence=0.9)

    before = mm.get_memory_importance("goal")

    for _ in range(3):
        learn_importance_with_classification("goal", relevance=0.95)

    after = mm.get_memory_importance("goal")

    assert after > before


def test_importance_learning_decreases_with_low_relevance(isolated_data):
    create_memory("goal", "Menguasai AI Engineering", category="goal", confidence=0.9)

    # bangun dulu importance yang cukup tinggi
    for _ in range(3):
        learn_importance_with_classification("goal", relevance=0.9)

    before = mm.get_memory_importance("goal")

    for _ in range(3):
        learn_importance_with_classification("goal", relevance=0.05)

    after = mm.get_memory_importance("goal")

    assert after < before


def test_adaptive_confidence_reflects_usage_history(isolated_data):
    create_memory("technology", "Docker", category="technology", confidence=0.9)

    before = mm.calculate_adaptive_confidence("technology")

    for _ in range(5):
        mm.record_memory_usage("technology")
        mm.reinforce_memory("technology", relevance=1.0)

    after = mm.calculate_adaptive_confidence("technology")

    assert after >= before


def test_decay_reduces_over_simulated_time(isolated_data, monkeypatch):
    create_memory("current_task", "Menulis dokumentasi", category="task", confidence=0.9)

    fresh_decay = decay("current_task")
    assert fresh_decay == 1.0

    # mundurkan waktu pemakaian terakhir jauh ke belakang
    metadata = mm.load_metadata()
    metadata["current_task"]["last_used_at"] = "2020-01-01T00:00:00"
    mm.save_metadata(metadata)

    old_decay = decay("current_task")

    assert old_decay < fresh_decay


def test_reinforce_lifecycle_combines_reinforcement_and_importance(isolated_data):
    create_memory("hobby", "Fotografi", category="hobby", confidence=0.9)

    result = reinforce("hobby", relevance=0.9)

    assert result is not None
    assert "reinforcement" in result
    assert "importance" in result
    assert result["importance"]["learned_importance"] is not None
