import hashlib
import json
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from app.indicator_configurations import ConfigurationStore, ConfigurationUnavailable
from app.main import create_app
from app.migrations import migrate_database
from app.observations import ObservationStore
from tests.replay_fixture import END, SOURCE_NAME, START, seed_replay_fixture


NOW = datetime(2026, 11, 9, 14, 33, tzinfo=UTC)
SCOPE = {"chart_key": "range-fixture", "source": SOURCE_NAME, "data_mode": "constructed",
         "symbol": "AAPL", "interval": "1m"}


def range_history(interval, as_of):
    candles, metadata = [], []
    for index, (high, low, close) in enumerate(((12, 9, 10), (15, 10, 14), (13, 11, 12))):
        stamp = (NOW - timedelta(minutes=3 - index)).isoformat().replace("+00:00", "Z")
        candles.append({"timestamp": stamp, "open": close, "high": high, "low": low, "close": close, "volume": None})
        metadata.append({"timestamp": stamp, "coverage": "full", "is_complete": True,
                         "observed_minutes": 1, "expected_minutes": 1})
    return {"symbol": "AAPL", "interval": interval, "source": SOURCE_NAME, "data_mode": "constructed",
            "as_of": as_of.isoformat().replace("+00:00", "Z"), "candles": candles, "metadata": metadata}


class ConfiguredIndicatorRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.database = self.folder / "configured.sqlite3"
        ObservationStore(self.database)
        migrate_database(self.database)
        self.app = create_app(database_path=self.folder / "missing-replay.sqlite3", clock=lambda: NOW,
                              configuration_database_path=self.database)

    async def request(self, method, path, *, app=None, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app or self.app), base_url="http://testserver") as client:
            return await client.request(method, path, **kwargs)

    def payload(self, *, request_id="range-2-create", name="Range 2", window=2, **changes):
        return {"request_id": request_id, **SCOPE, "name": name, "indicator_type": "rolling_range",
                "settings": {"window": window}, "enabled": True, **changes}

    async def create(self, **kwargs):
        response = await self.request("POST", "/api/indicators/configurations", json=self.payload(**kwargs))
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def listed(self):
        response = await self.request("GET", "/api/indicators/configurations", params={**SCOPE, "generation": "9"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["generation"], 9)
        return response.json()["configurations"]

    def update_payload(self, configuration, **changes):
        return {"request_id": "range-edit", "expected_version": configuration["configuration_version"],
                **SCOPE, "name": configuration["name"], "settings": configuration["settings"], "enabled": False, **changes}

    def values_query(self, configuration, **changes):
        return {"mode": "market", **SCOPE, "configuration_id": configuration["configuration_id"],
                "configuration_version": str(configuration["configuration_version"]),
                "generation": "11", "as_of": "2026-11-09T14:33:00Z", **changes}

    async def test_types_discovery_and_default_storage_unavailable_are_explicit(self):
        default = create_app(database_path=self.folder / "absent.sqlite3")
        response = await self.request("GET", "/api/indicators/types", app=default)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["configuration_storage_available"])
        self.assertEqual({row["type"] for row in response.json()["types"]}, {"sma", "rolling_range"})
        configured = await self.request("GET", "/api/indicators/types")
        self.assertTrue(configured.json()["configuration_storage_available"])
        self.assertEqual((await self.request("GET", "/api/indicators/configurations", app=default, params=SCOPE)).status_code, 503)
        self.assertEqual((await self.request("POST", "/api/indicators/configurations", app=default, json=self.payload())).status_code, 503)
        self.assertFalse((self.folder / "absent.sqlite3").exists())

    async def test_explicit_missing_or_v1_configuration_storage_never_initializes_or_migrates(self):
        v1 = self.folder / "v1.sqlite3"
        ObservationStore(v1)
        before = v1.read_bytes()
        missing = self.folder / "not-created.sqlite3"
        for path in (v1, missing):
            app = create_app(database_path=self.folder / "absent-replay.sqlite3", configuration_database_path=path)
            self.assertEqual((await self.request("GET", "/api/health", app=app)).status_code, 200)
            self.assertFalse((await self.request("GET", "/api/indicators/types", app=app)).json()["configuration_storage_available"])
            self.assertEqual((await self.request("GET", "/api/indicators/configurations", app=app, params=SCOPE)).status_code, 503)
        self.assertEqual(v1.read_bytes(), before)
        self.assertFalse(missing.exists())

    async def test_create_retry_conflicts_and_context_binding(self):
        first = await self.create(name="  Range 2  ")
        self.assertEqual((first["name"], first["configuration_version"], first["enabled"]), ("Range 2", 1, True))
        self.assertNotIn("is_current", first)
        repeated = await self.request("POST", "/api/indicators/configurations", json=self.payload(name="  Range 2  "))
        self.assertEqual(repeated.json(), first)
        for payload in (self.payload(window=3), self.payload(request_id="duplicate-name"),
                        self.payload(request_id="context-rebind", name="Other", data_mode="replay")):
            response = await self.request("POST", "/api/indicators/configurations", json=payload)
            self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(len(await self.listed()), 1)

    async def test_versioned_edit_disable_stale_edit_and_original_retry_outcomes(self):
        first = await self.create()
        path = f"/api/indicators/configurations/{first['configuration_id']}"
        payload = self.update_payload(first, settings={"window": 3})
        response = await self.request("PUT", path, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        second = response.json()
        self.assertEqual(second["configuration_key"], first["configuration_key"])
        self.assertEqual(second["configuration_version"], 2)
        self.assertEqual(second["supersedes_configuration_id"], first["configuration_id"])
        self.assertFalse(second["enabled"])
        self.assertEqual((await self.listed()), [second])
        stale = await self.request("PUT", path, json={**payload, "request_id": "another-edit"})
        self.assertEqual(stale.status_code, 409)
        repeated_edit = await self.request("PUT", path, json=payload)
        self.assertEqual(repeated_edit.json(), second)
        repeated_create = await self.request("POST", "/api/indicators/configurations", json=self.payload())
        self.assertEqual(repeated_create.json(), first)
        restarted = create_app(configuration_database_path=self.database)
        rows = await self.request("GET", "/api/indicators/configurations", app=restarted, params=SCOPE)
        self.assertEqual(rows.json()["configurations"], [second])

    async def test_invalid_settings_names_and_bodies_preserve_valid_configs(self):
        await self.create()
        for settings in ({"window": 0}, {"window": True}, {"window": 1.5}, {"window": 501},
                         {"window": float("nan")}, {"window": 2, "extra": 1}, None):
            with self.subTest(settings=settings):
                # httpx deliberately rejects NaN JSON, so supply the invalid JSON bytes directly.
                if isinstance(settings, dict) and settings.get("window") != settings.get("window"):
                    response = await self.request("POST", "/api/indicators/configurations", content='{"settings":{"window":NaN}}')
                else:
                    response = await self.request("POST", "/api/indicators/configurations",
                                                  json=self.payload(request_id="invalid-settings", name="Invalid", settings=settings))
                self.assertEqual(response.status_code, 422, response.text)
        for name in ("", " ", "a" * 65, "line\nbreak"):
            response = await self.request("POST", "/api/indicators/configurations", json=self.payload(request_id="bad-name", name=name))
            self.assertEqual(response.status_code, 422)
        for content in ('{"request_id":"a","request_id":"b"}', '[1,2]', 'not json', 'x' * 4097):
            response = await self.request("POST", "/api/indicators/configurations", content=content)
            self.assertEqual(response.status_code, 422)
        self.assertEqual(len(await self.listed()), 1)

    async def test_unknown_opaque_id_invalid_scope_and_storage_failures_are_safe(self):
        unknown = await self.request("PUT", "/api/indicators/configurations/not-an-id", json=self.update_payload({"configuration_version": 1, "name": "X", "settings": {"window": 2}}))
        self.assertEqual(unknown.status_code, 404, unknown.text)
        for params in ({**SCOPE, "symbol": "MSFT"}, {**SCOPE, "interval": "2m"},
                       [*SCOPE.items(), ("chart_key", "again")], {**SCOPE, "generation": "true"}):
            self.assertEqual((await self.request("GET", "/api/indicators/configurations", params=params)).status_code, 422)
        with patch.object(ConfigurationStore, "list", side_effect=ConfigurationUnavailable("private SQL path")):
            failed = await self.request("GET", "/api/indicators/configurations", params=SCOPE)
        self.assertEqual(failed.status_code, 503)
        self.assertNotIn("private", failed.text)
        self.assertLess(len(failed.content), 200)

    async def test_configured_range_and_sma_values_bind_exact_identity_and_context(self):
        ranges = [await self.create(), await self.create(request_id="range-3-create", name="Range 3", window=3)]
        sma = await self.create(request_id="sma-create", name="SMA 2", indicator_type="sma")
        before_reads = self.database.read_bytes()
        with patch("app.main.synthetic_history", side_effect=range_history):
            for configuration, expected in zip([*ranges, sma], (5, 6, 13), strict=True):
                response = await self.request("GET", "/api/indicators/values", params=self.values_query(configuration))
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["rows"][-1]["value"], expected)
                self.assertEqual(result["configuration"], configuration)
                self.assertEqual(result["context"]["configuration_version"], configuration["configuration_version"])
                self.assertEqual(result["generation"], 11)
                context_json = json.dumps(result["context"], sort_keys=True, separators=(",", ":"))
                self.assertEqual(result["context_fingerprint"], hashlib.sha256(context_json.encode()).hexdigest())
            wrong_version = await self.request("GET", "/api/indicators/values", params=self.values_query(ranges[0], configuration_version="9"))
            self.assertEqual(wrong_version.status_code, 409)
            wrong_scope = await self.request("GET", "/api/indicators/values", params=self.values_query(ranges[0], source="other"))
            self.assertEqual(wrong_scope.status_code, 404)
            mixed = await self.request("GET", "/api/indicators/values", params=self.values_query(ranges[0], short_window="2"))
            self.assertEqual(mixed.status_code, 422)
        self.assertEqual(self.database.read_bytes(), before_reads)

    async def test_configured_replay_values_retain_revealed_revision_prefix(self):
        replay = self.folder / "replay.sqlite3"
        seed_replay_fixture(replay)
        before = replay.read_bytes()
        scope = {**SCOPE, "chart_key": "replay-range", "data_mode": "replay"}
        payload = self.payload(request_id="replay-sma", name="Replay SMA", indicator_type="sma", **scope, settings={"window": 1})
        response = await self.request("POST", "/api/indicators/configurations", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        configuration = response.json()
        app = create_app(database_path=replay, configuration_database_path=self.database, clock=lambda: NOW)
        for position, observation_id, as_of, expected in ((3, 4, "2026-11-09T14:31:07Z", 109), (5, 6, "2026-11-09T14:31:11Z", 105)):
            params = {**self.values_query(configuration), **scope, "mode": "replay", "start": START, "end": END,
                      "position": str(position), "observation_id": str(observation_id), "as_of": as_of}
            result = await self.request("GET", "/api/indicators/values", app=app, params=params)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["rows"][0]["value"], expected)
        self.assertEqual(replay.read_bytes(), before)
