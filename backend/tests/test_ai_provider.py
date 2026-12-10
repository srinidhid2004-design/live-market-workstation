"""Strict provider parsing without external requests."""

import json
import unittest
from unittest.mock import patch

import httpx

from app.ai_provider import (
    OpenAIHTTPProvider, ProviderFailure, UnavailableAIProvider, provider_from_environment,
    validate_decision,
)


def response_payload(value):
    return {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": json.dumps(value)},
    ]}]}


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def provider(self, payload=None, *, error=None):
        calls = []
        async def handler(request):
            calls.append(request)
            if error:
                raise error
            return httpx.Response(200, json=payload, request=request)
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        return OpenAIHTTPProvider(api_key="test-sentinel-not-real", response_model="configured-text",
            vision_model="configured-vision", realtime_model="configured-audio", client=client), calls

    async def test_valid_buy_hold_sell_strict_results(self):
        for decision in ("buy", "hold", "sell"):
            provider, calls = await self.provider(response_payload({
                "decision": decision, "explanation": "Bounded saved evidence.", "confidence": 0.5,
            }))
            result = await provider.decision({"market": {"symbol": "AAPL"}})
            self.assertEqual(result["decision"], decision)
            self.assertEqual(len(calls), 1)
            body = json.loads(calls[0].content)
            self.assertTrue(body["text"]["format"]["strict"])
            self.assertFalse(body["text"]["format"]["schema"]["additionalProperties"])
            self.assertNotIn("test-sentinel-not-real", calls[0].content.decode())

    async def test_schema_malformed_refusal_incomplete_and_timeout_fail_closed_once(self):
        invalid = ({"decision": "wait", "explanation": "x", "confidence": 1},
            {"decision": "buy", "explanation": "x", "confidence": 2},
            {"decision": "buy", "explanation": "x", "confidence": 1, "extra": True})
        for value in invalid:
            with self.assertRaisesRegex(ProviderFailure, "^invalid_response$"):
                validate_decision(value)
        cases = [
            ({"status": "incomplete", "output": []}, "incomplete_response", None),
            ({"status": "completed", "output": [{"type": "message", "content": [
                {"type": "refusal", "refusal": "not available"}]}]}, "provider_refusal", None),
            ({"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "not json"}]}]}, "invalid_response", None),
            (None, "provider_timeout", httpx.ReadTimeout("bounded timeout")),
        ]
        for payload, code, error in cases:
            provider, calls = await self.provider(payload, error=error)
            with self.assertRaises(ProviderFailure) as raised:
                await provider.decision({"market": {"symbol": "AAPL"}})
            self.assertEqual(raised.exception.code, code)
            self.assertEqual(len(calls), 1)

    def test_live_mode_needs_explicit_flag_key_and_configured_models(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-sentinel-not-real"}, clear=True):
            self.assertIsInstance(provider_from_environment(), UnavailableAIProvider)
        with patch.dict("os.environ", {"LMWS_OPENAI_LIVE": "1", "OPENAI_API_KEY": "test-sentinel-not-real"}, clear=True):
            provider = provider_from_environment()
            self.assertIsInstance(provider, UnavailableAIProvider)
            self.assertEqual(provider.reason, "provider_not_configured")
        with patch.dict("os.environ", {
            "LMWS_OPENAI_LIVE": "1", "OPENAI_API_KEY": "test-sentinel-not-real",
            "OPENAI_RESPONSES_MODEL": "configured-text", "OPENAI_VISION_MODEL": "configured-vision",
            "OPENAI_REALTIME_MODEL": "configured-audio",
        }, clear=True):
            provider = provider_from_environment()
            self.assertIsInstance(provider, OpenAIHTTPProvider)
            self.assertNotIn("test-sentinel-not-real", repr(provider))


if __name__ == "__main__":
    unittest.main()
