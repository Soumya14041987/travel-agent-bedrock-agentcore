"""AgentCore Runtime entrypoint for the Travel Agent. Keep this file thin: validation and routing only."""

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from travel_agent import TravelAgentService

MAX_PROMPT_CHARS = 2000

app = BedrockAgentCoreApp()
_service: TravelAgentService | None = None


def get_service() -> TravelAgentService:
    """Build the service on the first request, not at import. The container then starts even before
    MEMORY_ID and GATEWAY_URL are set, which the CLI path needs during its first deploy."""
    global _service
    if _service is None:
        _service = TravelAgentService()
    return _service


@app.entrypoint
def invoke(payload: dict, context) -> dict:
    prompt = str(payload.get("prompt", "")).strip()
    traveler_id = str(payload.get("traveler_id", "")).strip()
    trip_id = str(payload.get("trip_id") or getattr(context, "session_id", "") or "").strip()

    if not prompt or not traveler_id or not trip_id:
        return {"error": "prompt, traveler_id and trip_id are required"}
    if len(prompt) > MAX_PROMPT_CHARS:
        return {"error": f"prompt exceeds {MAX_PROMPT_CHARS} characters"}

    try:
        service = get_service()
    except RuntimeError as exc:
        app.logger.error("configuration error: %s", exc)
        return {"error": "the travel agent is not configured yet"}

    # Log sizes and identifiers only. Never log prompt text or traveler details.
    app.logger.info("turn trip_id=%s prompt_chars=%d", trip_id, len(prompt))
    result = service.run(traveler_id=traveler_id, trip_id=trip_id, prompt=prompt)
    return {"trip_id": trip_id, **result}


if __name__ == "__main__":
    app.run()
