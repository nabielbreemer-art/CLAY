"""
TOOL USE TESTING
Kalkulator aman, sandbox read_file, dan loop
tool-calling end-to-end di brain.py.
"""

import json
from unittest.mock import MagicMock

from src.tools import calculate, read_file, WORKSPACE_DIR
from src import brain


# =========================================
# CALCULATE
# =========================================

def test_calculate_basic_arithmetic():
    result = calculate("12 * (8 + 4)")
    assert result["success"] is True
    assert result["result"] == 144


def test_calculate_rejects_code_injection():
    result = calculate('__import__("os").system("echo hacked")')
    assert result["success"] is False


def test_calculate_handles_division_by_zero():
    result = calculate("10 / 0")
    assert result["success"] is False
    assert "error" in result


# =========================================
# READ FILE
# =========================================

def test_read_file_success(tmp_path, monkeypatch):
    monkeypatch.setattr("src.tools.WORKSPACE_DIR", str(tmp_path))

    sample = tmp_path / "note.txt"
    sample.write_text("halo dari file", encoding="utf-8")

    result = read_file("note.txt")

    assert result["success"] is True
    assert result["content"] == "halo dari file"


def test_read_file_blocks_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr("src.tools.WORKSPACE_DIR", str(tmp_path))

    result = read_file("../../../etc/passwd")

    assert result["success"] is False


def test_read_file_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr("src.tools.WORKSPACE_DIR", str(tmp_path))

    result = read_file("tidak_ada.txt")

    assert result["success"] is False


# =========================================
# TOOL-CALLING LOOP DI BRAIN.PY
# =========================================

def _make_tool_call_message(name, arguments):
    call = MagicMock()
    call.id = "call_1"
    call.function.name = name
    call.function.arguments = json.dumps(arguments)

    message = MagicMock()
    message.content = None
    message.tool_calls = [call]

    response = MagicMock()
    response.choices[0].message = message
    return response


def _make_final_message(text):
    message = MagicMock()
    message.content = text
    message.tool_calls = None

    response = MagicMock()
    response.choices[0].message = message
    return response


def test_brain_executes_calculate_tool_and_answers(isolated_data, monkeypatch):
    mock_client = MagicMock()
    monkeypatch.setattr(brain, "client", mock_client)

    mock_client.chat.completions.create.side_effect = [
        _make_tool_call_message("calculate", {"expression": "7 * 6"}),
        _make_final_message("Hasilnya 42."),
    ]

    response = brain.think("berapa 7 kali 6?")

    assert response == "Hasilnya 42."
    assert mock_client.chat.completions.create.call_count == 2


def test_brain_handles_unknown_tool_gracefully(isolated_data, monkeypatch):
    mock_client = MagicMock()
    monkeypatch.setattr(brain, "client", mock_client)

    mock_client.chat.completions.create.side_effect = [
        _make_tool_call_message("tool_yang_tidak_ada", {}),
        _make_final_message("Maaf, saya tidak bisa melakukan itu."),
    ]

    response = brain.think("lakukan sesuatu yang aneh")

    assert response == "Maaf, saya tidak bisa melakukan itu."


def test_brain_stops_after_max_tool_rounds(isolated_data, monkeypatch):
    mock_client = MagicMock()
    monkeypatch.setattr(brain, "client", mock_client)

    # Model terus-menerus minta tool -> harus berhenti,
    # bukan infinite loop.
    mock_client.chat.completions.create.return_value = (
        _make_tool_call_message("calculate", {"expression": "1+1"})
    )

    response = brain.think("test loop tool")

    assert "belum berhasil" in response.lower()
    assert mock_client.chat.completions.create.call_count == 4
