"""Bounded provider adapters for the Part 4.3 assistant.

No adapter is constructed from environment variables at module import time.
The deterministic adapter is the only provider used by automated checks.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
from collections.abc import Mapping
from typing import Protocol

import httpx


RESPONSES_URL = "https://api.openai.com/v1/responses"
REALTIME_URL = "https://api.openai.com/v1/realtime/calls"
MAX_RESPONSE_BYTES = 1_000_000
DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["buy", "sell", "hold"]},
        "explanation": {"type": "string", "minLength": 1, "maxLength": 240},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["decision", "explanation", "confidence"],
    "additionalProperties": False,
}


class ProviderFailure(RuntimeError):
    """A public, sanitized provider failure classification."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class AIProvider(Protocol):
    state: str
    provider_name: str
    response_model: str | None
    vision_model: str | None
    realtime_model: str | None

    async def decision(self, context: Mapping[str, object]) -> dict[str, object]: ...
    async def chat(self, question: str, grounding: Mapping[str, object]) -> str: ...
    async def vision(self, image_data_url: str, metadata: Mapping[str, object]) -> str: ...
    async def exchange_sdp(self, offer: str, instructions: str) -> dict[str, object]: ...


def validate_decision(value: object) -> dict[str, object]:
    """Apply the strict response contract independently of any provider SDK."""
    if not isinstance(value, Mapping) or set(value) != {"decision", "explanation", "confidence"}:
        raise ProviderFailure("invalid_response")
    decision, explanation, confidence = value["decision"], value["explanation"], value["confidence"]
    if decision not in {"buy", "sell", "hold"}:
        raise ProviderFailure("invalid_response")
    if (not isinstance(explanation, str) or not 1 <= len(explanation) <= 240
            or not explanation.isprintable() or explanation != explanation.strip()):
        raise ProviderFailure("invalid_response")
    if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ProviderFailure("invalid_response")
    return {"decision": decision, "explanation": explanation, "confidence": float(confidence)}


class UnavailableAIProvider:
    state = "unavailable"
    provider_name = "openai"
    response_model = vision_model = realtime_model = None

    def __init__(self, reason: str = "provider_not_configured"):
        self.reason = reason

    async def _fail(self, *_args, **_kwargs):
        raise ProviderFailure(self.reason)

    decision = chat = vision = exchange_sdp = _fail


class DeterministicAIProvider:
    """Explicit fake provider with inspectable calls and deterministic failures."""

    state = "mocked"
    provider_name = "deterministic_fake"
    response_model = "fake-responses-v1"
    vision_model = "fake-vision-v1"
    realtime_model = "fake-realtime-v1"

    def __init__(self, *, forced_decision: object | None = None, failures: Mapping[str, str] | None = None):
        self.forced_decision = forced_decision
        self.failures = dict(failures or {})
        self.calls: list[dict[str, object]] = []

    async def _before(self, capability: str, payload: Mapping[str, object]) -> None:
        self.calls.append({"capability": capability, "payload": dict(payload)})
        code = self.failures.get(capability)
        if code == "provider_timeout":
            raise ProviderFailure("provider_timeout")
        if code:
            raise ProviderFailure(code)

    async def decision(self, context: Mapping[str, object]) -> dict[str, object]:
        await self._before("decision", context)
        if self.forced_decision is not None:
            return validate_decision(self.forced_decision)
        signal = context.get("sma", {}).get("signal") if isinstance(context.get("sma"), Mapping) else "none"
        action = "buy" if signal == "upward" else "sell" if signal == "downward" else "hold"
        return validate_decision({
            "decision": action,
            "explanation": f"The deterministic check follows the completed-candle {signal} SMA signal.",
            "confidence": 0.9,
        })

    async def chat(self, question: str, grounding: Mapping[str, object]) -> str:
        await self._before("chat", {"question": question, "grounding": grounding})
        symbol = grounding.get("market", {}).get("symbol", "AAPL") if isinstance(grounding.get("market"), Mapping) else "AAPL"
        return f"Mocked grounded reply for {symbol}: this is saved workstation evidence and cannot place trades."

    async def vision(self, image_data_url: str, metadata: Mapping[str, object]) -> str:
        await self._before("vision", {"image_data_url": image_data_url, "metadata": metadata})
        return "Mocked vision interpretation: the supplied chart image shows candlesticks and SMA overlays; this explanation cannot trade."

    async def exchange_sdp(self, offer: str, instructions: str) -> dict[str, object]:
        await self._before("audio", {"offer": offer, "instructions": instructions})
        return {
            "answer_sdp": "v=0\r\no=mock 0 0 IN IP4 127.0.0.1\r\ns=LMWS mocked audio\r\nt=0 0\r\n",
            "session_id": "mocked-local-session",
            "mock_transcript": {
                "user": "What does the saved AAPL context show?",
                "assistant": "This mocked audio session explains saved simulated evidence and cannot trade.",
            },
        }


def _output_text(payload: object) -> str:
    if not isinstance(payload, Mapping):
        raise ProviderFailure("invalid_response")
    if payload.get("status") == "incomplete":
        raise ProviderFailure("incomplete_response")
    output = payload.get("output")
    if not isinstance(output, list):
        raise ProviderFailure("invalid_response")
    texts = []
    for item in output:
        if not isinstance(item, Mapping) or item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if not isinstance(part, Mapping):
                continue
            if part.get("type") == "refusal":
                raise ProviderFailure("provider_refusal")
            if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                texts.append(part["text"])
    if len(texts) != 1 or not texts[0]:
        raise ProviderFailure("invalid_response")
    return texts[0]


def _validated_freeform_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n")
    if (not 1 <= len(text) <= 2_000 or not text.strip() or "\r" in normalized
            or any(character != "\n" and not character.isprintable() for character in normalized)):
        raise ProviderFailure("invalid_response")
    return text


class OpenAIHTTPProvider:
    """Direct OpenAI HTTPS adapter; enabled only by explicit factory use."""

    state = "live"
    provider_name = "openai"

    def __init__(self, *, api_key: str, response_model: str, vision_model: str, realtime_model: str,
                 client: httpx.AsyncClient | None = None):
        if not all(isinstance(value, str) and value.strip() for value in (
            api_key, response_model, vision_model, realtime_model,
        )):
            raise ProviderFailure("provider_not_configured")
        self._api_key = api_key
        self.response_model = response_model
        self.vision_model = vision_model
        self.realtime_model = realtime_model
        self._client = client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": "Bearer " + self._api_key}

    async def _request(self, url: str, *, json_body=None, files=None, timeout=20,
            success_statuses: tuple[int, ...] = (200,)) -> httpx.Response:
        async def send(client):
            return await client.post(url, json=json_body, files=files, headers=self._headers(), timeout=timeout)
        try:
            if self._client is None:
                async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
                    response = await send(client)
            else:
                response = await send(self._client)
        except (httpx.TimeoutException, asyncio.TimeoutError):
            raise ProviderFailure("provider_timeout") from None
        except httpx.HTTPError:
            raise ProviderFailure("provider_unavailable") from None
        if response.status_code not in success_statuses:
            raise ProviderFailure("provider_unavailable")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise ProviderFailure("invalid_response")
        return response

    async def _responses(self, *, model: str, system: str, content: list[dict[str, object]], schema=None) -> str:
        body: dict[str, object] = {
            "model": model,
            "input": [
                {"role": "system", "content": [{"type": "input_text", "text": system}]},
                {"role": "user", "content": content},
            ],
        }
        if schema is not None:
            body["text"] = {"format": {
                "type": "json_schema", "name": "trading_decision", "strict": True, "schema": schema,
            }}
        response = await self._request(RESPONSES_URL, json_body=body, timeout=15 if schema else 20)
        try:
            payload = response.json()
        except (ValueError, UnicodeError):
            raise ProviderFailure("invalid_response") from None
        return _output_text(payload)

    async def decision(self, context: Mapping[str, object]) -> dict[str, object]:
        text = await self._responses(
            model=self.response_model,
            system=("Choose buy, sell, or hold for this simulated AAPL context. Use only the supplied facts. "
                    "Do not choose quantity, price, order type, or another symbol."),
            content=[{"type": "input_text", "text": json.dumps(context, sort_keys=True, separators=(",", ":"))}],
            schema=DECISION_SCHEMA,
        )
        try:
            value = json.loads(text)
        except (ValueError, TypeError):
            raise ProviderFailure("invalid_response") from None
        return validate_decision(value)

    async def chat(self, question: str, grounding: Mapping[str, object]) -> str:
        text = await self._responses(
            model=self.response_model,
            system=("Answer only from the supplied workstation grounding. State when evidence is missing. "
                    "This is read-only simulated-trading explanation; never claim to place an order."),
            content=[{"type": "input_text", "text": json.dumps({"question": question, "grounding": grounding},
                sort_keys=True, separators=(",", ":"))}],
        )
        return _validated_freeform_text(text)

    async def vision(self, image_data_url: str, metadata: Mapping[str, object]) -> str:
        text = await self._responses(
            model=self.vision_model,
            system=("Interpret only the supplied workstation chart and metadata. This is explanatory, "
                    "simulated evidence and cannot place trades."),
            content=[
                {"type": "input_text", "text": json.dumps(metadata, sort_keys=True, separators=(",", ":"))},
                {"type": "input_image", "image_url": image_data_url},
            ],
        )
        return _validated_freeform_text(text)

    async def exchange_sdp(self, offer: str, instructions: str) -> dict[str, object]:
        session = {
            "type": "realtime",
            "model": self.realtime_model,
            "instructions": instructions,
            "audio": {"output": {"voice": "marin"}},
        }
        response = await self._request(REALTIME_URL, files={
            "sdp": (None, offer, "application/sdp"),
            "session": (None, json.dumps(session, separators=(",", ":")), "application/json"),
        }, timeout=15, success_statuses=(200, 201))
        answer = response.text
        if not answer.startswith("v=0") or len(answer) > 65_536:
            raise ProviderFailure("invalid_response")
        return {"answer_sdp": answer, "session_id": None}


def provider_from_environment() -> AIProvider:
    """Construct live mode only when the explicit flag and all settings exist."""
    if os.environ.get("LMWS_OPENAI_LIVE") != "1":
        return UnavailableAIProvider("live_mode_disabled")
    values = {
        "api_key": os.environ.get("OPENAI_API_KEY", ""),
        "response_model": os.environ.get("OPENAI_RESPONSES_MODEL", ""),
        "vision_model": os.environ.get("OPENAI_VISION_MODEL", ""),
        "realtime_model": os.environ.get("OPENAI_REALTIME_MODEL", ""),
    }
    if not all(values.values()):
        return UnavailableAIProvider("provider_not_configured")
    return OpenAIHTTPProvider(**values)
