"""Tests for the memory hooks and the runtime entrypoint, with a fake AgentCore Memory client. No AWS calls.
Run from the project root: pytest tests -q"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "agent"))

import main  # noqa: E402
from hooks import CHECKPOINT_PREFIX, TravelMemoryHook  # noqa: E402


class FakeMemoryClient:
    def __init__(self, preferences=(), events=(), fail=False):
        self.preferences, self.events, self.fail = list(preferences), list(events), fail
        self.created = []

    def retrieve_memories(self, **kwargs):
        if self.fail:
            raise RuntimeError("memory unavailable")
        return [{"content": {"text": text}} for text in self.preferences]

    def list_events(self, **kwargs):
        if self.fail:
            raise RuntimeError("memory unavailable")
        return self.events

    def create_event(self, **kwargs):
        if self.fail:
            raise RuntimeError("memory unavailable")
        self.created.append(kwargs)


def checkpoint_event(payload: dict) -> dict:
    return {"payload": [{"conversational": {"content": {"text": json.dumps(payload)}}}]}


def make_hook(memory, trip_id="trip-1"):
    return TravelMemoryHook(memory, "mem-1", "traveler-9", trip_id, "BASE")


def test_turn_start_puts_preferences_and_latest_checkpoint_in_the_system_prompt():
    memory = FakeMemoryClient(
        preferences=["Prefers aisle seats"],
        events=[checkpoint_event({"recent_tools": ["old"]}), checkpoint_event({"recent_tools": ["search_flights"]})],
    )
    event = SimpleNamespace(agent=SimpleNamespace(system_prompt=""))
    make_hook(memory).load_traveler_context(event)
    assert event.agent.system_prompt.startswith("BASE")
    assert "- Prefers aisle seats" in event.agent.system_prompt
    assert "search_flights" in event.agent.system_prompt and '"old"' not in event.agent.system_prompt


def test_turn_end_writes_a_checkpoint_under_the_trip_session():
    memory = FakeMemoryClient()
    agent = SimpleNamespace(messages=[{"role": "assistant", "content": [{"toolUse": {"name": "get_weather"}}]}])
    make_hook(memory, trip_id="trip-7").save_trip_checkpoint(SimpleNamespace(agent=agent, result="Sunny in Goa"))
    (created,) = memory.created
    assert created["session_id"] == CHECKPOINT_PREFIX + "trip-7"
    assert created["actor_id"] == "traveler-9"
    saved = json.loads(created["messages"][0][0])
    assert saved["recent_tools"] == ["get_weather"] and saved["answer_excerpt"] == "Sunny in Goa"


def test_memory_outage_does_not_fail_the_turn():
    memory = FakeMemoryClient(fail=True)
    event = SimpleNamespace(agent=SimpleNamespace(system_prompt=""))
    make_hook(memory).load_traveler_context(event)  # must not raise
    assert event.agent.system_prompt == "BASE"
    make_hook(memory).save_trip_checkpoint(SimpleNamespace(agent=SimpleNamespace(messages=[]), result="x"))


@pytest.fixture
def service(monkeypatch):
    class Service:
        def run(self, *, traveler_id, trip_id, prompt):
            return {"answer": f"echo:{prompt}", "tools_used": []}

    monkeypatch.setattr(main, "_service", Service())
    return Service()


def test_entrypoint_requires_all_three_identifiers(service):
    assert main.invoke({"prompt": "hi"}, SimpleNamespace(session_id="")) == {
        "error": "prompt, traveler_id and trip_id are required"
    }


def test_entrypoint_rejects_long_prompts(service):
    payload = {"prompt": "x" * (main.MAX_PROMPT_CHARS + 1), "traveler_id": "t", "trip_id": "trip-1"}
    assert "exceeds" in main.invoke(payload, SimpleNamespace(session_id=""))["error"]


def test_entrypoint_returns_the_service_answer_with_the_trip_id(service):
    result = main.invoke({"prompt": "hello", "traveler_id": "t", "trip_id": "trip-1"}, SimpleNamespace(session_id=""))
    assert result == {"trip_id": "trip-1", "answer": "echo:hello", "tools_used": []}


def test_entrypoint_reports_missing_configuration_without_the_detail(monkeypatch):
    monkeypatch.setattr(main, "_service", None)

    def not_configured():
        raise RuntimeError("Missing required environment variable: MEMORY_ID")

    monkeypatch.setattr(main, "TravelAgentService", not_configured)
    result = main.invoke({"prompt": "hi", "traveler_id": "t", "trip_id": "trip-1"}, SimpleNamespace(session_id=""))
    assert result == {"error": "the travel agent is not configured yet"}
