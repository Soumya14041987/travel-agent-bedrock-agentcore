"""Per-request Strands travel agent.

Wiring:
- Model: Claude on Amazon Bedrock through BedrockModel, with Bedrock Guardrails and prompt caching.
- Tools: AgentCore Gateway (MCP, SigV4 signed with the runtime's IAM role) in front of the Lambda travel tools.
- Short-term memory: AgentCoreMemorySessionManager, one session per trip.
- Long-term memory: TravelMemoryHook (load hook at turn start, save hook at turn end).
"""

import logging

from bedrock_agentcore.memory import MemoryClient
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from botocore.exceptions import ClientError
from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
from strands import Agent
from strands.models import BedrockModel, CacheConfig
from strands.tools.mcp import MCPClient

from config import Settings, load_settings
from hooks import TravelMemoryHook

log = logging.getLogger(__name__)

BASE_SYSTEM_PROMPT = """You are TravelAgent, a planning assistant for domestic trips in India.
Rules:
- Call a tool for every flight, hotel, price and weather fact. Never invent prices, availability or booking references.
- Before any booking, call the hotel quote tool, show the exact total in INR, and book only after the traveler confirms that total in this conversation.
- For each new booking, pass the quoted total as amount_inr and a new idempotency_key.
- If a booking is refused by policy, say so plainly and suggest a lower-cost option or the app's confirmation flow.
- Weather, flight and hotel data in this demo are sample data, not live supplier feeds. Say so whenever you give a forecast, fare or rate.
- Decline visa, legal and medical questions in one sentence.
- Never ask for or repeat card numbers, passport numbers or government IDs.
- Keep answers short. Use a short list for itineraries."""

UNAVAILABLE_ANSWER = "The travel assistant is busy right now. Please try again in a moment."


class TravelAgentService:
    """Holds per-container clients. Agents, sessions and MCP connections are created per request."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or load_settings()
        self._memory = MemoryClient(region_name=self._settings.region)
        self._model = self._build_model()

    def _build_model(self) -> BedrockModel:
        s = self._settings
        guardrail: dict = {}
        if s.guardrail_id:
            guardrail = {
                "guardrail_id": s.guardrail_id,
                "guardrail_version": s.guardrail_version,
                "guardrail_trace": "enabled",
                "guardrail_redact_input": True,
                "guardrail_redact_output": True,
            }
        return BedrockModel(
            model_id=s.model_id,
            region_name=s.region,
            cache_config=CacheConfig(strategy="auto"),
            **guardrail,
        )

    def _gateway(self) -> MCPClient:
        s = self._settings
        return MCPClient(
            lambda: aws_iam_streamablehttp_client(
                endpoint=s.gateway_url,
                aws_service="bedrock-agentcore",
                aws_region=s.region,
            )
        )

    def run(self, *, traveler_id: str, trip_id: str, prompt: str) -> dict:
        s = self._settings
        session_manager = AgentCoreMemorySessionManager(
            AgentCoreMemoryConfig(memory_id=s.memory_id, session_id=trip_id, actor_id=traveler_id),
            s.region,
        )
        hook = TravelMemoryHook(self._memory, s.memory_id, traveler_id, trip_id, BASE_SYSTEM_PROMPT)

        with self._gateway() as gateway:
            agent = Agent(
                model=self._model,
                system_prompt=BASE_SYSTEM_PROMPT,
                tools=gateway.list_tools_sync(),
                session_manager=session_manager,
                hooks=[hook],
                callback_handler=None,
            )
            turn_start = len(agent.messages)
            try:
                result = agent(prompt)
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "Unknown")
                log.error("model call failed: %s", code)
                return {"answer": UNAVAILABLE_ANSWER, "tools_used": [], "error": code}

        tools_used = [
            block["toolUse"]["name"]
            for message in agent.messages[turn_start:]
            for block in message.get("content", [])
            if isinstance(block, dict) and "toolUse" in block
        ]
        return {"answer": str(result), "tools_used": tools_used}
