"""
PHASE 10.5 -- INTEGRATION & END-TO-END TESTING
Memory -> Retrieval -> Context -> Brain (Groq mocked).
"""

from unittest.mock import MagicMock

from src.memory_lifecycle import create_memory
from src import memory_metadata as mm
from src import brain


def _mock_groq_response(text):
    response = MagicMock()
    response.choices[0].message.content = text
    # Penting: MagicMock() otomatis membuat atribut baru
    # (termasuk .tool_calls) sebagai MagicMock yang truthy.
    # Harus di-set eksplisit None supaya brain.py tahu ini
    # bukan tool call, melainkan jawaban akhir.
    response.choices[0].message.tool_calls = None
    return response


def _mock_client(monkeypatch):
    mock_client = MagicMock()
    monkeypatch.setattr(brain, "client", mock_client)
    return mock_client


def test_full_pipeline_uses_relevant_memory_in_response(isolated_data, monkeypatch):
    """
    Integrasi penuh: memory dibuat -> retrieval
    menemukannya -> context terbentuk -> brain
    memanggil Groq (mocked) -> respons tersimpan
    -> post-response learning berjalan.
    """

    create_memory("name", "Nael", category="identity", confidence=0.99)

    mock_client = _mock_client(monkeypatch)
    mock_client.chat.completions.create.return_value = (
        _mock_groq_response("Nama kamu adalah Nael.")
    )

    response = brain.think("siapa nama saya?")

    assert "Nael" in response

    # 8.9: percakapan tersimpan
    from src.memory import get_recent_memory
    recent = get_recent_memory(1)
    assert recent[0]["user"] == "siapa nama saya?"
    assert recent[0]["clay"] == response

    # 8.10 / 5.1 / 5.6: reinforcement & importance learning berjalan
    data = mm.get_metadata("name")
    assert data["use_count"] >= 1
    # Jalur profile_responder (rule-based) kini
    # ikut menjalankan reinforcement (lihat fix
    # di src/profile_responder.py).
    assert data["reinforcement_count"] >= 1


def test_pipeline_handles_no_relevant_memory_gracefully(isolated_data, monkeypatch):
    """
    Query tanpa memory relevan tetap harus
    menghasilkan respons dari Groq tanpa error,
    dan tidak memaksa reinforcement pada memory
    manapun.
    """

    create_memory("name", "Nael", category="identity", confidence=0.99)

    mock_client = _mock_client(monkeypatch)
    mock_client.chat.completions.create.return_value = (
        _mock_groq_response("Machine learning adalah cabang AI.")
    )

    response = brain.think("apa itu machine learning?")

    assert response == "Machine learning adalah cabang AI."

    data = mm.get_metadata("name")
    assert data["use_count"] == 0


def test_pipeline_survives_groq_rate_limit(isolated_data, monkeypatch):
    """
    9.7: Rate limit dari Groq tidak boleh
    membuat CLAY crash -- harus tetap
    mengembalikan pesan yang jelas.
    """

    from groq import RateLimitError

    mock_client = _mock_client(monkeypatch)

    fake_response = MagicMock()
    fake_response.status_code = 429

    mock_client.chat.completions.create.side_effect = RateLimitError(
        message="rate limited",
        response=fake_response,
        body=None
    )

    response = brain.think("halo, apa kabar?")

    assert "batas penggunaan" in response.lower()

    from src.memory import get_recent_memory
    recent = get_recent_memory(1)
    assert recent[0]["clay"] == response


def test_pipeline_survives_groq_authentication_error(isolated_data, monkeypatch):
    """
    9.8: API key tidak valid harus memberi
    pesan yang jelas, bukan crash.
    """

    from groq import AuthenticationError

    mock_client = _mock_client(monkeypatch)

    fake_response = MagicMock()
    fake_response.status_code = 401

    mock_client.chat.completions.create.side_effect = AuthenticationError(
        message="invalid api key",
        response=fake_response,
        body=None
    )

    response = brain.think("halo, apa kabar?")

    assert "tidak valid" in response.lower() or "kedaluwarsa" in response.lower()


def test_pipeline_rejects_empty_input(isolated_data, monkeypatch):
    _mock_client(monkeypatch)

    response = brain.think("   ")

    assert "Silakan masukkan" in response


def test_conflict_and_relationship_learning_across_turns(isolated_data, monkeypatch):
    """
    Skenario dua memory yang sering dipakai
    bersamaan dalam satu jawaban harus tercatat
    sebagai relationship (6.4).
    """

    create_memory("name", "Nael", category="identity", confidence=0.99)
    create_memory(
        "programming_language", "Python",
        category="technology", confidence=0.95
    )

    # Memory non-identity baru butuh "trust" (reinforcement/
    # usage history) sebelum decision engine benar-benar
    # mengeluarkannya sebagai USE (lihat BASE_THRESHOLDS di
    # memory_decision.py) -- ini karakteristik adaptif yang
    # memang disengaja, bukan bug. Untuk mensimulasikan
    # memory yang sudah "dipercaya", kita bangun dulu
    # riwayat pemakaian & importance-nya.
    from src.importance_learning import learn_importance_with_classification

    for _ in range(20):
        mm.reinforce_memory("programming_language", relevance=1.0)
        mm.record_memory_usage("programming_language")
        learn_importance_with_classification("programming_language", 0.95)

    mock_client = _mock_client(monkeypatch)
    mock_client.chat.completions.create.return_value = (
        _mock_groq_response("Nama kamu Nael dan kamu memakai Python.")
    )

    brain.think(
        "halo, ingatkan aku siapa namaku dan bahasa pemrograman favoritku"
    )

    related = mm.get_related_memories("name")
    related_keys = [item["key"] for item in related]

    assert "programming_language" in related_keys
