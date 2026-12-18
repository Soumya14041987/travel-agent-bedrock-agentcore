"""Render the account-specific policy files from their *.tmpl templates.

The templates hold ${PLACEHOLDER} values instead of an AWS account, region or resource name, so the
repo does not contain them. Set the values in the environment, then run:

    ACCOUNT_ID=... AWS_REGION=us-east-1 ... python3 scripts/render_config.py

Each template renders to the same path without `.tmpl`. A missing value is an error, not an empty string.
Rendered files are git-ignored; run this again after a fresh clone.
"""

import os
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIRS = ["agentcore", "iam", "policy", "lambda/travel_tools"]
REQUIRED = [
    "ACCOUNT_ID", "AWS_REGION", "LAMBDA_NAME", "LAMBDA_ARN", "TABLE_NAME", "ECR_REPO",
    "RUNTIME_ARN", "RUNTIME_ROLE_ARN", "GATEWAY_ARN", "GATEWAY_ROLE_ARN", "GATEWAY_URL", "MEMORY_ARN", "MEMORY_ID",
    "GUARDRAIL_ID", "GUARDRAIL_VERSION", "MODEL_ID",
]


def render_all(root: Path, values: dict[str, str]) -> list[Path]:
    written = []
    for folder in TEMPLATE_DIRS:
        for template in sorted((root / folder).glob("*.tmpl")):
            text = template.read_text(encoding="utf-8")
            target = template.with_suffix("")  # foo.json.tmpl -> foo.json
            target.write_text(string.Template(text).substitute(values), encoding="utf-8")
            written.append(target)
    return written


def main() -> int:
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        print("missing environment variables: " + ", ".join(missing), file=sys.stderr)
        return 1
    values = {name: os.environ[name] for name in REQUIRED}
    try:
        written = render_all(ROOT, values)
    except KeyError as exc:
        print(f"template needs an unset value: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print("rendered", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
