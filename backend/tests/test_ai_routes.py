"""Integrated fake-provider checks for every Part 4.3 capability."""

import base64
import json
import shutil
import struct
import unittest
import zlib
from pathlib import Path
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from app.ai_provider import DeterministicAIProvider
from app.backtest_store import BacktestStore
from app.main import create_app
from tests.ai_fixture import LocalExecutionSource, SOURCE, create_ai_fixture, execution_observation


def png_data_url():
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff)
    raw = b"\x89PNG\r\n\x1a\n"
    raw += chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
    raw += chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"))
    raw += chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(raw).decode(), raw


class AIRouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        backend = Path(__file__).resolve().parents[1]
        self.folder = backend / ("backtest-smoke-ai-" + uuid4().hex)
        self.folder.mkdir()
        self.database = self.folder / "constructed.sqlite"
        created = create_ai_fixture(self.database)
        self.run_id = created["run_id"]
        decisions = []
        store, cursor = BacktestStore(self.database), None
        while True:
            page = store.decisions(self.run_id, limit=100, cursor=cursor)
            decisions.extend(page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
        self.up = next(item["candle_index"] for item in decisions if item["signal"] == "up")
        self.down = next(item["candle_index"] for item in decisions if item["signal"] == "down")
        self.source = LocalExecutionSource(self.database)
        self.provider = DeterministicAIProvider()
        self.app = create_app(provider=self.source, database_path=self.database,
            paper_database_path=self.database, backtest_database_path=self.database,
            paper_market_mode="constructed", clock=lambda: self.source.now, ai_provider=self.provider)
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")
        response = await self.client.post("/api/paper/accounts", json={
            "request_id": "ai-account-" + uuid4().hex, "name": "AI fixture account",
            "initial_cash": "1000", "source": SOURCE, "data_mode": "constructed", "symbol": "AAPL",
        })
        self.assertEqual(response.status_code, 201, response.text)
        self.account = response.json()

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)
        shutil.rmtree(self.folder)

    async def context(self, index):
        response = await self.client.get("/api/ai/context", params={
            "account_id": self.account["account_id"], "run_id": self.run_id, "candle_index": index,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def cycle(self, index, context, request_id=None):
        return await self.client.post("/api/ai/bot-cycles", json={
            "request_id": request_id or str(uuid4()), "context_version": context["context_version"],
            "account_id": self.account["account_id"], "run_id": self.run_id, "candle_index": index,
        })

    async def evidence(self):
        state = (await self.client.get(f"/api/paper/accounts/{self.account['account_id']}")).json()
        orders = (await self.client.get(f"/api/paper/accounts/{self.account['account_id']}/orders")).json()["items"]
        fills = (await self.client.get(f"/api/paper/accounts/{self.account['account_id']}/fills")).json()["items"]
        return state, orders, fills

    async def test_context_buy_duplicate_and_next_eligible_fill_reuse_paper_path(self):
        context = await self.context(self.up)
        self.assertEqual(context["context"]["market"]["source_label"], "Injected historical provider fixture")
        self.assertEqual(context["context"]["market"]["data_mode"], "injected_historical_fixture")
        self.assertEqual(context["context"]["sma"]["signal"], "upward")
        self.assertTrue(context["context"]["market"]["is_complete"])
        request_id = str(uuid4())
        response = await self.cycle(self.up, context, request_id)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual((result["model_decision"]["decision"], result["validation_outcome"]), ("buy", "accepted"))
        self.assertEqual((result["paper_outcome"], result["fill"]), ("pending", None))
        state, orders, fills = await self.evidence()
        self.assertEqual((state["quantity"], len(orders), len(fills)), (0, 1, 0))

        duplicate = (await self.cycle(self.up, context, request_id)).json()
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual((duplicate["action"], duplicate["validation_outcome"], duplicate["skip_reason"]),
            ("skipped", "skipped", "duplicate_request"))
        self.assertEqual(len([call for call in self.provider.calls if call["capability"] == "decision"]), 1)
        state, orders, fills = await self.evidence()
        self.assertEqual((state["quantity"], len(orders), len(fills)), (0, 1, 0))

        observation = execution_observation(0, 100)
        self.source.now = observation.received_at
        await self.source.events.put(observation)
        for _ in range(100):
            state, orders, fills = await self.evidence()
            if fills:
                break
            await __import__("asyncio").sleep(0.01)
        self.assertEqual((state["quantity"], state["cash_dec"], len(orders), len(fills)), (1, "900", 1, 1))
        self.assertGreater(int(fills[0]["observation_id"]), int(orders[0]["submitted_after_observation_id"] or 0))
        filled_duplicate = (await self.cycle(self.up, context, request_id)).json()
        self.assertEqual((filled_duplicate["action"], filled_duplicate["skip_reason"],
            filled_duplicate["resulting_simulated_account"]["quantity"]), ("skipped", "duplicate_request", 1))
        self.assertEqual(len((await self.evidence())[1]), 1)

    async def test_disagreement_stale_invalid_and_timeout_skip_without_account_change(self):
        before = await self.evidence()
        down = await self.context(self.down)
        self.provider.forced_decision = {"decision": "buy", "explanation": "Forced disagreement.", "confidence": 0.8}
        disagreement = (await self.cycle(self.down, down)).json()
        self.assertEqual((disagreement["action"], disagreement["skip_reason"]),
            ("skipped", "model_signal_disagreement"))
        self.assertEqual(await self.evidence(), before)

        calls = len(self.provider.calls)
        stale = await self.client.post("/api/ai/bot-cycles", json={
            "request_id": str(uuid4()), "context_version": "0" * 64,
            "account_id": self.account["account_id"], "run_id": self.run_id, "candle_index": self.up,
        })
        self.assertEqual((stale.status_code, stale.json()["skip_reason"]), (200, "stale_context"))
        self.assertEqual(len(self.provider.calls), calls)
        self.assertEqual(await self.evidence(), before)

        up = await self.context(self.up)
        self.provider.forced_decision = {"decision": "wait", "explanation": "invalid", "confidence": 1}
        invalid = (await self.cycle(self.up, up)).json()
        self.assertEqual((invalid["skip_reason"], invalid["failure_code"]), ("model_unavailable", "invalid_response"))
        self.provider.forced_decision = None
        self.provider.failures["decision"] = "provider_timeout"
        timeout = (await self.cycle(self.up, up)).json()
        self.assertEqual((timeout["skip_reason"], timeout["failure_code"]), ("model_unavailable", "provider_timeout"))
        self.assertEqual(await self.evidence(), before)

    async def test_chat_actual_png_vision_and_audio_failure_are_read_only(self):
        before = await self.evidence()
        selection = {"account_id": self.account["account_id"], "run_id": self.run_id, "candle_index": self.up}
        chat = await self.client.post("/api/ai/chat", json={**selection,
            "question": "What do the saved SMA and simulated account show?"})
        self.assertEqual((chat.status_code, chat.json()["status"]), (200, "completed"))
        self.assertTrue(chat.json()["read_only"])
        self.assertLessEqual(len(chat.json()["grounding"]["recent_orders"]), 5)

        image_url, image_bytes = png_data_url()
        vision = await self.client.post("/api/ai/vision", json={**selection, "image_data_url": image_url,
            "metadata": {"symbol": "AAPL", "interval": "1d", "source": "yahoo_finance",
                "data_mode": "historical_static", "cutoff": "2025-02-01T00:00:00Z",
                "short_window": 5, "long_window": 20}})
        self.assertEqual((vision.status_code, vision.json()["status"]), (200, "completed"))
        self.assertEqual(vision.json()["metadata"]["image"]["byte_length"], len(image_bytes))
        vision_call = next(call for call in self.provider.calls if call["capability"] == "vision")
        self.assertEqual(base64.b64decode(vision_call["payload"]["image_data_url"].split(",", 1)[1]), image_bytes)

        self.provider.failures["audio"] = "provider_unavailable"
        audio = await self.client.post("/api/ai/audio/session", json={**selection,
            "sdp": "v=0\r\no=test 0 0 IN IP4 127.0.0.1\r\ns=test\r\nt=0 0\r\n"})
        self.assertEqual((audio.status_code, audio.json()["status"], audio.json()["failure_code"]),
            (200, "failed", "provider_unavailable"))
        self.assertTrue(audio.json()["read_only"])
        self.assertEqual(await self.evidence(), before)

    async def test_default_unconfigured_app_never_calls_external_provider(self):
        app = create_app()
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                status = (await client.get("/api/ai/status")).json()
                self.assertEqual(status["provider_state"], "unavailable")
                response = await client.post("/api/ai/decision", json={"account_id": "1"})
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("OPENAI_API_KEY", response.text)


if __name__ == "__main__":
    unittest.main()
