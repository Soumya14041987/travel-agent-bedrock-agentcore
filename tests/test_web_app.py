"""Unit tests for the browser app API (web/app.py). No AWS calls: the runtime client is a stub,
the Cognito token check is replaced by a stub, and the booking test only covers refusals before DynamoDB.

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

REAL_VERIFY = web._verified_user  # keep the real function; the autouse fixture replaces it

TRIP = "trip-" + "a" * 32
SIGNED_IN = {"authorization": "Bearer good-token"}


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


@pytest.fixture(autouse=True)
def fake_cognito(monkeypatch):
    """Only the token 'good-token' verifies, as the user with sub 'user-sub-123'."""
    def verify(headers):
        return "user-sub-123" if headers.get("authorization") == "Bearer good-token" else None
    monkeypatch.setattr(web, "_verified_user", verify)


@pytest.fixture
def stub(monkeypatch):
    runtime = StubRuntime()
    monkeypatch.setattr(web, "_runtime", runtime)
    monkeypatch.setenv("RUNTIME_ARN", "arn:aws:bedrock-agentcore:us-east-1:1:runtime/x")
    return runtime


def call(method, path, body=None, headers=None):
    event = {
        "requestContext": {"http": {"method": method}},
        "rawPath": path,
        "headers": headers or {},
        "body": body if isinstance(body, str) or body is None else json.dumps(body),
    }
    return web.lambda_handler(event, None)


def post(path, body, headers=SIGNED_IN):
    return call("POST", path, body, headers)


GOOD = {"prompt": "Find flights from Delhi to Goa", "trip_id": TRIP}
SEARCH = {"origin": "DEL", "destination": "GOI", "depart_date": "2030-01-15", "passengers": 2}


def test_page_is_served_with_cognito_settings_filled_in(monkeypatch):
    monkeypatch.setattr(web, "POOL_ID", "eu-test_pool")
    monkeypatch.setattr(web, "CLIENT_ID", "client123")
    monkeypatch.setattr(web, "COGNITO_DOMAIN", "travel-agent-test")
    res = call("GET", "/")
    assert res["statusCode"] == 200
    assert "text/html" in res["headers"]["content-type"]
    assert "/*__APP_CONFIG__*/null" not in res["body"]
    assert "client123" in res["body"]


def test_catalog_is_public():
    res = call("GET", "/api/catalog")
    data = json.loads(res["body"])
    assert res["statusCode"] == 200
    assert {"DEL", "GOI"} <= {a["code"] for a in data["airports"]}
    assert data["booking_cap_inr"] == 25000


@pytest.mark.parametrize("path,body", [
    ("/api/search/flights", SEARCH),
    ("/api/quote", {"hotel_id": "HTL-GOA-02", "check_in": "2030-03-01", "check_out": "2030-03-03", "guests": 2}),
    ("/api/book", {"hotel_id": "HTL-GOA-02", "check_in": "2030-03-01", "check_out": "2030-03-03", "guests": 2,
                   "amount_inr": 12400, "idempotency_key": "probe-key-0001"}),
    ("/api/chat", GOOD),
])
def test_every_post_route_needs_a_signed_in_user(stub, path, body):
    assert post(path, body, headers={})["statusCode"] == 401
    assert post(path, body, headers={"authorization": "Bearer forged"})["statusCode"] == 401
    assert stub.calls == []


def test_signed_in_search_returns_offers():
    res = post("/api/search/flights", SEARCH)
    assert res["statusCode"] == 200
    assert len(json.loads(res["body"])["offers"]) == 3


def test_tool_validation_error_is_a_400():
    res = post("/api/search/flights", {"origin": "XXX", "destination": "GOI", "depart_date": "2030-01-15"})
    assert res["statusCode"] == 400
    assert "must be one of" in json.loads(res["body"])["error"]


def test_over_cap_booking_is_refused_before_any_write():
    body = {"hotel_id": "HTL-MUM-01", "check_in": "2030-02-01", "check_out": "2030-02-04",
            "guests": 2, "amount_inr": 36000, "idempotency_key": "cap-test-0001"}
    res = post("/api/book", body)
    assert res["statusCode"] == 400
    assert "limit" in json.loads(res["body"])["error"]


def test_chat_uses_the_token_subject_as_traveler_not_the_body(stub):
    res = post("/api/chat", {**GOOD, "traveler_id": "someone-else"})
    assert res["statusCode"] == 200
    payload = json.loads(stub.calls[0]["payload"])
    assert payload["traveler_id"] == "user-sub-123"
    assert stub.calls[0]["runtimeSessionId"] == TRIP


def test_short_trip_id_is_rejected(stub):
    assert post("/api/chat", {**GOOD, "trip_id": "trip-short"})["statusCode"] == 400
    assert stub.calls == []


def test_long_prompt_is_rejected(stub):
    assert post("/api/chat", {**GOOD, "prompt": "x" * 2001})["statusCode"] == 400


def test_runtime_failure_hides_aws_details(monkeypatch):
    monkeypatch.setattr(web, "_runtime", StubRuntime(fail=True))
    monkeypatch.setenv("RUNTIME_ARN", "arn")
    res = post("/api/chat", GOOD)
    assert res["statusCode"] == 502
    assert "boom" not in res["body"]


def test_bad_json_is_rejected(stub):
    assert post("/api/chat", "{not json")["statusCode"] == 400


def test_runtime_error_code_is_not_shown_to_the_browser(monkeypatch):
    monkeypatch.setattr(web, "_runtime", StubRuntime(answer={"answer": "busy", "tools_used": [], "error": "ThrottlingException"}))
    monkeypatch.setenv("RUNTIME_ARN", "arn")
    res = post("/api/chat", GOOD)
    data = json.loads(res["body"])
    assert res["statusCode"] == 200 and data["answer"] == "busy"
    assert "error" not in data and "ThrottlingException" not in res["body"]


def test_page_csp_allows_only_the_hashed_inline_scripts():
    import base64
    import hashlib
    import re

    res = call("GET", "/")
    csp = res["headers"]["content-security-policy"]
    script_src = re.search(r"script-src ([^;]+);", csp).group(1)
    assert "unsafe-inline" not in script_src and "'self'" not in script_src
    scripts = re.findall(r"<script>(.*?)</script>", res["body"], re.S)
    assert len(scripts) == 2
    for body in scripts:
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in script_src


# ---- real token verification, with a local RSA key standing in for Cognito's JWKS ----
import time  # noqa: E402

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402


class _LocalJwks:
    def __init__(self, public_key):
        self._key = public_key

    def get_signing_key_from_jwt(self, token):
        class K:
            key = self._key
        return K


@pytest.fixture
def real_verifier(monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(web, "_verified_user", REAL_VERIFY)
    monkeypatch.setattr(web, "_jwks", _LocalJwks(private.public_key()))
    monkeypatch.setattr(web, "POOL_ID", "us-east-1_TEST")
    monkeypatch.setattr(web, "CLIENT_ID", "client123")
    monkeypatch.setattr(web, "COGNITO_REGION", "us-east-1")
    monkeypatch.setattr(web, "ISSUER", "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_TEST")
    return private


def _token(private, **overrides):
    now = int(time.time())
    claims = {"sub": "user-sub-123", "iss": web.ISSUER, "aud": "client123", "token_use": "id",
              "iat": now, "exp": now + 3600, "email": "traveller@example.com"}
    claims.update(overrides)
    return jwt.encode(claims, private, algorithm="RS256")


def test_valid_id_token_is_accepted(real_verifier):
    assert web._verified_user({"authorization": "Bearer " + _token(real_verifier)}) == "user-sub-123"


def test_expired_token_is_rejected(real_verifier):
    assert web._verified_user({"authorization": "Bearer " + _token(real_verifier, exp=int(time.time()) - 60)}) is None


def test_token_for_another_app_is_rejected(real_verifier):
    assert web._verified_user({"authorization": "Bearer " + _token(real_verifier, aud="other-app")}) is None


def test_token_from_another_issuer_is_rejected(real_verifier):
    assert web._verified_user({"authorization": "Bearer " + _token(real_verifier, iss="https://evil.example")}) is None


def test_access_token_is_not_accepted_for_the_api(real_verifier):
    assert web._verified_user({"authorization": "Bearer " + _token(real_verifier, token_use="access")}) is None


def test_token_signed_with_another_key_is_rejected(real_verifier):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert web._verified_user({"authorization": "Bearer " + _token(other)}) is None


# ---- per-user booking keys and DELETE /api/me, with DynamoDB on moto and a fake AgentCore Memory client ----
import boto3 as _boto3  # noqa: E402
from moto import mock_aws  # noqa: E402

BOOK = {"hotel_id": "HTL-GOA-02", "check_in": "2030-03-01", "check_out": "2030-03-03", "guests": 2,
        "amount_inr": 12400, "idempotency_key": "web-key-00001"}


@pytest.fixture
def aws_tables(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("MEMORY_ID", "mem-test")
    monkeypatch.setattr(web.tools, "IDEMPOTENCY_TABLE", "travel-booking-idempotency")
    with mock_aws():
        resource = _boto3.resource("dynamodb", region_name="us-east-1")
        resource.create_table(
            TableName="travel-booking-idempotency",
            KeySchema=[{"AttributeName": "idempotency_key", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "idempotency_key", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        monkeypatch.setattr(web.tools, "_table", None)
        yield resource.Table("travel-booking-idempotency")


class FakeMemory:
    """Two pages of sessions, one event each, and one fact record. Enough to test pagination and deletion."""

    def __init__(self):
        self.deleted_events, self.deleted_records = [], []

    def list_sessions(self, **kwargs):
        if "nextToken" not in kwargs:
            return {"sessionSummaries": [{"sessionId": "trip-a"}], "nextToken": "page2"}
        return {"sessionSummaries": [{"sessionId": "checkpoint-trip-a"}]}

    def list_events(self, sessionId, **kwargs):
        return {"events": [{"eventId": sessionId + "-e1"}]}

    def delete_event(self, **kwargs):
        self.deleted_events.append(kwargs)

    def list_memory_records(self, namespace, **kwargs):
        if namespace.endswith("/facts"):
            return {"memoryRecordSummaries": [{"memoryRecordId": "rec-1"}]}
        return {"memoryRecordSummaries": []}

    def delete_memory_record(self, **kwargs):
        self.deleted_records.append(kwargs)


def test_booking_key_is_scoped_to_the_signed_in_user(aws_tables):
    assert post("/api/book", BOOK)["statusCode"] == 200
    item = aws_tables.get_item(Key={"idempotency_key": "user-sub-123#web-key-00001"})["Item"]
    assert item["booking"]["owner"] == "user-sub-123"


def test_delete_me_requires_sign_in(aws_tables):
    assert call("DELETE", "/api/me", headers={})["statusCode"] == 401


def test_delete_me_erases_this_users_memory_and_bookings(aws_tables, monkeypatch):
    fake = FakeMemory()
    monkeypatch.setattr(web, "_runtime", fake)
    post("/api/book", BOOK)
    res = call("DELETE", "/api/me", headers=SIGNED_IN)
    assert res["statusCode"] == 200
    assert json.loads(res["body"])["deleted"] == {"memory_events": 2, "memory_records": 1, "bookings": 1}
    assert [e["sessionId"] for e in fake.deleted_events] == ["trip-a", "checkpoint-trip-a"]
    assert fake.deleted_records == [{"memoryId": "mem-test", "memoryRecordId": "rec-1"}]
    assert aws_tables.scan()["Count"] == 0
