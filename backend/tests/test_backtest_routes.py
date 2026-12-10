"""HTTP regressions over disposable, explicitly migrated backtest copies."""

import asyncio
import hashlib
import json
import shutil
import sqlite3
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.main import create_app
from app.migrations import migrate_database
from app.observations import ObservationStore
from tests.backtest_fixture import dataset_payload


NOW = datetime(2026, 11, 9, 21, tzinfo=UTC)


class BacktestRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.source = self.folder / "constructed-source.sqlite3"
        ObservationStore(self.source)
        self.source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.database = self.folder / "backtest.sqlite3"
        shutil.copy2(self.source, self.database)
        self.assertEqual(hashlib.sha256(self.database.read_bytes()).hexdigest(), self.source_hash)
        migrate_database(self.database)
        self.app = create_app(backtest_database_path=self.database, clock=lambda: NOW)
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.source_hash))

    async def client(self, app=None):
        return await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app or self.app), base_url="http://testserver"))

    async def imported(self, client):
        response = await client.post("/api/backtests/datasets/import", json=dataset_payload())
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    @staticmethod
    def request(dataset, **changes):
        return {"request_id": str(uuid4()), "dataset_id": dataset["dataset_id"],
            "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
            "short_window": 2, "long_window": 3, "initial_cash": "1000", "entry_quantity": 4,
            "fee": "0", "slippage": "0", **changes}

    def rows(self, table):
        with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            return db.execute("SELECT * FROM " + table).fetchall()

    def counts(self):
        tables = ("historical_datasets", "historical_candles", "backtest_runs", "backtest_decisions",
            "backtest_orders", "backtest_fills", "backtest_equity_points")
        return tuple(len(self.rows(table)) for table in tables)

    async def test_disabled_missing_and_v1_storage_are_unavailable_without_creation_or_migration(self):
        cases = [create_app(), create_app(backtest_database_path=self.folder / "absent.sqlite3"),
            create_app(backtest_database_path=self.source)]
        endpoints = [("GET", "/api/backtests/datasets"), ("POST", "/api/backtests/datasets/import"),
            ("GET", "/api/backtests"), ("POST", "/api/backtests"), ("GET", "/api/backtests/1"),
            *[("GET", "/api/backtests/1/" + kind) for kind in ("candles", "decisions", "orders", "fills", "equity")]]
        for app in cases:
            client = await self.client(app)
            self.assertIsNone(app.state.backtest_store)
            self.assertEqual((await client.get("/api/health")).json(), {"status": "healthy"})
            for method, path in endpoints:
                response = await client.request(method, path, json={} if method == "POST" else None)
                self.assertEqual(response.status_code, 503, (method, path, response.text))
                self.assertEqual(response.json()["detail"]["code"], "storage_unavailable")
        self.assertFalse((self.folder / "absent.sqlite3").exists())
        self.assertEqual(self.counts(), (0, 0, 0, 0, 0, 0, 0))

    async def test_constructed_import_and_run_are_persisted_and_request_lookup_is_idempotent(self):
        client = await self.client()
        self.assertEqual((await client.get("/api/backtests/datasets")).json()["items"], [])
        dataset = await self.imported(client)
        repeated = await self.imported(client)
        self.assertEqual(repeated, dataset)
        payload = self.request(dataset)
        first = await client.post("/api/backtests", json=payload)
        self.assertEqual(first.status_code, 201, first.text)
        run = first.json()
        self.assertEqual(run["status"], "completed")
        self.assertEqual(self.counts(), (1, 11, 1, 11, 4, 3, 11))
        repeated = await client.post("/api/backtests", json=payload)
        self.assertEqual(repeated.status_code, 201, repeated.text)
        self.assertEqual(repeated.json(), run)
        saved = await client.get("/api/backtests", params={"dataset_id": dataset["dataset_id"], "request_id": payload["request_id"]})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["items"], [run])
        self.assertEqual((await client.get("/api/backtests/" + run["run_id"])).json(), run)
        before = self.counts()
        conflict = await client.post("/api/backtests", json={**payload, "entry_quantity": 5})
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(self.counts(), before)
        restart = await self.client(create_app(backtest_database_path=self.database, clock=lambda: NOW))
        self.assertEqual((await restart.get("/api/backtests/" + run["run_id"])).json(), run)
        self.assertEqual((await restart.post("/api/backtests", json=payload)).json(), run)
        self.assertEqual((await restart.post("/api/backtests/datasets/import", json=dataset_payload())).json(), dataset)
        self.assertEqual(self.counts(), before)

    async def test_all_result_pages_are_bounded_and_tied_to_the_saved_run(self):
        client = await self.client()
        dataset = await self.imported(client)
        run = (await client.post("/api/backtests", json=self.request(dataset))).json()
        for kind, count in (("candles", 11), ("decisions", 11), ("orders", 4), ("fills", 3), ("equity", 11)):
            rows, cursor = [], None
            while True:
                response = await client.get(f"/api/backtests/{run['run_id']}/{kind}",
                    params={"limit": "2", **({"cursor": cursor} if cursor is not None else {})})
                self.assertEqual(response.status_code, 200, response.text)
                page = response.json()
                self.assertEqual(page["run_id"], run["run_id"])
                self.assertLessEqual(len(page["items"]), 2)
                rows.extend(page["items"])
                cursor = page["next_cursor"]
                if cursor is None:
                    break
                self.assertLessEqual(len(rows), count)
            self.assertEqual(len(rows), count)
        candles = (await client.get(f"/api/backtests/{run['run_id']}/candles")).json()
        self.assertEqual(candles["dataset_id"], dataset["dataset_id"])
        self.assertTrue(all(item["run_id"] == run["run_id"] for item in candles["items"]))
        self.assertEqual(candles["items"][0]["open_dec"], "12")
        self.assertEqual(candles["items"][0]["chart_open"], 12.0)
        self.assertTrue(candles["items"][0]["is_complete"])
        for path in ("/api/backtests/datasets", "/api/backtests", f"/api/backtests/{run['run_id']}/candles",
                f"/api/backtests/{run['run_id']}/equity"):
            for query in ("limit=0", "limit=101", "limit=true", "limit=1.5", "limit=1&limit=2",
                    "cursor=-1", "cursor=9223372036854775808", "url=unsupported", "x=" + "a" * 2049):
                response = await client.get(path + "?" + query)
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual((await client.get(f"/api/backtests/{run['run_id']}?limit=1")).status_code, 422)

    async def test_invalid_json_extra_path_inputs_and_nonfinite_constants_commit_nothing(self):
        client = await self.client()
        for path in ("/api/backtests", "/api/backtests/datasets/import"):
            for raw in ("null", "[]", '{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}', "{invalid"):
                response = await client.post(path, content=raw)
                self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual((await client.post(path + "?path=unsupported", json={})).status_code, 422)
        for key in ("path", "url", "sql", "database_filename"):
            response = await client.post("/api/backtests/datasets/import", json={**dataset_payload(), key: "unsupported"})
            self.assertEqual(response.status_code, 422, response.text)
        for field, value in (("origin_type", "historical_yahoo"), ("symbol", "OTHER"), ("interval", "2m")):
            response = await client.post("/api/backtests/datasets/import", json={**dataset_payload(), field: value})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.counts(), (0, 0, 0, 0, 0, 0, 0))

    async def test_invalid_settings_identity_and_unknown_ids_have_safe_statuses(self):
        client = await self.client()
        dataset = await self.imported(client)
        for changes in ({"short_window": True}, {"short_window": 0}, {"short_window": 2.5},
                {"long_window": 2}, {"long_window": 501}, {"initial_cash": "0"},
                {"initial_cash": "1000000001"}, {"entry_quantity": False}, {"entry_quantity": 0},
                {"entry_quantity": 1.5}, {"entry_quantity": 1000001}, {"fee": "1"},
                {"slippage": "1"}, {"request_id": "bad-id"}, {"dataset_id": "bad-id"},
                {"fill_price": "8"}, {"paper_account_id": "1"}):
            response = await client.post("/api/backtests", json=self.request(dataset, **changes))
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.counts(), (1, 11, 0, 0, 0, 0, 0))
        for path in ("/api/backtests/999", *["/api/backtests/999/" + kind for kind in ("candles", "decisions", "orders", "fills", "equity")]):
            response = await client.get(path)
            self.assertEqual(response.status_code, 404, response.text)
            self.assertEqual(response.json()["detail"]["code"], "not_found")
        self.assertEqual((await client.get("/api/backtests/not-an-id")).status_code, 422)
        self.assertEqual((await client.get("/api/backtests?request_id=bad-id")).status_code, 422)

    async def test_body_limits_and_unexpected_errors_are_safe_without_partial_import(self):
        client = await self.client()
        with patch("app.backtest_routes.MAX_IMPORT_BODY_BYTES", 64), patch("app.backtest_routes.MAX_RUN_BODY_BYTES", 64):
            for path in ("/api/backtests/datasets/import", "/api/backtests"):
                self.assertEqual((await client.post(path, content=json.dumps({"value": "x" * 65}))).status_code, 422)
        with patch.object(self.app.state.backtest_store, "datasets", side_effect=RuntimeError("SELECT private diagnostic FROM hidden")):
            response = await client.get("/api/backtests/datasets")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], {"code": "storage_unavailable", "message": "Simulated backtest storage is unavailable."})
        self.assertNotIn("SELECT", response.text)
        self.assertEqual(self.counts(), (0, 0, 0, 0, 0, 0, 0))

    async def test_cancelled_http_run_finishes_the_owned_transaction_and_same_id_recovers(self):
        # Enable the existing BaseHTTPMiddleware path too, exercising AnyIO level cancellation.
        app = create_app(backtest_database_path=self.database, paper_database_path=self.database, clock=lambda: NOW)
        client = await self.client(app)
        dataset = await self.imported(client)
        payload = self.request(dataset)
        started, release, finished = Event(), Event(), Event()
        original = app.state.backtest_store.run

        def delayed(*args, **kwargs):
            started.set()
            if not release.wait(5):
                raise RuntimeError("The controlled test operation was not released.")
            try:
                return original(*args, **kwargs)
            finally:
                finished.set()

        with patch.object(app.state.backtest_store, "run", delayed):
            task = asyncio.create_task(client.post("/api/backtests", json=payload))
            try:
                async with asyncio.timeout(5):
                    while not started.is_set():
                        await asyncio.sleep(0)
                task.cancel()
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(finished.is_set())
        retry = await client.post("/api/backtests", json=payload)
        self.assertEqual(retry.status_code, 201, retry.text)
        self.assertEqual(retry.json()["status"], "completed")
        self.assertEqual(self.counts(), (1, 11, 1, 11, 4, 3, 11))
