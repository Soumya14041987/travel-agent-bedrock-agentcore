"""Browser app and API for the Travel Agent.

One Lambda behind a Lambda Function URL:
- GET  /                      serves the app page (index.html)
- GET  /api/catalog           airports, cities and hotels (no key needed, public catalogue)
- POST /api/search/flights    flight search (structured, no LLM)
- POST /api/search/hotels     hotel search (structured, no LLM)
- POST /api/quote             exact hotel quote
- POST /api/book              hotel booking (idempotent; the Lambda enforces the booking cap)
- POST /api/chat              chat with the AgentCore Runtime agent

Routes that read the catalogue (search, quote) and /api/catalog are public.
Booking and chat need the x-access-key header.
Environment variables:
- RUNTIME_ARN: AgentCore Runtime for chat
- ACCESS_KEY:  shared key the browser sends
- IDEMPOTENCY_TABLE, BOOKING_HARD_CAP_INR, SEARCH_CACHE_TTL_SECONDS: used by the travel tools
"""

import hmac
import json
import os
from pathlib import Path

import boto3

import lambda_function as tools  # same travel tools that the Gateway calls; bundled next to this file

MAX_PROMPT_CHARS = 2000
MIN_TRIP_ID_CHARS = 33  # AgentCore session IDs must be at least 33 characters
INDEX_HTML = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
)

_runtime = None


def _runtime_client():
    global _runtime
    if _runtime is None:
        _runtime = boto3.client("bedrock-agentcore", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    return _runtime


def _response(status: int, body: str, content_type: str = "application/json") -> dict:
    return {
        "statusCode": status,
        "headers": {
            "content-type": content_type,
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
            "content-security-policy": CSP,
        },
        "body": body,
    }


def _json(status: int, data: dict) -> dict:
    return _response(status, json.dumps(data, default=str))


def _authorized(headers: dict) -> bool:
    expected = os.environ.get("ACCESS_KEY", "")
    given = headers.get("x-access-key", "")
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def _catalog() -> dict:
    return {
        "airports": [{"code": c, "city": city} for c, city in tools.AIRPORTS.items()],
        "cities": list(tools.CITIES),
        "hotels": [{"hotel_id": hid, **h} for hid, h in tools.HOTELS.items()],
        "airlines": list(tools.AIRLINE_FARE_INR),
        "booking_cap_inr": tools.BOOKING_HARD_CAP_INR,
    }


# Structured tool calls: each maps a request body straight onto a travel tool.
TOOL_ROUTES = {
    "/api/search/flights": "search_flights",
    "/api/search/hotels": "search_hotels",
    "/api/quote": "get_hotel_quote",
    "/api/book": "book_hotel",
}


# Read-only routes need no key: they only read mock catalogue data. Booking and chat keep the key.
PUBLIC_ROUTES = {"/api/search/flights", "/api/search/hotels", "/api/quote"}


def _tool(name: str, body: dict) -> dict:
    try:
        result = tools.TOOLS[name](body)
    except tools.ToolError as exc:
        return _json(400, {"error": str(exc)})
    except Exception:  # keep AWS details out of the browser; CloudWatch has them
        print(f"tool {name} failed")
        return _json(502, {"error": "The booking service is unavailable right now. Please try again."})
    return _json(200, result)


def _chat(body: dict) -> dict:
    prompt = str(body.get("prompt", "")).strip()
    traveler_id = str(body.get("traveler_id", "")).strip()
    trip_id = str(body.get("trip_id", "")).strip()
    if not prompt or not traveler_id or not trip_id:
        return _json(400, {"error": "prompt, traveler_id and trip_id are required"})
    if len(prompt) > MAX_PROMPT_CHARS:
        return _json(400, {"error": f"prompt exceeds {MAX_PROMPT_CHARS} characters"})
    if len(trip_id) < MIN_TRIP_ID_CHARS:
        return _json(400, {"error": f"trip_id must be at least {MIN_TRIP_ID_CHARS} characters"})

    payload = json.dumps({"prompt": prompt, "traveler_id": traveler_id, "trip_id": trip_id}).encode()
    try:
        result = _runtime_client().invoke_agent_runtime(
            agentRuntimeArn=os.environ["RUNTIME_ARN"],
            runtimeSessionId=trip_id,
            payload=payload,
            contentType="application/json",
            accept="application/json",
        )
        data = json.loads(result["response"].read() or b"{}")
    except Exception:
        print("runtime invocation failed")
        return _json(502, {"error": "The travel assistant is unavailable right now. Please try again."})
    return _json(200, data)


def lambda_handler(event, context):
    http = (event.get("requestContext") or {}).get("http", {})
    method = http.get("method", "GET")
    path = event.get("rawPath", "/")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}

    if method == "GET" and path in ("/", "/index.html"):
        return _response(200, INDEX_HTML, "text/html; charset=utf-8")
    if method == "GET" and path == "/api/catalog":
        return _json(200, _catalog())

    if method == "POST" and (path == "/api/chat" or path in TOOL_ROUTES):
        if path not in PUBLIC_ROUTES and not _authorized(headers):
            return _json(401, {"error": "Access key missing or wrong."})
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "Body must be JSON."})
        if not isinstance(body, dict):
            return _json(400, {"error": "Body must be a JSON object."})
        if path == "/api/chat":
            return _chat(body)
        return _tool(TOOL_ROUTES[path], body)

    return _json(404, {"error": "Not found."})
