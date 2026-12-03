"""
PHASE 10.3 — RETRIEVAL TESTING
Relevant memory, irrelevant memory, ranking, context.
"""

from src.memory_lifecycle import create_memory
from src.memory_context import (
    build_memory_context,
    get_last_selected_memories,
)
from src.intelligent_retrieval import build_memory_candidates


def _seed_profile(isolated_data):
    create_memory(
        "name", "Budi",
        category="identity", confidence=0.99
    )
    create_memory(
        "programming_language", "Python",
        category="technology", confidence=0.95
    )
    create_memory(
        "project", "CLAY AI",
        category="project", confidence=0.9
    )


def test_relevant_query_returns_candidates(isolated_data):
    _seed_profile(isolated_data)

    candidates = build_memory_candidates(
        "bahasa pemrograman apa yang saya gunakan?"
    )

    assert len(candidates) >= 1
    keys = [c.get("key") for c in candidates]
    assert "programming_language" in keys


def test_irrelevant_query_returns_no_candidates(isolated_data):
    _seed_profile(isolated_data)

    candidates = build_memory_candidates(
        "bagaimana cara membuat kue coklat?"
    )

    # Query yang tidak menyentuh topik profile sama sekali
    # tidak boleh memaksa memory manapun jadi kandidat.
    assert candidates == []


def test_build_memory_context_returns_text_for_relevant_query(isolated_data):
    _seed_profile(isolated_data)

    context = build_memory_context(
        "siapa nama saya?"
    )

    assert context != ""
    assert "MEMORY RELEVAN" in context


def test_build_memory_context_empty_for_irrelevant_query(isolated_data):
    _seed_profile(isolated_data)

    context = build_memory_context(
        "berapa hasil 12 dikali 8?"
    )

    assert context == ""


def test_selected_memory_tracking_matches_context(isolated_data):
    _seed_profile(isolated_data)

    build_memory_context("siapa nama saya?")

    selected = get_last_selected_memories()

    assert len(selected) >= 1
    assert selected[0]["key"] == "name"
    assert selected[0]["decision"] == "USE"


def test_candidates_sorted_by_final_score_desc(isolated_data):
    _seed_profile(isolated_data)

    candidates = build_memory_candidates(
        "project saya apa dan bahasa pemrograman apa yang saya pakai?"
    )

    scores = [c.get("final_score", 0) for c in candidates]

    assert scores == sorted(scores, reverse=True)
