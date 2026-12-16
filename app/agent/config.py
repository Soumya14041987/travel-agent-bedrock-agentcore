"""Runtime configuration, read once from environment variables.

Required: MEMORY_ID, GATEWAY_URL.
Optional: MODEL_ID, and GUARDRAIL_ID with GUARDRAIL_VERSION (set both or neither).
"""

import os
from dataclasses import dataclass

DEFAULT_MODEL_ID = "global.anthropic.claude-sonnet-5-5"


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Settings:
    region: str
    model_id: str
    memory_id: str
    gateway_url: str
    guardrail_id: str | None
    guardrail_version: str | None


def load_settings() -> Settings:
    guardrail_id = os.environ.get("GUARDRAIL_ID", "").strip() or None
    guardrail_version = os.environ.get("GUARDRAIL_VERSION", "").strip() or None
    if bool(guardrail_id) != bool(guardrail_version):
        raise RuntimeError("Set both GUARDRAIL_ID and GUARDRAIL_VERSION, or neither")
    return Settings(
        region=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1",
        model_id=os.environ.get("MODEL_ID", DEFAULT_MODEL_ID),
        memory_id=_required("MEMORY_ID"),
        gateway_url=_required("GATEWAY_URL"),
        guardrail_id=guardrail_id,
        guardrail_version=guardrail_version,
    )
