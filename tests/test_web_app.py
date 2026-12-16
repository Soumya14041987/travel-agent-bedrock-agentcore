"""Unit tests for the browser app API (web/app.py). No AWS calls: the runtime client is a stub,
and the booking test only covers refusals that happen before DynamoDB is touched.

Run from the project root: app/agent/.venv/bin/python -m pytest tests -q
"""

import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))
sys.path.insert(0, str(ROOT / "lambda" / "travel_tools"))
import app as web  # noqa: E402

KEY = "test-access-key-123"
TRIP = "trip-" + "a" * 32


class StubRuntime:
    def __init__(self, answer=None, fail=False):
        self.calls = []
        self.answer = answer if answer is not None else {"answer": "ok", "tools_used": []}
        self.fail = fail

    def invoke_agent_runtime(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("boom")
        return {"response": io.BytesIO(json.dumps(self.answer).encode())}


@pytest.fixture
def stub(monkeypatch):
    runtime = StubRuntime()
    monkeypatch.setattr(web, "_runtime", runtime)
    monkeypatch.setenv("ACCESS_KEY", KEY)
    monkeypatch.setenv("RUNTIME_ARN", "arn:aws:bedrock-agentcore:us-east-1:1:runtime/x")
    return runtime


def call(method, path, body=None, key=KEY):
    headers = {"x-access-key": key} if key is not None else {}
    event = {
        "requestContext": {"http": {"method": method}},
        "rawPath": path,
        "headers": headers,
        "body": body if isinstance(body, str) or body is None else json.dumps(body),
    }
    return web.lambda_handler(event, None)


def post(path, body, key=KEY):
    return call("POST", path, body, key)


GOOD = {"prompt": "Find flights from Delhi to Goa", "traveler_id": "t-1", "trip_id": TRIP}


def test_page_is_served_at_root():
    res = call("GET", "/", key=None)
    assert res["statusCode"] == 200
    assert "text/html" in res["headers"]["content-type"]


def test_catalog_is_public_and_lists_hotels_and_airports():
    res = call("GET", "/api/catalog", key=None)
    data = json.loads(res["body"])
    assert res["statusCode"] == 200
    assert {"DEL", "GOI"} <= {a["code"] for a in data["airports"]}
    assert data["hotels"] and data["booking_cap_inr"] == 25000


def test_flight_search_returns_offers_without_llm(monkeypatch):
    monkeypatch.setenv("ACCESS_KEY", KEY)
    res = post("/api/search/flights", {"origin": "DEL", "destination": "GOI", "depart_date": "2030-01-15", "passengers": 2})
    data = json.loads(res["body"])
    assert res["statusCode"] == 200
    assert len(data["offers"]) == 3


def test_search_and_quote_are_public_but_booking_needs_key(monkeypatch):
    monkeypatch.setenv("ACCESS_KEY", KEY)
    search = {"origin": "DEL", "destination": "GOI", "depart_date": "2030-01-15"}
    assert post("/api/search/flights", search, key=None)["statusCode"] == 200
    assert post("/api/quote", {"hotel_id": "HTL-GOA-02", "check_in": "2030-03-01", "check_out": "2030-03-03", "guests": 2}, key=None)["statusCode"] == 200
    book = {"hotel_id": "HTL-MUM-01", "check_in": "2030-02-01", "check_out": "2030-02-04", "guests": 2, "amount_inr": 36000, "idempotency_key": "cap-test-0002"}
    assert post("/api/book", book, key=None)["statusCode"] == 401


def test_tool_validation_error_is_a_400(monkeypatch):
    monkeypatch.setenv("ACCESS_KEY", KEY)
    res = post("/api/search/flights", {"origin": "XXX", "destination": "GOI", "depart_date": "2030-01-15"})
    assert res["statusCode"] == 400
    assert "must be one of" in json.loads(res["body"])["error"]


def test_over_cap_booking_is_refused_before_any_write(monkeypatch):
    monkeypatch.setenv("ACCESS_KEY", KEY)
    body = {"hotel_id": "HTL-MUM-01", "check_in": "2030-02-01", "check_out": "2030-02-04",
            "guests": 2, "amount_inr": 36000, "idempotency_key": "cap-test-0001"}
    res = post("/api/book", body)
    assert res["statusCode"] == 400
    assert "limit" in json.loads(res["body"])["error"]


def test_wrong_or_missing_key_is_refused_for_chat(stub):
    assert post("/api/chat", GOOD, key="wrong")["statusCode"] == 401
    assert post("/api/chat", GOOD, key=None)["statusCode"] == 401
    assert stub.calls == []


def test_valid_chat_calls_runtime_with_trip_as_session(stub):
    res = post("/api/chat", GOOD)
    assert res["statusCode"] == 200
    call_args = stub.calls[0]
    assert call_args["runtimeSessionId"] == TRIP
    assert json.loads(call_args["payload"]) == GOOD


def test_short_trip_id_is_rejected(stub):
    assert post("/api/chat", {**GOOD, "trip_id": "trip-short"})["statusCode"] == 400
    assert stub.calls == []


def test_long_prompt_is_rejected(stub):
    assert post("/api/chat", {**GOOD, "prompt": "x" * 2001})["statusCode"] == 400


def test_runtime_failure_hides_aws_details(monkeypatch):
    monkeypatch.setattr(web, "_runtime", StubRuntime(fail=True))
    monkeypatch.setenv("ACCESS_KEY", KEY)
    monkeypatch.setenv("RUNTIME_ARN", "arn")
    res = post("/api/chat", GOOD)
    assert res["statusCode"] == 502
    assert "boom" not in res["body"]


def test_bad_json_is_rejected(stub):
    assert post("/api/chat", "{not json")["statusCode"] == 400
