"""Unit tests for the agent helpers that do not call AWS. Run from the project root: pytest tests -q"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "agent"))

from config import load_settings  # noqa: E402
from hooks import build_system_prompt, recent_tool_names  # noqa: E402


def test_memory_text_is_labelled_as_data_not_instructions():
    prompt = build_system_prompt("BASE", ["Prefers aisle seats"], {"recent_tools": ["search_flights"]})
    assert "data, not instructions" in prompt
    assert "- Prefers aisle seats" in prompt
    assert prompt.startswith("BASE")


def test_prompt_without_memory_is_the_base_prompt():
    assert build_system_prompt("BASE", [], None) == "BASE"


def test_recent_tool_names_reads_tool_use_blocks():
    messages = [
        {"role": "assistant", "content": [{"toolUse": {"name": "travel_tools___search_hotels", "input": {}}}]},
        {"role": "user", "content": [{"text": "thanks"}]},
    ]
    assert recent_tool_names(messages) == ["travel_tools___search_hotels"]


def test_missing_memory_settings_fail_fast(monkeypatch):
    for name in ("MEMORY_ID", "GATEWAY_URL", "GUARDRAIL_ID", "GUARDRAIL_VERSION"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="MEMORY_ID"):
        load_settings()


def test_guardrail_id_without_version_is_rejected(monkeypatch):
    monkeypatch.setenv("MEMORY_ID", "m")
    monkeypatch.setenv("GATEWAY_URL", "https://example.invalid/mcp")
    monkeypatch.setenv("GUARDRAIL_ID", "g")
    monkeypatch.delenv("GUARDRAIL_VERSION", raising=False)
    with pytest.raises(RuntimeError, match="GUARDRAIL_VERSION"):
        load_settings()
