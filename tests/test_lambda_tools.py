"""Unit tests for the Gateway Lambda target. Run from the project root: pytest tests -q"""

import os
import sys
import types
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ["IDEMPOTENCY_TABLE"] = "travel-booking-idempotency"
os.environ["BOOKING_HARD_CAP_INR"] = "25000"

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda" / "travel_tools"))
import lambda_function as lf  # noqa: E402


def _ctx(tool: str):
    custom = {"bedrockAgentCoreToolName": f"travel_tools___{tool}"}
    return types.SimpleNamespace(client_context=types.SimpleNamespace(custom=custom))


def call(tool: str, args: dict) -> dict:
    return lf.lambda_handler(args, _ctx(tool))


@pytest.fixture
def table():
    with mock_aws():
        boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="travel-booking-idempotency",
            KeySchema=[{"AttributeName": "idempotency_key", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "idempotency_key", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        lf._table = None
        lf._search_cache.clear()
        yield


FLIGHT = {"origin": "DEL", "destination": "GOI", "depart_date": "2030-01-15", "passengers": 2}
STAY = {"hotel_id": "HTL-GOA-02", "check_in": "2030-03-01", "check_out": "2030-03-03", "guests": 2}


def test_search_flights_returns_all_airlines_with_totals(table):
    result = call("search_flights", FLIGHT)
    assert "error" not in result
    assert len(result["offers"]) == 3
    indigo = next(o for o in result["offers"] if o["airline"] == "IndiGo")
    assert indigo["fare_inr_total"] == 4200 * 2


def test_search_flights_rejects_unknown_airport(table):
    assert "must be one of" in call("search_flights", {**FLIGHT, "origin": "XXX"})["error"]


def test_search_results_are_cached_for_the_ttl(table):
    first = call("search_flights", FLIGHT)
    second = call("search_flights", FLIGHT)
    assert first["cached"] is False
    assert second["cached"] is True


def test_hotel_search_applies_nightly_price_cap(table):
    result = call(
        "search_hotels",
        {"city": "Goa", "check_in": "2030-03-01", "check_out": "2030-03-03", "guests": 2, "max_price_per_night_inr": 7000},
    )
    names = [h["name"] for h in result["hotels"]]
    assert names == ["Palm Grove Inn"]


def test_quote_matches_rate_nights_and_rooms(table):
    result = call("get_hotel_quote", STAY)
    assert result["total_inr"] == 6200 * 2 * 1


def test_booking_is_idempotent_for_the_same_key(table):
    args = {**STAY, "amount_inr": 12400, "idempotency_key": "test-key-0001"}
    first = call("book_hotel", args)
    second = call("book_hotel", args)
    assert first["status"] == "CONFIRMED" and first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["booking_id"] == first["booking_id"]


def test_reusing_a_key_for_a_different_hotel_is_rejected(table):
    base = {**STAY, "amount_inr": 12400, "idempotency_key": "test-key-0002"}
    call("book_hotel", base)
    other = {**base, "hotel_id": "HTL-GOA-01", "amount_inr": 18000}
    assert "already used" in call("book_hotel", other)["error"]


def test_amount_must_match_the_current_quote(table):
    result = call("book_hotel", {**STAY, "amount_inr": 1, "idempotency_key": "test-key-0003"})
    assert "does not match" in result["error"]


def test_booking_above_the_cap_is_refused_by_the_function_too(table):
    args = {
        "hotel_id": "HTL-MUM-01",
        "check_in": "2030-03-01",
        "check_out": "2030-03-04",
        "guests": 2,
        "amount_inr": 36000,
        "idempotency_key": "test-key-cap-01",
    }
    assert "exceeds" in call("book_hotel", args)["error"]


def test_weather_for_a_known_city(table):
    result = call("get_weather", {"city": "Mumbai", "date": "2030-02-01"})
    assert result["high_c"] == 32 and result["source"] == "mock-forecast"


def test_past_dates_are_rejected(table):
    assert "in the past" in call("get_weather", {"city": "Goa", "date": "2020-01-01"})["error"]


def test_unknown_tool_is_reported(table):
    assert "unknown tool" in lf.lambda_handler({}, _ctx("drop_tables"))["error"]


def test_reused_key_with_different_guests_is_rejected_not_reported_as_duplicate(table):
    call("book_hotel", {**STAY, "amount_inr": 12400, "idempotency_key": "test-key-0004"})
    bigger = {**STAY, "guests": 4, "amount_inr": 24800, "idempotency_key": "test-key-0004"}
    assert "already used" in call("book_hotel", bigger)["error"]


def test_duplicate_booking_response_is_json_serializable(table):
    import json

    args = {**STAY, "amount_inr": 12400, "idempotency_key": "test-key-0005"}
    call("book_hotel", args)
    duplicate = call("book_hotel", args)
    assert duplicate["duplicate"] is True
    json.dumps(duplicate)  # the Gateway serializes the response with plain json
    assert duplicate["total_inr"] == 12400 and duplicate["guests"] == 2


def test_same_key_from_two_owners_makes_two_bookings(table):
    args = {**STAY, "amount_inr": 12400, "idempotency_key": "shared-key-0001"}
    first = call("book_hotel", {**args, "owner": "user-a"})
    second = call("book_hotel", {**args, "owner": "user-b"})
    assert first["duplicate"] is False and second["duplicate"] is False
    assert first["booking_id"] != second["booking_id"]
    assert second["owner"] == "user-b"


def test_weather_is_labelled_as_sample_data(table):
    result = call("get_weather", {"city": "Goa", "date": "2030-02-01"})
    assert "Sample data" in result["note"]


def test_non_object_arguments_are_refused(table):
    assert "JSON object" in lf.lambda_handler("not-a-dict", _ctx("search_flights"))["error"]
