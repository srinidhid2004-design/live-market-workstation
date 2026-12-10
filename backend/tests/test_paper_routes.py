import asyncio
import hashlib
import json
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

import httpx

from app.main import create_app
from app.observations import ObservationStore
from app.paper_streams import COOKIE_NAME
from tests.paper_fixture import SOURCE, START, constructed_observation, fixture_evidence, seed_paper_fixture
from tests.test_market_feed import BrowserSocket, FakeFeed


class PaperRoutesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.database = folder / "paper.sqlite3"
        seed_paper_fixture(self.database)
        self.source = FakeFeed()
        self.now = START + timedelta(seconds=1)

    async def start(self, *, provider=True, database=None, paper=True):
        app = create_app(provider=self.source if provider else None, database_path=database or self.database,
            paper_database_path=self.database if paper else None, paper_market_mode="constructed", clock=lambda: self.now)
        await self.enterAsyncContext(app.router.lifespan_context(app))
        client = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver"))
        return app, client

    async def account(self, client, request_id="create-one", mode="constructed"):
        payload = {"request_id": request_id, "name": "Simulated practice", "initial_cash": "1000",
            "source": SOURCE, "data_mode": mode, "symbol": "AAPL"}
        if mode == "replay":
            payload.update(replay_start=START.isoformat(), replay_end=(START + timedelta(minutes=1)).isoformat())
        response = await client.post("/api/paper/accounts", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json(), payload

    async def basis(self, client, account, mode="market"):
        response = await client.get(f"/api/paper/accounts/{account['account_id']}", params={"mode": mode})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def submit(self, client, account, action, request_id, quantity=None, mode="market"):
        state = await self.basis(client, account, mode)
        self.assertIsNotNone(state["action_basis"], state)
        payload = {**state["action_basis"], "request_id": request_id, "action": action}
        if quantity is not None:
            payload["quantity"] = quantity
        response = await client.post(f"/api/paper/accounts/{account['account_id']}/actions", json=payload)
        return response, payload

    async def deliver(self, ordinal, price):
        event = constructed_observation(ordinal, price)
        self.now = event.received_at
        await self.source.send(event)

    async def test_http_sequence_persistence_exact_lookup_pagination_and_noops(self):
        app, client = await self.start()
        account, create_payload = await self.account(client)
        self.assertTrue(app.state.paper_streams.same_database)
        path = f"/api/paper/accounts/{account['account_id']}"
        response, original = await self.submit(client, account, "buy", "buy-one", 4)
        self.assertEqual((response.status_code, response.json()["outcome"]), (200, "pending"), response.text)
        self.assertEqual(response.json()["order"]["submitted_after_observation_id"], "1")
        pending, _ = await self.submit(client, account, "buy", "second-buy", 1)
        self.assertEqual((pending.status_code, pending.json()["detail"]["code"]), (409, "pending_order_exists"))
        before = self.database.read_bytes()
        for action in ("hold", "wait"):
            response = await client.post(path + "/actions", json={"request_id": "noop-" + action,
                "action": action, "context_id": account["context_id"], "symbol": "AAPL"})
            self.assertEqual((response.status_code, response.json()["outcome"]), (200, "unchanged"))
        self.assertEqual(self.database.read_bytes(), before)
        await self.deliver(1, 100)
        state = await self.basis(client, account)
        self.assertEqual((state["cash_dec"], state["quantity"], state["position_version"]), ("600", 4, 1))
        response, _ = await self.submit(client, account, "sell", "sell-one", 1)
        self.assertEqual(response.json()["outcome"], "pending")
        await self.deliver(2, 110)
        response, close_payload = await self.submit(client, account, "close", "close-one")
        self.assertNotIn("quantity", close_payload)
        self.assertEqual(response.json()["order"]["requested_quantity"], 3)
        await self.deliver(3, 105)
        response = await client.post(path + "/actions", json=original)
        self.assertEqual((response.status_code, response.json()["order"]["request_id"]), (200, "buy-one"))
        self.assertEqual(response.json()["fill"]["price_dec"], "100")
        conflict = await client.post(path + "/actions", json={**original, "quantity": 3})
        self.assertEqual((conflict.status_code, conflict.json()["detail"]["code"]), (409, "request_conflict"))
        lookup = await client.get(path + "/orders/by-request/buy-one")
        self.assertEqual(set(lookup.json()), {"order", "fill"})
        response, _ = await self.submit(client, account, "sell", "oversell", 1)
        self.assertEqual((response.status_code, response.json()["outcome"], response.json()["fill"]), (200, "rejected", None))
        state = await self.basis(client, account)
        self.assertEqual((state["cash_dec"], state["quantity"], state["realized_pnl"], state["position_version"]),
            ("1025", 0, {"numerator": "25", "denominator": "1"}, 3))
        page = (await client.get(path + "/fills?limit=2")).json()
        self.assertEqual(len(page["items"]), 2)
        self.assertIsNotNone(page["next_cursor"])
        self.assertEqual(len((await client.get(path + "/fills", params={"cursor": page["next_cursor"]})).json()["items"]), 1)
        retry_create = await client.post("/api/paper/accounts", json=create_payload)
        self.assertEqual(retry_create.json()["account_id"], account["account_id"])
        self.assertEqual((await client.get("/api/paper/accounts?creation_request_id=create-one")).json()["accounts"][0]["account_id"], account["account_id"])
        evidence = fixture_evidence(self.database)
        self.assertEqual((len(evidence["orders"]), len(evidence["fills"]), len(evidence["snapshots"])), (4, 3, 3))
        self.assertEqual(evidence["foreign_key_errors"], 0)
        cookie = client.cookies.get(COOKIE_NAME)
        self.assertIsNotNone(cookie)
        self.assertFalse(cookie in json.dumps(state))

    async def test_disabled_missing_v1_storage_all_seven_operations_503_without_writes(self):
        missing = self.database.parent / "missing.sqlite3"
        v1 = self.database.parent / "v1.sqlite3"
        ObservationStore(v1)
        for target in (None, missing, v1):
            before = target.read_bytes() if target and target.exists() else None
            app = create_app(paper_database_path=target)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
                for method, path in (("get", ""), ("post", ""), ("get", "/1"), ("post", "/1/actions"),
                    ("get", "/1/orders/by-request/test"), ("get", "/1/orders"), ("get", "/1/fills")):
                    response = await getattr(client, method)("/api/paper/accounts" + path)
                    self.assertEqual(response.status_code, 503, (method, path, response.text))
                    self.assertNotIn(str(self.database.parent), response.text)
            if before is not None:
                self.assertEqual(target.read_bytes(), before)
            elif target:
                self.assertFalse(target.exists())

    async def test_invalid_unknown_and_stale_requests_are_bounded(self):
        _, client = await self.start()
        account, payload = await self.account(client)
        path = f"/api/paper/accounts/{account['account_id']}"
        for query in ("?limit=0", "?limit=101", "?limit=1&limit=2", "?observation_id=999", "?mode=bad"):
            self.assertEqual((await client.get("/api/paper/accounts" + query)).status_code, 422)
        for identity in ("opaque", "99999", "0", "9" * 100):
            self.assertEqual((await client.get("/api/paper/accounts/" + identity)).status_code, 404)
        for cash in (1000.0, "NaN", "-1"):
            self.assertEqual((await client.post("/api/paper/accounts", json={**payload, "request_id": "bad-cash", "initial_cash": cash})).status_code, 422)
        for quantity in (True, 0, 1.5, 1_000_001):
            response, _ = await self.submit(client, account, "buy", "bad-qty", quantity)
            self.assertEqual(response.status_code, 422)
        state = await self.basis(client, account)
        for interval in ("bad", [], None):
            basis = {**state["action_basis"]["basis_context"], "interval": interval}
            fingerprint = hashlib.sha256(json.dumps(basis, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
            payload = {**state["action_basis"], "request_id": "bad-interval", "action": "buy", "quantity": 1,
                "basis_context": basis, "basis_context_hash": fingerprint}
            response = await client.post(path + "/actions", json=payload)
            self.assertEqual((response.status_code, response.json()["detail"]["code"]), (422, "invalid_basis"))
        response, original = await self.submit(client, account, "buy", "accepted", 1)
        self.assertEqual(response.status_code, 200)
        await self.deliver(1, 100)
        stale = {**original, "request_id": "stale"}
        response = await client.post(path + "/actions", json=stale)
        self.assertEqual((response.status_code, response.json()["detail"]["code"]), (409, "stale_position_version"))

    async def test_observer_failure_blocks_later_execution_and_new_acceptance(self):
        from unittest.mock import patch
        app, client = await self.start()
        account, _ = await self.account(client)
        response, original = await self.submit(client, account, "buy", "pending", 1)
        self.assertEqual(response.status_code, 200)
        with patch.object(app.state.paper_streams.store, "process_observation", side_effect=RuntimeError("private storage failure")):
            await self.deliver(1, 100)
        await self.deliver(2, 110)
        state = await self.basis(client, account)
        self.assertIsNone(state["action_basis"])
        self.assertEqual((state["quantity"], state["pending_order_count"]), (0, 1))
        response = await client.post(f"/api/paper/accounts/{account['account_id']}/actions", json=original)
        self.assertEqual((response.status_code, response.json()["outcome"]), (200, "pending"))

    async def test_correction_future_source_and_stale_receipt_do_not_inflate_execution_watermark(self):
        app, client = await self.start()
        original = replace(constructed_observation(1, 100), verified_event_id="verified")
        self.now = original.received_at
        await self.source.send(original)
        account, _ = await self.account(client)
        response, _ = await self.submit(client, account, "buy", "eligible-next", 4)
        self.assertEqual(response.json()["outcome"], "pending")
        correction = replace(original, price=10000, received_at=START + timedelta(seconds=12))
        future_source = replace(constructed_observation(20, 10000), received_at=START + timedelta(seconds=145))
        stale = replace(constructed_observation(2, 10000), received_at=START + timedelta(seconds=141))
        self.now = START + timedelta(seconds=210)
        for event in (correction, future_source, stale):
            await self.source.send(event)
            state = await self.basis(client, account)
            self.assertEqual((state["cash_dec"], state["quantity"], state["position_version"]), ("1000", 0, 0))
            self.assertEqual(app.state.paper_streams.market_price, 100)
            self.assertEqual(app.state.paper_streams.market_watermark, START + timedelta(seconds=10))
        # A valid arrival older than the feed's future-source maximum is still next executable.
        await self.source.send(constructed_observation(3, 105))
        state = await self.basis(client, account)
        self.assertEqual((state["cash_dec"], state["quantity"]), ("580", 4))
        self.assertEqual(app.state.market_feed._latest_source_time, START + timedelta(seconds=200))

    async def test_owned_market_restart_recovers_failed_arrival_without_using_later_price(self):
        from unittest.mock import patch
        app, client = await self.start()
        account, _ = await self.account(client)
        response, original = await self.submit(client, account, "buy", "recover-next", 1)
        self.assertEqual(response.status_code, 200)
        with patch.object(app.state.paper_streams.store, "process_observation", side_effect=RuntimeError("test rollback")):
            await self.deliver(1, 100)
        await self.deliver(2, 110)
        await app.state.market_feed.stop()
        self.source = FakeFeed()
        _, restarted = await self.start()
        state = await self.basis(restarted, account)
        self.assertEqual((state["cash_dec"], state["quantity"], state["last_processed_observation_id"]), ("900", 1, "3"))
        response = await restarted.post(f"/api/paper/accounts/{account['account_id']}/actions", json=original)
        self.assertEqual(response.json()["fill"]["price_dec"], "100")
        self.assertEqual(len(fixture_evidence(self.database)["fills"]), 1)

    async def test_market_acceptance_uses_restored_feed_prefix_not_future_database_maximum(self):
        archive = ObservationStore(self.database)
        archive.record(constructed_observation(1, 1))
        archive.record(constructed_observation(2, 2))
        app, client = await self.start()
        self.assertEqual(app.state.market_feed._observation_id, 1)
        account, _ = await self.account(client)
        response, _ = await self.submit(client, account, "buy", "after-owned-prefix", 4)
        self.assertEqual(response.json()["order"]["submitted_after_observation_id"], "1")
        self.assertEqual(app.state.paper_streams.market_price, 99)
        await self.deliver(3, 100)
        state = await self.basis(client, account)
        self.assertEqual((state["cash_dec"], state["quantity"]), ("600", 4))
        self.assertEqual(fixture_evidence(self.database)["fills"][0]["observation_id"], 4)

    async def test_preselection_chart_context_is_not_an_execution_event(self):
        from app.replay import ReplayArchive
        from app.replay_routes import Selection
        from app.paper_streams import owner_cookie
        store = ObservationStore(self.database)
        store.record(constructed_observation(1, 100))
        app, client = await self.start(provider=False)
        await client.get("/api/replay/coverage")
        start, end = START + timedelta(seconds=5), START + timedelta(minutes=1)
        cursor = ReplayArchive(self.database).load(SOURCE, "AAPL", start, end, "1m")
        selection = Selection(SOURCE, "AAPL", start.isoformat(), end.isoformat(), "1m", 4)
        execution = await app.state.paper_streams.replay_open(owner_cookie(client.cookies), selection, cursor)
        self.addAsyncCleanup(app.state.paper_streams.replay_close, execution)
        self.assertIsNone(cursor.observation)
        response = await client.post("/api/paper/accounts", json={"request_id": "seed-exclusion", "name": "Selected arrivals",
            "initial_cash": "1000", "source": SOURCE, "data_mode": "replay", "symbol": "AAPL",
            "replay_start": start.isoformat(), "replay_end": end.isoformat()})
        self.assertEqual(response.status_code, 201, response.text)
        account = response.json()
        state = await self.basis(client, account, "replay")
        basis = state["action_basis"]["basis_context"]
        self.assertIsNone(basis["observation_watermark"])
        self.assertFalse(basis["preselection_context_execution_eligible"])
        response, _ = await self.submit(client, account, "buy", "after-seed", 1, mode="replay")
        self.assertEqual(response.json()["outcome"], "pending")
        await app.state.paper_streams.replay_transition(execution, cursor.advance, arrival=True)
        state = await self.basis(client, account, "replay")
        self.assertEqual((state["cash_dec"], state["quantity"]), ("900", 1))
        self.assertEqual(fixture_evidence(self.database)["fills"][0]["observation_id"], 2)

    async def test_replay_cookie_revealed_prefix_reset_and_disconnect_retire_authority(self):
        store = ObservationStore(self.database)
        for ordinal, price in ((1, 100), (2, 110), (3, 105)):
            store.record(constructed_observation(ordinal, price))
        app, client = await self.start(provider=False)
        response = await client.get("/api/replay/coverage")
        self.assertEqual(response.status_code, 200)
        cookie = client.cookies.get(COOKIE_NAME)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        selection = urlencode({"source": SOURCE, "symbol": "AAPL", "start": START.isoformat(),
            "end": (START + timedelta(minutes=1)).isoformat(), "interval": "1m", "speed": "1"})
        async def correlated(scope, receive, send):
            scope = {**scope, "headers": [*scope["headers"], (b"cookie", (COOKIE_NAME + "=" + cookie).encode())]}
            await app(scope, receive, send)
        peer = BrowserSocket(correlated, selection, path="/api/replay/stream")
        self.addAsyncCleanup(peer.disconnect)
        self.assertEqual((await peer.receive())["type"], "websocket.accept")
        await peer.message("replay_status")
        peer.incoming.put_nowait({"type": "websocket.receive", "text": '{"action":"play"}'})
        frame = await peer.message("snapshot")
        self.assertEqual(frame["observation_id"], 1)
        peer.incoming.put_nowait({"type": "websocket.receive", "text": '{"action":"pause"}'})
        await peer.message("replay_status")
        account, _ = await self.account(client, mode="replay")
        response, original = await self.submit(client, account, "buy", "replay-buy", 4, mode="replay")
        self.assertEqual((response.status_code, response.json()["outcome"]), (200, "pending"), response.text)
        self.assertEqual(response.json()["order"]["submitted_after_observation_id"], "1")
        self.assertEqual((await self.basis(client, account, "replay"))["cash_dec"], "1000")
        peer.incoming.put_nowait({"type": "websocket.receive", "text": '{"action":"play","speed":4}'})
        frame = await peer.message("snapshot")
        self.assertEqual(frame["observation_id"], 2)
        peer.incoming.put_nowait({"type": "websocket.receive", "text": '{"action":"pause"}'})
        await peer.message("replay_status")
        state = await self.basis(client, account, "replay")
        self.assertEqual((state["quantity"], state["cash_dec"]), (4, "600"))
        peer.incoming.put_nowait({"type": "websocket.receive", "text": '{"action":"reset"}'})
        await peer.message("snapshot")
        self.assertIsNone((await self.basis(client, account, "replay"))["action_basis"])
        await peer.disconnect()
        response = await client.post(f"/api/paper/accounts/{account['account_id']}/actions", json=original)
        self.assertEqual((response.status_code, response.json()["outcome"]), (200, "filled"))
        self.assertFalse(cookie in response.text)

    async def test_default_replay_remains_read_only_without_cookie_or_account_binding(self):
        before = hashlib.sha256(self.database.read_bytes()).hexdigest()
        app, client = await self.start(provider=False)
        selection = urlencode({"source": SOURCE, "symbol": "AAPL", "start": START.isoformat(),
            "end": (START + timedelta(minutes=1)).isoformat(), "interval": "1m", "speed": "4"})
        peer = BrowserSocket(app, selection, path="/api/replay/stream")
        self.addAsyncCleanup(peer.disconnect)
        await peer.receive()
        await peer.message("replay_status")
        self.assertIsNone((await client.get("/api/paper/accounts?mode=replay")).json()["active_context"])
        await peer.disconnect()
        self.assertEqual(hashlib.sha256(self.database.read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
