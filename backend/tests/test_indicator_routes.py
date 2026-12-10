import hashlib
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import httpx

from app.indicators import candle_fingerprint
from app.main import create_app
from app.observations import UNIX_EPOCH, Observation
from app.replay import ReplayArchive, ReplayUnavailable
from tests.replay_fixture import END, SOURCE_NAME, START, seed_replay_fixture
from tests.test_market_feed import Clock, FakeFeed, OPEN


NOW = datetime(2026, 11, 9, 21, tzinfo=UTC)


def reference_history(*, forming: bool = False) -> dict:
    candles, metadata = [], []
    values = (13, 10, 7, 13, 19, 7, 1, 999_999) if forming else (13, 10, 7, 13, 19, 7, 1)
    for index, close in enumerate(values):
        timestamp = (OPEN + timedelta(minutes=index)).isoformat().replace("+00:00", "Z")
        candles.append({
            "timestamp": timestamp, "open": close, "high": close, "low": close, "close": close, "volume": None,
        })
        metadata.append({
            "timestamp": timestamp, "coverage": "partial" if index == 2 else "full",
            "observed_minutes": 1, "expected_minutes": 2 if index == 2 else 1,
            "is_complete": index < 7,
        })
    return {"symbol": "AAPL", "interval": "1m", "as_of": NOW.isoformat().replace("+00:00", "Z"),
            "candles": candles, "metadata": metadata}


class IndicatorRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.database = folder / "constructed.sqlite3"
        self.app = create_app(database_path=self.database, clock=lambda: NOW)

    async def get(self, params=None, *, app=None) -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app or self.app), base_url="http://testserver",
        ) as client:
            return await client.get("/api/indicators/values", params=params)

    def replay_query(self, *, position: int, observation_id: int | None, as_of: str) -> dict:
        params = {
            "mode": "replay", "source": SOURCE_NAME, "symbol": "AAPL", "interval": "1m",
            "start": START, "end": END, "position": str(position), "as_of": as_of,
            "short_window": "1", "long_window": "2", "generation": "7",
        }
        if observation_id is not None:
            params["observation_id"] = str(observation_id)
        return params

    async def test_defaults_match_backend_owned_synthetic_history_without_database(self) -> None:
        response = await self.get()
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual((result["symbol"], result["interval"], result["source"], result["data_mode"]),
                         ("AAPL", "1m", "synthetic_csv", "synthetic"))
        self.assertEqual((result["short_window"], result["long_window"], result["generation"]), (5, 20, 0))
        self.assertIsNone(result["replay"])
        self.assertEqual(result["completed_count"], 3)
        self.assertEqual(len(result["rows"]), 3)
        self.assertTrue(all(row["short_sma"] is None and row["long_sma"] is None for row in result["rows"]))
        self.assertFalse(self.database.exists())

    async def test_reference_rows_forming_exclusion_and_generation_fingerprints(self) -> None:
        history = reference_history(forming=True)
        params = {"short_window": "2", "long_window": "3", "as_of": history["as_of"], "generation": "4"}
        with patch("app.main.synthetic_history", return_value=history):
            first = await self.get(params)
            second = await self.get({**params, "generation": "5"})
        self.assertEqual(first.status_code, 200)
        result = first.json()
        self.assertEqual(result["candle_fingerprint"], candle_fingerprint(history["candles"], history["metadata"]))
        self.assertEqual([(row["short_sma"], row["long_sma"], row["side"], row["crossover"]) for row in result["rows"]], [
            (None, None, "unset", "none"), (11.5, None, "unset", "none"),
            (8.5, 10, "below", "none"), (10, 10, "below", "none"),
            (16, 13, "above", "upward"), (13, 13, "above", "none"),
            (4, 9, "below", "downward"), (None, None, "below", "none"),
        ])
        self.assertEqual(result["completed_count"], 7)
        self.assertEqual(result["rows"][2]["coverage"], "partial")
        self.assertEqual(result["rows"][4]["short_exact"], {"numerator": "16", "denominator": "1"})
        self.assertEqual(result["input_fingerprint"], second.json()["input_fingerprint"])
        self.assertEqual(result["rows"], second.json()["rows"])
        self.assertNotEqual(result["context_fingerprint"], second.json()["context_fingerprint"])

    async def test_supported_intervals_share_history_source_and_evaluation(self) -> None:
        for interval in ("1m", "5m", "15m", "1h", "1d"):
            with self.subTest(interval=interval):
                response = await self.get({"interval": interval, "as_of": "2026-11-09T14:32:30Z"})
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual((result["interval"], result["as_of"]), (interval, "2026-11-09T14:32:30Z"))
                self.assertTrue(all(row["short_sma"] is None for row in result["rows"]))

    async def test_invalid_windows_have_safe_bounded_errors(self) -> None:
        for short, long in (("true", "20"), ("0", "20"), ("-1", "20"), ("2.5", "20"),
                            ("2", "501"), ("20", "5"), ("2", "2"), ("", "20")):
            with self.subTest(short=short, long=long):
                response = await self.get({"short_window": short, "long_window": long})
                self.assertEqual((response.status_code, response.json()), (422, {"detail": "Invalid SMA windows."}))

    async def test_invalid_selections_duplicate_parameters_and_raw_input_are_rejected(self) -> None:
        cases = (
            {"symbol": "MSFT"}, {"interval": "2m"}, {"mode": "invalid"}, {"generation": "true"},
            {"generation": "2147483648"}, {"candles": "[]"}, {"source": "private"},
            {"mode": "replay"}, {"as_of": "9999-12-31T00:00:00Z"},
            [("short_window", "2"), ("short_window", "3")], {"unknown": "x" * 2048},
        )
        for params in cases:
            with self.subTest(params=params):
                response = await self.get(params)
                self.assertEqual(response.status_code, 422)
                self.assertLess(len(response.content), 160)
                self.assertNotIn("private", response.text)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://testserver") as client:
            response = await client.post("/api/indicators/values", json={"candles": []})
        self.assertEqual(response.status_code, 405)

    async def test_history_failure_does_not_expose_exception_or_paths(self) -> None:
        with patch("app.main.synthetic_history", side_effect=RuntimeError("private exception and SQL")):
            response = await self.get()
        self.assertEqual((response.status_code, response.json()), (500, {"detail": "Indicator values are unavailable."}))

    async def test_replay_prefix_revision_isolation_and_read_only_repetition(self) -> None:
        seed_replay_fixture(self.database)
        before = hashlib.sha256(self.database.read_bytes()).hexdigest()
        cases = ((3, 4, "2026-11-09T14:31:07Z", 109),
                 (4, 5, "2026-11-09T14:31:09Z", 98),
                 (5, 6, "2026-11-09T14:31:11Z", 105))
        with (patch("app.observations.ObservationStore.record", side_effect=AssertionError("Unexpected write.")),
              patch("app.yahoo_observations.YahooObservationSource.observations", new_callable=AsyncMock) as yahoo):
            for position, observation_id, as_of, expected in (*cases, cases[0]):
                response = await self.get(self.replay_query(position=position, observation_id=observation_id, as_of=as_of))
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual((result["source"], result["data_mode"], result["as_of"]), (SOURCE_NAME, "replay", as_of))
                self.assertEqual(result["replay"]["observation_id"], observation_id)
                self.assertEqual(result["rows"][0]["short_sma"], expected)
                self.assertIsNone(result["rows"][1]["short_sma"])
            yahoo.assert_not_called()
        self.assertEqual(hashlib.sha256(self.database.read_bytes()).hexdigest(), before)
        self.assertEqual(sorted(path.name for path in self.database.parent.iterdir()), [self.database.name])

    def test_replay_cursor_prefix_seek_matches_every_sequential_frame(self) -> None:
        seed_replay_fixture(self.database)
        archive = ReplayArchive(self.database)
        start, end = datetime.fromisoformat(START), datetime.fromisoformat(END)
        sequential = archive.load(SOURCE_NAME, "AAPL", start, end, "1m")
        expected = [sequential.frame(), *(sequential.advance() for _ in range(sequential.count))]
        for position, frame in enumerate(expected):
            cursor = archive.load(SOURCE_NAME, "AAPL", start, end, "1m")
            self.assertEqual(cursor.advance_to(position), frame)
        for invalid in (True, -1, sequential.count + 1):
            with self.assertRaises(ValueError):
                sequential.advance_to(invalid)
        self.assertEqual(sequential.frame(), expected[-1])

    async def test_replay_last_arrival_and_completion_have_distinct_evaluations(self) -> None:
        seed_replay_fixture(self.database)
        playing = await self.get(self.replay_query(position=5, observation_id=6, as_of="2026-11-09T14:31:11Z"))
        completed = await self.get(self.replay_query(position=5, observation_id=6, as_of=END))
        self.assertEqual((playing.status_code, completed.status_code), (200, 200))
        self.assertFalse(playing.json()["rows"][-1]["is_complete"])
        self.assertTrue(completed.json()["rows"][-1]["is_complete"])
        self.assertEqual(completed.json()["rows"][-1]["long_sma"], 107.5)
        self.assertNotEqual(playing.json()["input_fingerprint"], completed.json()["input_fingerprint"])

    async def test_replay_uses_logical_evaluation_independent_of_current_wall_clock(self) -> None:
        seed_replay_fixture(self.database)
        app = create_app(database_path=self.database, clock=lambda: OPEN)
        response = await self.get(self.replay_query(position=5, observation_id=6, as_of=END), app=app)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["rows"][-1]["is_complete"])

    async def test_replay_zero_position_and_future_or_mismatched_context_rejection(self) -> None:
        seed_replay_fixture(self.database)
        initial = self.replay_query(position=0, observation_id=None, as_of=START)
        response = await self.get(initial)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows"], [])
        good = self.replay_query(position=3, observation_id=4, as_of="2026-11-09T14:31:07Z")
        for changes in ({"observation_id": "6"}, {"as_of": "2026-11-09T14:31:11Z"},
                        {"position": "6"}, {"position": "1001"}, {"position": "-1"},
                        {"start": "invalid"}, {"end": "2026-11-09T14:29:00Z"}):
            with self.subTest(changes=changes):
                self.assertEqual((await self.get({**good, **changes})).status_code, 422)
        self.assertEqual((await self.get({**initial, "observation_id": "1"})).status_code, 422)

    async def test_replay_unavailable_error_is_public_and_bounded(self) -> None:
        query = self.replay_query(position=0, observation_id=None, as_of=START)
        with patch.object(ReplayArchive, "load", side_effect=ReplayUnavailable("private SQL path")):
            response = await self.get(query)
        self.assertEqual((response.status_code, response.json()), (503, {"detail": "Indicator input is unavailable."}))

    async def test_recorded_history_reuses_coordinator_without_another_subscription(self) -> None:
        clock, provider = Clock(), FakeFeed()
        app = create_app(provider=provider, database_path=self.database, clock=clock)
        async with app.router.lifespan_context(app):
            clock.value = OPEN + timedelta(seconds=10)
            await provider.send(Observation(
                source_name=provider.source_name, ticker="AAPL", source_timestamp=(OPEN - UNIX_EPOCH) // timedelta(seconds=1),
                source_timestamp_unit="s", received_at=clock(), price=13,
            ))
            response = await self.get({"as_of": "2026-11-09T14:30:10Z"}, app=app)
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertEqual((result["source"], result["data_mode"]), (SOURCE_NAME, "recorded"))
            self.assertFalse(result["rows"][0]["is_complete"])
            self.assertEqual(provider.subscriptions, 1)
            replay = await self.get(self.replay_query(position=0, observation_id=None, as_of=START), app=app)
            self.assertEqual(replay.status_code, 422)

    async def test_indicator_http_operations_and_websocket_routes_are_explicit(self) -> None:
        paths = self.app.openapi()["paths"]
        self.assertEqual(set(paths), {
            "/api/health", "/api/history", "/api/replay/coverage", "/api/indicators/values",
            "/api/indicators/types", "/api/indicators/configurations", "/api/indicators/configurations/{configuration_id}",
            "/api/paper/accounts", "/api/paper/accounts/{account_id}", "/api/paper/accounts/{account_id}/actions",
            "/api/paper/accounts/{account_id}/orders/by-request/{request_id}", "/api/paper/accounts/{account_id}/orders",
            "/api/paper/accounts/{account_id}/fills", "/api/paper/accounts/{account_id}/pnl",
            "/api/paper/accounts/{account_id}/reset",
            "/api/backtests/datasets", "/api/backtests/datasets/import", "/api/backtests",
            "/api/backtests/{run_id}", "/api/backtests/{run_id}/candles", "/api/backtests/{run_id}/decisions", "/api/backtests/{run_id}/orders",
            "/api/backtests/{run_id}/fills", "/api/backtests/{run_id}/equity",
            "/api/ai/status", "/api/ai/context", "/api/ai/decision", "/api/ai/bot-cycles",
            "/api/ai/chat", "/api/ai/vision", "/api/ai/audio/session",
        })
        self.assertEqual(set(paths["/api/indicators/values"]), {"get"})
        self.assertEqual(sum(len(methods) for methods in paths.values()), 34)
        self.assertEqual(set(paths["/api/backtests"]), {"get", "post"})
        self.assertEqual(set(paths["/api/backtests/datasets/import"]), {"post"})
        self.assertEqual(set(paths["/api/ai/context"]), {"get"})
        self.assertEqual(set(paths["/api/ai/bot-cycles"]), {"post"})
        routes = list(self.app.routes)
        for route in self.app.routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                routes.extend(included.routes)
        self.assertEqual({route.path for route in routes if route.__class__.__name__ == "APIWebSocketRoute"},
                         {"/api/market-feed", "/api/replay/stream"})
