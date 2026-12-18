"""Travel tools exposed through AgentCore Gateway (Lambda target).

Gateway passes the tool arguments as `event` and the tool name in
context.client_context.custom["bedrockAgentCoreToolName"] as "<target>___<tool>".

Supplier data is deterministic mock data, so the guide runs without supplier contracts.
Replace the mock tables with real supplier calls, and keep supplier credentials in
AgentCore Identity, never in this function's environment variables.
"""

import hashlib
import logging
import os
import time
from datetime import date

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

IDEMPOTENCY_TABLE = os.environ.get("IDEMPOTENCY_TABLE", "")
BOOKING_HARD_CAP_INR = int(os.environ.get("BOOKING_HARD_CAP_INR", "25000"))
SEARCH_CACHE_TTL_SECONDS = int(os.environ.get("SEARCH_CACHE_TTL_SECONDS", "300"))

AIRPORTS = {"DEL": "Delhi", "BOM": "Mumbai", "BLR": "Bengaluru", "GOI": "Goa", "CCU": "Kolkata", "MAA": "Chennai"}
CITIES = ("Bengaluru", "Chennai", "Delhi", "Goa", "Kolkata", "Mumbai")
AIRLINE_FARE_INR = {"IndiGo": 4200, "Air India": 5100, "Akasa Air": 3900}
HOTELS = {
    "HTL-GOA-01": {"name": "Sea Breeze Resort", "city": "Goa", "rate_inr": 9000},
    "HTL-GOA-02": {"name": "Palm Grove Inn", "city": "Goa", "rate_inr": 6200},
    "HTL-MUM-01": {"name": "Marine Drive Suites", "city": "Mumbai", "rate_inr": 12000},
    "HTL-DEL-01": {"name": "Connaught Stay", "city": "Delhi", "rate_inr": 8000},
}
WEATHER = {  # high C, low C, summary. Mock forecast data.
    "Bengaluru": (28, 18, "Pleasant, possible showers"),
    "Chennai": (33, 27, "Hot and sunny"),
    "Delhi": (24, 12, "Clear, cool mornings"),
    "Goa": (31, 25, "Sunny with light showers"),
    "Kolkata": (30, 22, "Hot and humid"),
    "Mumbai": (32, 26, "Humid, partly cloudy"),
}

_table = None
_search_cache: dict[str, tuple[float, dict]] = {}


class ToolError(Exception):
    """Business-rule failure. Returned to the agent as a normal tool result."""


def _get_table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(IDEMPOTENCY_TABLE)
    return _table


def _cached(key: str, build) -> dict:
    """Short-TTL cache for search results only. Bookings are never cached."""
    hit = _search_cache.get(key)
    if hit and time.monotonic() - hit[0] < SEARCH_CACHE_TTL_SECONDS:
        return {**hit[1], "cached": True}
    value = build()
    _search_cache[key] = (time.monotonic(), value)
    return {**value, "cached": False}


def _date(value, field: str) -> date:
    try:
        parsed = date.fromisoformat(str(value))
    except ValueError as exc:
        raise ToolError(f"{field} must be a YYYY-MM-DD date") from exc
    if parsed < date.today():
        raise ToolError(f"{field} is in the past")
    return parsed


def _int(value, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolError(f"{field} must be an integer from {low} to {high}")
    return value


def _airport(value, field: str) -> str:
    code = str(value or "").upper()
    if code not in AIRPORTS:
        raise ToolError(f"{field} must be one of {', '.join(sorted(AIRPORTS))}")
    return code


def _city(value) -> str:
    if value not in CITIES:
        raise ToolError(f"city must be one of {', '.join(CITIES)}")
    return value


def _stay(check_in, check_out) -> tuple[date, date, int]:
    start, end = _date(check_in, "check_in"), _date(check_out, "check_out")
    nights = (end - start).days
    if not 1 <= nights <= 30:
        raise ToolError("stay must be between 1 and 30 nights")
    return start, end, nights


def _rooms(guests: int) -> int:
    return (guests + 1) // 2


def _hotel(hotel_id) -> dict:
    if not isinstance(hotel_id, str) or hotel_id not in HOTELS:
        raise ToolError(f"hotel_id must be one of {', '.join(HOTELS)}")
    return {"hotel_id": hotel_id, **HOTELS[hotel_id]}


def search_flights(args: dict) -> dict:
    origin = _airport(args.get("origin"), "origin")
    destination = _airport(args.get("destination"), "destination")
    if origin == destination:
        raise ToolError("origin and destination must differ")
    depart = _date(args.get("depart_date"), "depart_date").isoformat()
    passengers = _int(args.get("passengers", 1), "passengers", 1, 9)

    def build() -> dict:
        return {
            "origin": origin,
            "destination": destination,
            "depart_date": depart,
            "passengers": passengers,
            "currency": "INR",
            "offers": [
                {"airline": airline, "fare_inr_per_person": fare, "fare_inr_total": fare * passengers}
                for airline, fare in AIRLINE_FARE_INR.items()
            ],
        }

    return _cached(f"flights|{origin}|{destination}|{depart}|{passengers}", build)


def search_hotels(args: dict) -> dict:
    city = _city(args.get("city"))
    start, end, nights = _stay(args.get("check_in"), args.get("check_out"))
    guests = _int(args.get("guests", 2), "guests", 1, 8)
    cap = args.get("max_price_per_night_inr")
    if cap is not None:
        cap = _int(cap, "max_price_per_night_inr", 1, 1_000_000)

    def build() -> dict:
        return {
            "hotels": [
                {
                    "hotel_id": hotel_id,
                    "name": hotel["name"],
                    "rate_inr_per_night": hotel["rate_inr"],
                    "total_inr": hotel["rate_inr"] * nights * _rooms(guests),
                }
                for hotel_id, hotel in HOTELS.items()
                if hotel["city"] == city
            ]
        }

    result = _cached(f"hotels|{city}|{start}|{end}|{guests}", build)
    if cap is not None:
        result["hotels"] = [h for h in result["hotels"] if h["rate_inr_per_night"] <= cap]
    return {
        "city": city,
        "check_in": start.isoformat(),
        "check_out": end.isoformat(),
        "nights": nights,
        "guests": guests,
        "currency": "INR",
        **result,
    }


def get_hotel_quote(args: dict) -> dict:
    hotel = _hotel(args.get("hotel_id"))
    start, end, nights = _stay(args.get("check_in"), args.get("check_out"))
    guests = _int(args.get("guests", 2), "guests", 1, 8)
    rooms = _rooms(guests)
    return {
        "hotel_id": hotel["hotel_id"],
        "name": hotel["name"],
        "check_in": start.isoformat(),
        "check_out": end.isoformat(),
        "nights": nights,
        "guests": guests,
        "rooms": rooms,
        "rate_inr_per_night": hotel["rate_inr"],
        "total_inr": hotel["rate_inr"] * nights * rooms,
        "currency": "INR",
    }


def book_hotel(args: dict) -> dict:
    hotel = _hotel(args.get("hotel_id"))
    start, end, nights = _stay(args.get("check_in"), args.get("check_out"))
    guests = _int(args.get("guests", 2), "guests", 1, 8)
    amount = _int(args.get("amount_inr"), "amount_inr", 1, 10_000_000)
    key = args.get("idempotency_key")
    if not isinstance(key, str) or not 8 <= len(key) <= 100:
        raise ToolError("idempotency_key must be a string of 8 to 100 characters")
    # Keys are scoped to the owner (the signed-in user's Cognito sub; "agent" for Gateway calls),
    # so two users who pick the same key never see each other's booking.
    owner = str(args.get("owner") or "agent")[:128]
    scope = f"{owner}#{key}"

    total = hotel["rate_inr"] * nights * _rooms(guests)
    if amount != total:
        raise ToolError(f"amount_inr {amount} does not match the current quote of {total}; call get_hotel_quote again")
    if total > BOOKING_HARD_CAP_INR:
        raise ToolError(f"booking total {total} exceeds the {BOOKING_HARD_CAP_INR} INR limit that needs traveler confirmation")

    booking = {
        "booking_id": "BK-" + hashlib.sha256(scope.encode()).hexdigest()[:10].upper(),
        "owner": owner,
        "hotel_id": hotel["hotel_id"],
        "name": hotel["name"],
        "check_in": start.isoformat(),
        "check_out": end.isoformat(),
        "guests": guests,
        "total_inr": total,
        "status": "CONFIRMED",
    }
    try:
        _get_table().put_item(
            Item={"idempotency_key": scope, "booking": booking},
            ConditionExpression="attribute_not_exists(idempotency_key)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        stored = _get_table().get_item(Key={"idempotency_key": scope}).get("Item", {}).get("booking")
        fields = ("owner", "hotel_id", "check_in", "check_out", "guests", "total_inr")
        if not stored or any(stored[f] != booking[f] for f in fields):
            raise ToolError("idempotency_key was already used for a different booking") from exc
        # DynamoDB returns numbers as Decimal, which the Gateway cannot serialize. Cast back to int.
        return {**stored, "guests": int(stored["guests"]), "total_inr": int(stored["total_inr"]), "duplicate": True}
    return {**booking, "duplicate": False}


def get_weather(args: dict) -> dict:
    city = _city(args.get("city"))
    day = _date(args.get("date"), "date").isoformat()
    high, low, summary = WEATHER[city]
    return {"city": city, "date": day, "high_c": high, "low_c": low, "summary": summary, "source": "mock-forecast",
            "note": "Sample data for this demo, not a live forecast."}


TOOLS = {
    "search_flights": search_flights,
    "search_hotels": search_hotels,
    "get_hotel_quote": get_hotel_quote,
    "book_hotel": book_hotel,
    "get_weather": get_weather,
}


def _tool_name(context) -> str:
    client_context = getattr(context, "client_context", None)
    custom = getattr(client_context, "custom", None) or {}
    raw = custom.get("bedrockAgentCoreToolName", "")
    return raw.split("___", 1)[1] if "___" in raw else raw


def lambda_handler(event, context):
    tool = _tool_name(context)
    handler = TOOLS.get(tool)
    if handler is None:
        logger.warning("unknown tool requested: %s", tool)
        return {"error": f"unknown tool '{tool}'"}
    if not isinstance(event, dict):
        return {"error": "tool arguments must be a JSON object"}
    try:
        result = handler(event)
    except ToolError as exc:
        logger.info("tool=%s rejected: %s", tool, exc)
        return {"error": str(exc)}
    logger.info("tool=%s ok", tool)
    return result
