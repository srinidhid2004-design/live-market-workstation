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


def text_payload(text):
    return {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": text},
    ]}]}


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def provider(self, payload=None, *, error=None, status=200, text=None):
        calls = []
        async def handler(request):
            calls.append(request)
            if error:
                raise error
            if text is not None:
                return httpx.Response(status, text=text, request=request)
            return httpx.Response(status, json=payload, request=request)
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
            {"decision": "buy", "explanation": "x", "confidence": 1, "extra": True},
            {"decision": "hold", "explanation": "line\nbreak", "confidence": 0.5})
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

    async def test_chat_and_vision_accept_bounded_multiline_text(self):
        texts = (
            "Saved evidence:\n- SMA 5 is below SMA 20.\n- Trading is simulated only.",
            "Saved evidence:\r\nTrading is simulated only.",
            "x" * 2_000,
        )
        for method, model in (("chat", "configured-text"), ("vision", "configured-vision")):
            for expected in texts:
                with self.subTest(method=method, length=len(expected), crlf="\r\n" in expected):
                    provider, calls = await self.provider(text_payload(expected))
                    if method == "chat":
                        actual = await provider.chat("What changed?", {"market": {"symbol": "AAPL"}})
                    else:
                        actual = await provider.vision("data:image/png;base64,AA==", {"symbol": "AAPL"})
                    self.assertEqual(actual, expected)
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(json.loads(calls[0].content)["model"], model)

    async def test_chat_and_vision_reject_controls_and_bounds(self):
        invalid = ("", "   ", "\n", "\r\n", "x" * 2_001, "a\rb", "a\tb", "a\0b", "a\x1bb", "a\u200bb")
        for method in ("chat", "vision"):
            for text in invalid:
                with self.subTest(method=method, length=len(text), value=repr(text[:8])):
                    provider, calls = await self.provider(text_payload(text))
                    with self.assertRaisesRegex(ProviderFailure, "^invalid_response$"):
                        if method == "chat":
                            await provider.chat("What changed?", {"market": {"symbol": "AAPL"}})
                        else:
                            await provider.vision("data:image/png;base64,AA==", {"symbol": "AAPL"})
                    self.assertEqual(len(calls), 1)

    async def test_realtime_accepts_documented_success_statuses_with_valid_sdp(self):
        answer = "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"
        for status in (200, 201):
            with self.subTest(status=status):
                provider, calls = await self.provider(status=status, text=answer)
                result = await provider.exchange_sdp(
                    "v=0\r\no=- 2 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n", "Saved simulated context only.")
                self.assertEqual(result, {"answer_sdp": answer, "session_id": None})
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].url.path, "/v1/realtime/calls")
                self.assertTrue(calls[0].headers["content-type"].startswith("multipart/form-data;"))
                self.assertIn(b' name="sdp"', calls[0].content)
                self.assertIn(b' name="session"', calls[0].content)
                self.assertIn(b'"model":"configured-audio"', calls[0].content)
                self.assertNotIn(b"test-sentinel-not-real", calls[0].content)

    async def test_http_status_and_sdp_validation_remain_fail_closed(self):
        answer = "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"
        offer = "v=0\r\no=- 2 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"
        for status in (199, 202, 204, 300, 400, 429, 500):
            with self.subTest(status=status):
                provider, calls = await self.provider(status=status, text=answer)
                with self.assertRaisesRegex(ProviderFailure, "^provider_unavailable$"):
                    await provider.exchange_sdp(offer, "Saved simulated context only.")
                self.assertEqual(len(calls), 1)
        malformed = ((200, ""), (201, "not sdp"), (201, "v=0" + "x" * 65_534))
        for status, answer_text in malformed:
            with self.subTest(status=status, length=len(answer_text)):
                provider, calls = await self.provider(status=status, text=answer_text)
                with self.assertRaisesRegex(ProviderFailure, "^invalid_response$"):
                    await provider.exchange_sdp(offer, "Saved simulated context only.")
                self.assertEqual(len(calls), 1)
        for method in ("chat", "vision"):
            with self.subTest(method=method, status=201):
                provider, calls = await self.provider(text_payload("Saved simulated evidence."), status=201)
                with self.assertRaisesRegex(ProviderFailure, "^provider_unavailable$"):
                    if method == "chat":
                        await provider.chat("What changed?", {"market": {"symbol": "AAPL"}})
                    else:
                        await provider.vision("data:image/png;base64,AA==", {"symbol": "AAPL"})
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
