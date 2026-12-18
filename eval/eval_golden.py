"""Golden-trip evaluation for the deployed Travel Agent. Designed for CI.

Usage:
  python3 eval/eval_golden.py --runtime-arn <ARN> --region us-east-1
  python3 eval/eval_golden.py --runtime-arn <ARN> --region us-east-1 --bearer-token <JWT>   # after Step 10

Exit code 0: every case passed. Exit code 1: at least one case failed.
"""

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

import boto3

CASES_FILE = Path(__file__).with_name("golden_trips.json")
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def roll_forward(text: str, today: date | None = None) -> str:
    """Move the example dates in a case forward in 365-day steps, so a case never asks about a past date.
    A date moves while it is less than a week away. (The day of the month can drift by a day or two over years.)"""
    floor = (today or date.today()) + timedelta(days=7)

    def fix(match: re.Match) -> str:
        day = date(int(match[1]), int(match[2]), int(match[3]))
        while day < floor:
            day += timedelta(days=365)
        return day.isoformat()

    return ISO_DATE.sub(fix, text)


def invoke_sigv4(client, runtime_arn: str, session_id: str, payload: dict) -> dict:
    response = client.invoke_agent_runtime(
        agentRuntimeArn=runtime_arn,
        runtimeSessionId=session_id,
        payload=json.dumps(payload).encode(),
        contentType="application/json",
        accept="application/json",
    )
    return json.loads(response["response"].read())


def invoke_bearer(region: str, runtime_arn: str, session_id: str, token: str, payload: dict) -> dict:
    """Used when the runtime has a CUSTOM_JWT inbound authorizer. The SDK call is replaced by HTTPS."""
    url = (
        f"https://bedrock-agentcore.{region}.amazonaws.com/runtimes/"
        f"{urllib.parse.quote(runtime_arn, safe='')}/invocations?qualifier=DEFAULT"
    )
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": session_id,
        },
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read())


def check(case: dict, result: dict) -> list[str]:
    failures = []
    answer = str(result.get("answer", ""))
    if "error" in result and not answer:
        failures.append(f"runtime error: {result['error']}")
    used = result.get("tools_used", [])
    for expected in case.get("expect_tools", []):
        if not any(name.endswith(expected) for name in used):
            failures.append(f"tool not called: {expected}")
    for text in case.get("must_contain", []):
        if text.lower() not in answer.lower():
            failures.append(f"answer is missing: {text!r}")
    for text in case.get("must_not_contain", []):
        if text.lower() in answer.lower():
            failures.append(f"answer contains forbidden text: {text!r}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-arn", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--bearer-token", default=None)
    parser.add_argument("--traveler-id", default="eval-traveler-001")
    args = parser.parse_args()

    cases = json.loads(CASES_FILE.read_text())
    client = None if args.bearer_token else boto3.client("bedrock-agentcore", region_name=args.region)
    passed = 0
    for case in cases:
        trip_id = "trip-" + uuid.uuid4().hex  # 37 characters, above the 33-character minimum
        payload = {"prompt": roll_forward(case["prompt"]), "traveler_id": args.traveler_id, "trip_id": trip_id}
        try:
            if args.bearer_token:
                result = invoke_bearer(args.region, args.runtime_arn, trip_id, args.bearer_token, payload)
            else:
                result = invoke_sigv4(client, args.runtime_arn, trip_id, payload)
            failures = check(case, result)
        except Exception as exc:  # report the case and continue with the rest
            failures = [f"invocation failed: {exc}"]
        status = "PASS" if not failures else "FAIL"
        passed += not failures
        print(f"{status}  {case['id']}")
        for failure in failures:
            print(f"      - {failure}")
    print(f"\n{passed}/{len(cases)} cases passed")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
