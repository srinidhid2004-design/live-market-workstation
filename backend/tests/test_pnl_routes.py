import asyncio
import hashlib
import shutil
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import httpx

from app.main import create_app
from app.migrations import migrate_database
from app.observations import ObservationStore, UNIX_EPOCH
from app.paper_streams import owner_cookie
from app.replay import ReplayArchive
from app.replay_routes import Selection
from tests.paper_fixture import SOURCE, START, constructed_observation
from tests.test_market_feed import FakeFeed


class PnlRoutesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        source = folder / "constructed-source.sqlite3"
        ObservationStore(source).record(constructed_observation(0, 99))
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        self.database = folder / "pnl.sqlite3"
        shutil.copy2(source, self.database)
        self.assertEqual(hashlib.sha256(self.database.read_bytes()).hexdigest(), source_hash)
        migrate_database(self.database)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_hash)
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_hash))
        self.now = START + timedelta(seconds=1)
        self.source = FakeFeed()

    async def start(self, *, replay=False, paper=True):
        app = create_app(provider=None if replay else self.source, database_path=self.database,
            paper_database_path=self.database if paper else None, paper_market_mode="constructed", clock=lambda: self.now)
        await self.enterAsyncContext(app.router.lifespan_context(app))
        client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"))
        return app, client

    async def create(self, client, *, request_id="create", replay=False):
        payload = {"request_id": request_id, "name": "Simulated P&L", "source": SOURCE,
            "symbol": "AAPL", "data_mode": "replay" if replay else "constructed"}
        if replay:
            payload.update(replay_start=START.isoformat(), replay_end=(START + timedelta(minutes=1)).isoformat())
        response = await client.post("/api/paper/accounts", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def state(self, client, account, *, mode="market", interval="1m"):
        response = await client.get(f"/api/paper/accounts/{account['account_id']}", params={"mode": mode, "interval": interval})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def action(self, client, account, action, request_id, quantity=None, *, mode="market", interval="1m"):
        state = await self.state(client, account, mode=mode, interval=interval)
        payload = {**state["action_basis"], "action": action, "request_id": request_id}
        if quantity is not None:
            payload["quantity"] = quantity
        response = await client.post(f"/api/paper/accounts/{account['account_id']}/actions", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), payload

    @staticmethod
    def observation(seconds, price, *, received=None, event=None):
        stamp = START + timedelta(seconds=seconds)
        return replace(constructed_observation(0, price),
            source_timestamp=(stamp - UNIX_EPOCH) // timedelta(seconds=1),
            received_at=START + timedelta(seconds=seconds + 1 if received is None else received),
            verified_event_id=event)

    async def deliver(self, seconds, price, *, received=None, event=None):
        observation = self.observation(seconds, price, received=received, event=event)
        self.now = observation.received_at
        await self.source.send(observation)
        return observation

    async def complete(self, app, seconds):
        self.now = START + timedelta(seconds=seconds)
        await app.state.market_feed.refresh()

    async def history(self, client, account, query=""):
        response = await client.get(f"/api/paper/accounts/{account['account_id']}/pnl" + query)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def rows(self, table):
        with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            return [dict(row) for row in db.execute("SELECT * FROM " + table)]

    async def reference(self, app, client):
        account = await self.create(client)
        buy, buy_payload = await self.action(client, account, "buy", "buy", 4)
        self.assertEqual(buy["outcome"], "pending")
        await self.deliver(10, 100)
        await self.deliver(50, 110)
        self.assertEqual(len((await self.history(client, account))["items"]), 1)
        await self.complete(app, 60)
        await self.action(client, account, "sell", "sell", 1)
        await self.deliver(70, 110)
        await self.deliver(110, 95)
        await self.complete(app, 120)
        close, payload = await self.action(client, account, "close", "close")
        self.assertNotIn("quantity", payload)
        self.assertEqual(close["order"]["requested_quantity"], 3)
        await self.deliver(130, 105)
        return account, buy_payload

    async def test_five_row_http_history_exact_current_projection_and_reset_restart(self):
        app, client = await self.start()
        account, original_buy = await self.reference(app, client)
        path = f"/api/paper/accounts/{account['account_id']}"
        items = (await self.history(client, account))["items"]
        self.assertEqual([row["event_type"] for row in items],
            ["fill", "completed_candle", "fill", "completed_candle", "fill"])
        self.assertEqual([(row["cash_dec"], row["position_quantity"], row["market_value_dec"], row["equity_dec"])
            for row in items], [("600", 4, "400", "1000"), ("600", 4, "440", "1040"),
                ("710", 3, "330", "1040"), ("710", 3, "285", "995"), ("1025", 0, "0", "1025")])
        self.assertEqual([(row["realized_pnl"]["numerator"], row["unrealized_pnl"]["numerator"], row["total_pnl"]["numerator"])
            for row in items], [("0", "0", "0"), ("0", "40", "40"), ("10", "30", "40"),
                ("10", "-15", "-5"), ("25", "0", "25")])
        self.assertTrue(all(row["simulated"] and row["source"] == SOURCE for row in items))
        state = await self.state(client, account)
        self.assertEqual((state["cash_dec"], state["quantity"], state["position_version"], state["state_version"]), ("1025", 0, 3, 8))
        self.assertEqual((state["valuation"]["market_value_dec"], state["valuation"]["equity_dec"],
            state["valuation"]["unrealized_pnl"], state["valuation"]["total_pnl"]),
            ("0", "1025", {"numerator": "0", "denominator": "1"}, {"numerator": "25", "denominator": "1"}))
        self.assertEqual(len(self.rows("paper_orders")), 3)
        self.assertEqual(len(self.rows("paper_fills")), 3)
        self.assertEqual(len(self.rows("paper_pnl_snapshots")), 5)
        first = await self.history(client, account, "?limit=2")
        second = await self.history(client, account, "?limit=2&cursor=" + first["next_cursor"])
        third = await self.history(client, account, "?limit=2&cursor=" + second["next_cursor"])
        self.assertEqual(first["items"] + second["items"] + third["items"], items)
        self.assertIsNone(third["next_cursor"])
        observations = self.rows("observations")
        reset = {"request_id": "reset", "confirm": "archive_and_create", "name": "Fresh simulated account", "expected_state_version": 8}
        response = await client.post(path + "/reset", json=reset)
        self.assertEqual(response.status_code, 200, response.text)
        new = response.json()["account"]
        self.assertEqual(new["supersedes_account_id"], account["account_id"])
        self.assertNotEqual(new["context_id"], account["context_id"])
        self.assertEqual((new["state"], new["cash_dec"], new["quantity"], new["position_version"], new["state_version"]),
            ("active", "1000", 0, 0, 0))
        archived = await self.state(client, account)
        self.assertEqual((archived["state"], archived["state_version"], archived["action_basis"]), ("archived", 9, None))
        self.assertEqual((await self.history(client, account))["items"], items)
        self.assertEqual((await self.history(client, new))["items"], [])
        self.assertEqual(self.rows("observations"), observations)
        old_retry = await client.post(path + "/actions", json=original_buy)
        self.assertEqual(old_retry.json()["fill"]["fill_id"], "1")
        refused = await client.post(path + "/actions", json={**original_buy, "request_id": "archived-new-order"})
        self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (409, "account_archived"))
        self.assertEqual(len(self.rows("paper_orders")), 3)
        before = self.database.read_bytes()
        conflict = await client.post(path + "/reset", json={**reset, "name": "Changed"})
        self.assertEqual((conflict.status_code, conflict.json()["detail"]["code"]), (409, "request_conflict"))
        self.assertEqual(self.database.read_bytes(), before)
        await app.state.market_feed.stop()
        self.source = FakeFeed()
        _, restarted = await self.start()
        retry = await restarted.post(path + "/reset", json=reset)
        self.assertEqual((retry.status_code, retry.json()["account"]["account_id"]), (200, new["account_id"]))
        self.assertEqual((await self.history(restarted, account))["items"], items)
        self.assertEqual(len(self.rows("paper_fills")), 3)
        self.assertEqual(len(self.rows("paper_pnl_snapshots")), 5)
        self.assertEqual(len(self.rows("paper_accounts")), 2)

    async def test_no_client_heartbeat_completion_duplicate_and_older_correction(self):
        app, client = await self.start()
        account = await self.create(client)
        await self.action(client, account, "buy", "buy", 4)
        await self.deliver(10, 100)
        await self.deliver(50, 110, event="latest-first")
        self.assertEqual(app.state.market_feed.client_count, 0)
        await self.complete(app, 60)
        self.assertEqual(len((await self.history(client, account))["items"]), 2)
        before = self.database.read_bytes()
        await self.complete(app, 61)
        self.assertEqual(self.database.read_bytes(), before)
        await self.deliver(50, 112, received=62, event="latest-first")
        self.assertEqual(len((await self.history(client, account))["items"]), 3)
        self.assertEqual((await self.state(client, account))["valuation"]["valuation_price_dec"], "112")
        await self.deliver(110, 95, event="latest-second")
        await self.complete(app, 120)
        latest = await self.state(client, account)
        self.assertEqual(latest["valuation"]["valuation_price_dec"], "95")
        before_count, before_version = len(self.rows("paper_pnl_snapshots")), latest["state_version"]
        await self.deliver(50, 120, received=121, event="latest-first")
        unchanged = await self.state(client, account)
        self.assertEqual((len(self.rows("paper_pnl_snapshots")), unchanged["state_version"]), (before_count, before_version))
        self.assertEqual(unchanged["valuation"]["valuation_time_utc"], latest["valuation"]["valuation_time_utc"])
        await self.deliver(110, 96, received=122, event="latest-second")
        changed = await self.state(client, account)
        self.assertEqual((changed["valuation"]["valuation_price_dec"], changed["position_version"]), ("96", 1))
        self.assertEqual(len(self.rows("paper_pnl_snapshots")), before_count + 1)
        self.assertEqual(len(self.rows("paper_fills")), 1)

    async def test_valuation_uses_owned_prefix_not_unrevealed_database_rows(self):
        app, client = await self.start()
        account = await self.create(client)
        await self.action(client, account, "buy", "buy", 4)
        await self.deliver(10, 100)
        await self.deliver(50, 110)
        ObservationStore(self.database).record(self.observation(55, 999))
        self.assertEqual(app.state.market_feed._observation_id, 3)
        await self.complete(app, 60)
        items = (await self.history(client, account))["items"]
        self.assertEqual((len(items), items[-1]["valuation_price_dec"], items[-1]["observed_prefix_id"]), (2, "110", "3"))

    async def test_new_endpoints_validate_pagination_reset_confirmation_and_storage(self):
        _, client = await self.start()
        account = await self.create(client)
        path = f"/api/paper/accounts/{account['account_id']}"
        before = self.database.read_bytes()
        for query in ("?limit=0", "?limit=101", "?limit=true", "?cursor=0", "?cursor=bad", "?limit=1&limit=2", "?observation_id=99"):
            self.assertEqual((await client.get(path + "/pnl" + query)).status_code, 422)
        self.assertEqual((await client.get("/api/paper/accounts/99999/pnl")).status_code, 404)
        reset = {"request_id": "reset", "confirm": "archive_and_create", "name": "New", "expected_state_version": 0}
        for change in ({"confirm": True}, {"confirm": "delete"}, {"expected_state_version": True},
                       {"name": ""}, {"initial_cash": "NaN"}, {"initial_cash": 1000.0}, {"path": "not-accepted"}):
            response = await client.post(path + "/reset", json={**reset, **change})
            self.assertEqual(response.status_code, 422, response.text)
        stale = await client.post(path + "/reset", json={**reset, "expected_state_version": 1})
        self.assertEqual((stale.status_code, stale.json()["detail"]["code"]), (409, "stale_state_version"))
        self.assertEqual(self.database.read_bytes(), before)
        disabled = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=disabled), base_url="http://testserver") as offline:
            self.assertEqual((await offline.get(path + "/pnl")).status_code, 503)
            self.assertEqual((await offline.post(path + "/reset")).status_code, 503)

    async def test_view_interval_does_not_change_durable_valuation_context(self):
        app, client = await self.start()
        account = await self.create(client)
        await self.action(client, account, "buy", "buy", 4)
        await self.deliver(10, 100)
        await self.deliver(50, 110)
        before = self.database.read_bytes()
        viewed = await self.state(client, account, interval="5m")
        self.assertEqual(viewed["valuation"]["valuation_interval"], "1m")
        self.assertEqual(self.database.read_bytes(), before)
        await self.complete(app, 60)
        item = (await self.history(client, account))["items"][-1]
        self.assertEqual((item["event_type"], item["interval"]), ("completed_candle", "1m"))

    async def replay_session(self, app, client):
        await client.get("/api/replay/coverage")
        selection = Selection(SOURCE, "AAPL", START.isoformat(), (START + timedelta(minutes=1)).isoformat(), "1m", 4)
        cursor = ReplayArchive(self.database).load(SOURCE, "AAPL", START, START + timedelta(minutes=1), "1m")
        session = await app.state.paper_streams.replay_open(owner_cookie(client.cookies), selection, cursor)
        self.addAsyncCleanup(app.state.paper_streams.replay_close, session)
        return session, cursor

    async def test_replay_completion_marks_only_revealed_context_then_reset_replaces_attachment(self):
        archive = ObservationStore(self.database)
        for seconds, price in ((10, 100), (50, 110)):
            archive.record(self.observation(seconds, price))
        # This stored correction is outside the selection and must remain hidden.
        archive.record(self.observation(50, 999, received=120))
        app, client = await self.start(replay=True)
        session, cursor = await self.replay_session(app, client)
        await app.state.paper_streams.replay_transition(session, cursor.advance, arrival=True)
        account = await self.create(client, replay=True)
        await self.action(client, account, "buy", "replay-buy", 4, mode="replay")
        await app.state.paper_streams.replay_transition(session, cursor.advance, arrival=True)
        await app.state.paper_streams.replay_transition(session, cursor.advance, arrival=True)
        self.assertEqual(len((await self.history(client, account))["items"]), 1)
        await app.state.paper_streams.replay_transition(session, cursor.complete)
        items = (await self.history(client, account))["items"]
        self.assertEqual((len(items), items[-1]["valuation_price_dec"], items[-1]["observed_prefix_id"]), (2, "110", "3"))
        await app.state.paper_streams.replay_transition(session, cursor.reset, reset=True)
        self.assertNotIn(account["context_id"], app.state.paper_streams.attachments)
        old = await self.state(client, account, mode="replay")
        reset = {"request_id": "replay-reset", "confirm": "archive_and_create", "name": "New replay account", "expected_state_version": old["state_version"]}
        response = await client.post(f"/api/paper/accounts/{account['account_id']}/reset", json=reset)
        self.assertEqual(response.status_code, 200, response.text)
        new = response.json()["account"]
        self.assertEqual(app.state.paper_streams.attachments.get(new["context_id"]), session.epoch)
        self.assertNotIn(account["context_id"], app.state.paper_streams.attachments)
        self.assertIsNone(new["last_processed_observation_id"])
        self.assertEqual((await self.history(client, account))["items"], items)
        self.assertEqual((await self.history(client, new))["items"], [])

    async def test_reset_rollback_keeps_replay_pending_and_attachment_map_unchanged(self):
        archive = ObservationStore(self.database)
        archive.record(self.observation(10, 100))
        app, client = await self.start(replay=True)
        session, cursor = await self.replay_session(app, client)
        await app.state.paper_streams.replay_transition(session, cursor.advance, arrival=True)
        account = await self.create(client, replay=True)
        await self.action(client, account, "buy", "pending", 1, mode="replay")
        state = await self.state(client, account, mode="replay")
        payload = {"request_id": "rollback-reset", "confirm": "archive_and_create", "name": "Replacement", "expected_state_version": state["state_version"]}
        before, attachments = self.database.read_bytes(), dict(app.state.paper_streams.attachments)
        with patch.object(app.state.paper_streams.store, "_before_commit", side_effect=RuntimeError("injected reset rollback")):
            response = await client.post(f"/api/paper/accounts/{account['account_id']}/reset", json=payload)
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(app.state.paper_streams.attachments, attachments)
        self.assertEqual(len(self.rows("paper_accounts")), 1)
        response = await client.post(f"/api/paper/accounts/{account['account_id']}/reset", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        order = self.rows("paper_orders")[0]
        self.assertEqual((order["status"], order["rejection_code"]), ("cancelled", "account_reset"))
        self.assertEqual(len(app.state.paper_streams.attachments), 1)
        self.assertEqual(self.rows("paper_fills"), [])

    async def test_cancelled_reset_drains_commit_and_new_replay_attachment_before_return(self):
        archive = ObservationStore(self.database)
        archive.record(self.observation(10, 100))
        app, client = await self.start(replay=True)
        session, cursor = await self.replay_session(app, client)
        await app.state.paper_streams.replay_transition(session, cursor.advance, arrival=True)
        account = await self.create(client, replay=True)
        await self.action(client, account, "buy", "pending-before-reset", 1, mode="replay")
        current = await self.state(client, account, mode="replay")
        payload = {"request_id": "cancelled-reset", "confirm": "archive_and_create", "name": "Recovered reset",
            "expected_state_version": current["state_version"]}
        committed, release = Event(), Event()
        original = app.state.paper_streams.store.reset

        def after_commit(*args):
            result = original(*args)
            if args[2] is not None:
                committed.set()
                if not release.wait(3):
                    raise AssertionError("The owned reset test gate did not release.")
            return result

        path = f"/api/paper/accounts/{account['account_id']}/reset"
        with patch.object(app.state.paper_streams.store, "reset", side_effect=after_commit):
            request = asyncio.create_task(client.post(path, json=payload))
            try:
                self.assertTrue(await asyncio.to_thread(committed.wait, 3))
                request.cancel()
                await asyncio.sleep(0)
                request.cancel()
                await asyncio.sleep(0)
                self.assertTrue(app.state.paper_streams.lock.locked())
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(request, timeout=3)
        lookup = await client.get("/api/paper/accounts", params={"mode": "replay", "creation_request_id": payload["request_id"]})
        self.assertEqual(lookup.status_code, 200, lookup.text)
        new = lookup.json()["accounts"][0]
        self.assertEqual(app.state.paper_streams.attachments.get(new["context_id"]), session.epoch)
        self.assertNotIn(account["context_id"], app.state.paper_streams.attachments)
        self.assertIsNotNone((await self.state(client, new, mode="replay"))["action_basis"])
        before = self.database.read_bytes()
        retry = await client.post(path, json=payload)
        self.assertEqual((retry.status_code, retry.json()["account"]["account_id"]), (200, new["account_id"]))
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(len(self.rows("paper_accounts")), 2)
        self.assertEqual((self.rows("paper_orders")[0]["status"], self.rows("paper_orders")[0]["rejection_code"]),
            ("cancelled", "account_reset"))
        self.assertEqual(self.rows("paper_fills"), [])

    async def test_cancelled_creation_drains_commit_and_replay_attachment_before_return(self):
        ObservationStore(self.database).record(self.observation(10, 100))
        app, client = await self.start(replay=True)
        session, cursor = await self.replay_session(app, client)
        await app.state.paper_streams.replay_transition(session, cursor.advance, arrival=True)
        payload = {"request_id": "cancelled-create", "name": "Recovered creation", "source": SOURCE,
            "symbol": "AAPL", "data_mode": "replay", "replay_start": START.isoformat(),
            "replay_end": (START + timedelta(minutes=1)).isoformat()}
        committed, release = Event(), Event()
        original = app.state.paper_streams.store.create_account

        def after_commit(*args):
            result = original(*args)
            if args[1] is not None:
                committed.set()
                if not release.wait(3):
                    raise AssertionError("The owned creation test gate did not release.")
            return result

        with patch.object(app.state.paper_streams.store, "create_account", side_effect=after_commit):
            request = asyncio.create_task(client.post("/api/paper/accounts", json=payload))
            try:
                self.assertTrue(await asyncio.to_thread(committed.wait, 3))
                request.cancel()
                await asyncio.sleep(0)
                self.assertTrue(app.state.paper_streams.lock.locked())
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(request, timeout=3)
        lookup = await client.get("/api/paper/accounts", params={"mode": "replay", "creation_request_id": payload["request_id"]})
        self.assertEqual(lookup.status_code, 200, lookup.text)
        account = lookup.json()["accounts"][0]
        self.assertEqual(app.state.paper_streams.attachments.get(account["context_id"]), session.epoch)
        self.assertIsNotNone((await self.state(client, account, mode="replay"))["action_basis"])
        before = self.database.read_bytes()
        retry = await client.post("/api/paper/accounts", json=payload)
        self.assertEqual((retry.status_code, retry.json()["account_id"]), (201, account["account_id"]))
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(len(self.rows("paper_accounts")), 1)
        self.assertEqual(self.rows("paper_orders"), [])


if __name__ == "__main__":
    unittest.main()
