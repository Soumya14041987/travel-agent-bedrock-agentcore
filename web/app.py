"""Browser app and API for the Travel Agent.

One Lambda behind a Lambda Function URL:
- GET  /                      serves the app page (index.html) with the Cognito settings filled in
- GET  /api/catalog           airports, cities, hotels, airlines, booking cap (public catalogue)
- POST /api/search/flights    flight search (structured, no LLM)
- POST /api/search/hotels     hotel search (structured, no LLM)
- POST /api/quote             exact hotel quote
- POST /api/book              hotel booking (idempotent; the Lambda enforces the booking cap)
- POST /api/chat              chat with the AgentCore Runtime agent
- DELETE /api/me              erase this user's chat memory and bookings

Every POST and DELETE route needs a Cognito ID token in the Authorization header (Bearer). The traveller ID
for chat is the token's `sub`, never a value from the request body.

Environment variables:
- RUNTIME_ARN:            AgentCore Runtime for chat
- MEMORY_ID:              AgentCore Memory the runtime writes to (used by DELETE /api/me)
- COGNITO_USER_POOL_ID:   user pool that issues the ID tokens
- COGNITO_CLIENT_ID:      app client the page signs in with
- COGNITO_DOMAIN:         hosted-UI domain prefix (the part before .auth.<region>.amazoncognito.com)
- COGNITO_REGION:         defaults to AWS_REGION
- IDEMPOTENCY_TABLE, BOOKING_HARD_CAP_INR, SEARCH_CACHE_TTL_SECONDS: used by the travel tools
"""

import base64
import hashlib
import json
import os
import re
from pathlib import Path

import logging

import boto3
import jwt
from boto3.dynamodb.conditions import Attr
from jwt import PyJWKClient

import lambda_function as tools  # same travel tools that the Gateway calls; bundled next to this file

log = logging.getLogger(__name__)
log.setLevel(logging.INFO)

MAX_PROMPT_CHARS = 2000
MIN_TRIP_ID_CHARS = 33  # AgentCore session IDs must be at least 33 characters
INDEX_HTML = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")

COGNITO_REGION = os.environ.get("COGNITO_REGION") or os.environ.get("AWS_REGION", "us-east-1")
POOL_ID = os.environ.get("COGNITO_USER_POOL_ID", "")
CLIENT_ID = os.environ.get("COGNITO_CLIENT_ID", "")
COGNITO_DOMAIN = os.environ.get("COGNITO_DOMAIN", "")
ISSUER = f"https://cognito-idp.{COGNITO_REGION}.amazonaws.com/{POOL_ID}"
INLINE_SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)

_runtime = None
_jwks = None


def _csp(page: str = "") -> str:
    """Scripts run only if their hash is listed, so an injected <script> cannot run. Styles stay
    'unsafe-inline' because the page uses style attributes."""
    hashes = [
        "'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode() + "'"
        for m in INLINE_SCRIPT.finditer(page)
    ]
    return (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        f"script-src {' '.join(hashes) or 'none'}; img-src 'self' data:; "
        f"connect-src 'self' https://{COGNITO_DOMAIN}.auth.{COGNITO_REGION}.amazoncognito.com; "
        "frame-ancestors 'none'"
    )


def _runtime_client():
    global _runtime
    if _runtime is None:
        _runtime = boto3.client("bedrock-agentcore", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    return _runtime


def _response(status: int, body: str, content_type: str = "application/json", csp: str | None = None) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "content-type": content_type,
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
            "content-security-policy": csp or _csp(),
        },
        "body": body,
    }


def _json(status: int, data: dict) -> dict:
    return _response(status, json.dumps(data, default=str))


def _page() -> str:
    """The page with the public Cognito settings written in. None of these values are secrets."""
    settings = {"region": COGNITO_REGION, "poolId": POOL_ID, "clientId": CLIENT_ID, "domain": COGNITO_DOMAIN}
    return INDEX_HTML.replace("/*__APP_CONFIG__*/null", json.dumps(settings))


def _verified_user(headers: dict) -> str | None:
    """Return the signed-in user's Cognito `sub`, or None if the ID token is missing, expired or invalid."""
    global _jwks
    auth = headers.get("authorization", "")
    if not auth.startswith("Bearer ") or not POOL_ID or not CLIENT_ID:
        return None
    token = auth[7:].strip()
    try:
        if _jwks is None:
            _jwks = PyJWKClient(f"{ISSUER}/.well-known/jwks.json", cache_keys=True)
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=CLIENT_ID,
            issuer=ISSUER,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except Exception:  # fail closed on any verification problem
        return None
    if claims.get("token_use") != "id":
        return None
    return claims["sub"]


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


MEMORY_NAMESPACES = ("/users/{sub}/facts", "/users/{sub}/preferences")  # from the CLI memory strategies


def _tool(name: str, body: dict, owner: str) -> dict:
    args = {**body, "owner": owner}  # the booking key is scoped to this user
    try:
        result = tools.TOOLS[name](args)
    except tools.ToolError as exc:
        return _json(400, {"error": str(exc)})
    except Exception:  # keep AWS details out of the browser; CloudWatch has them
        log.exception("tool %s failed", name)
        return _json(502, {"error": "The booking service is unavailable right now. Please try again."})
    return _json(200, result)


def _all_pages(call, key: str, **kwargs):
    """Every item of a paginated AgentCore Memory list call."""
    token = None
    while True:
        page = call(**kwargs, **({"nextToken": token} if token else {}))
        yield from page.get(key, [])
        token = page.get("nextToken")
        if not token:
            return


def _delete_bookings(sub: str) -> int:
    """Remove this user's bookings. The table has no owner index, so this scans it: fine for a demo-sized table."""
    table = tools._get_table()
    scan = {"FilterExpression": Attr("booking.owner").eq(sub), "ProjectionExpression": "idempotency_key"}
    keys = []
    while True:
        page = table.scan(**scan)
        keys += [item["idempotency_key"] for item in page.get("Items", [])]
        if "LastEvaluatedKey" not in page:
            break
        scan["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    for key in keys:
        table.delete_item(Key={"idempotency_key": key})
    return len(keys)


def delete_user_data(sub: str) -> dict:
    """Erase what the app keeps about this user: every chat session and long-term record in AgentCore Memory, and their bookings."""
    client = _runtime_client()
    memory_id = os.environ["MEMORY_ID"]
    events = 0
    for session in list(_all_pages(client.list_sessions, "sessionSummaries", memoryId=memory_id, actorId=sub)):
        session_id = session["sessionId"]
        for event in list(_all_pages(client.list_events, "events", memoryId=memory_id, actorId=sub, sessionId=session_id)):
            client.delete_event(memoryId=memory_id, actorId=sub, sessionId=session_id, eventId=event["eventId"])
            events += 1
    records = 0
    for template in MEMORY_NAMESPACES:
        namespace = template.format(sub=sub)
        for record in list(_all_pages(client.list_memory_records, "memoryRecordSummaries", memoryId=memory_id, namespace=namespace)):
            client.delete_memory_record(memoryId=memory_id, memoryRecordId=record["memoryRecordId"])
            records += 1
    return {"memory_events": events, "memory_records": records, "bookings": _delete_bookings(sub)}


def _chat(body: dict, traveler_id: str) -> dict:
    prompt = str(body.get("prompt", "")).strip()
    trip_id = str(body.get("trip_id", "")).strip()
    if not prompt or not trip_id:
        return _json(400, {"error": "prompt and trip_id are required"})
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
        log.exception("runtime invocation failed")
        return _json(502, {"error": "The travel assistant is unavailable right now. Please try again."})
    if "error" in data:  # AWS error code from the runtime: log it, never show it in the browser
        log.warning("runtime returned error: %s", data.pop("error"))
    return _json(200, data)


def lambda_handler(event, context):
    http = (event.get("requestContext") or {}).get("http", {})
    method = http.get("method", "GET")
    path = event.get("rawPath", "/")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}

    if method == "GET" and path in ("/", "/index.html"):
        html = _page()
        return _response(200, html, "text/html; charset=utf-8", csp=_csp(html))
    if method == "GET" and path == "/api/catalog":
        return _json(200, _catalog())

    if method == "DELETE" and path == "/api/me":
        user = _verified_user(headers)
        if user is None:
            return _json(401, {"error": "Sign in required."})
        return _json(200, {"deleted": delete_user_data(user)})

    if method == "POST" and (path == "/api/chat" or path in TOOL_ROUTES):
        user = _verified_user(headers)
        if user is None:
            return _json(401, {"error": "Sign in required."})
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "Body must be JSON."})
        if not isinstance(body, dict):
            return _json(400, {"error": "Body must be a JSON object."})
        if path == "/api/chat":
            return _chat(body, traveler_id=user)
        return _tool(TOOL_ROUTES[path], body, owner=user)

    return _json(404, {"error": "Not found."})
