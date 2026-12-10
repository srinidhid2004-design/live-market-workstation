"""Owned Part 4.3 fixture: saved historical input plus a fake execution stream."""

import argparse
import asyncio
import ipaddress
import os
import socket
from contextlib import asynccontextmanager, closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from app.ai_provider import DeterministicAIProvider, provider_from_environment
from app.backtest_store import BacktestStore
from app.migrations import guard_writable_target, validate_schema
from app.observations import Observation, ObservationStore, UNIX_EPOCH
from tests.backtest_fixture import _owned_path
from tests.historical_fixture import RETRIEVED, create_fixture
from tests.paper_fixture import START


SOURCE = "constructed_ai_execution"
RUN_REQUEST = "e7a063e1-cb4b-4c81-b24c-b284a10f419c"


def execution_observation(ordinal: int, price: int) -> Observation:
    source_time = START + timedelta(seconds=(ordinal + 1) * 10)
    return Observation(source_name=SOURCE, ticker="AAPL",
        source_timestamp=(source_time - UNIX_EPOCH) // timedelta(seconds=1),
        source_timestamp_unit="s", received_at=source_time + timedelta(seconds=1), price=price,
        source_fields={"fixture": "Prompt 10A deterministic execution"})


def create_ai_fixture(path: Path) -> dict[str, object]:
    result = create_fixture(_owned_path(path))
    historical = result["historical"]
    run = BacktestStore(path, clock=lambda: RETRIEVED + timedelta(minutes=2)).run({
        "request_id": str(UUID(RUN_REQUEST)), "dataset_id": historical["dataset_id"],
        "content_hash": historical["content_hash"], "provenance_hash": historical["provenance_hash"],
        "short_window": 5, "long_window": 20, "initial_cash": "10000", "entry_quantity": 1,
        "fee": "0", "slippage": "0",
    })
    return {"run_id": run["run_id"], "dataset_id": historical["dataset_id"],
        "external_network_attempts": result["external_network_attempts"]}


class LocalExecutionSource:
    source_name = SOURCE
    data_mode = "recorded"
    cumulative_volume_field = None

    def __init__(self, database: Path):
        rows = ObservationStore(database).read()
        self.now = max((row.receipt_time_utc for row in rows), default=START, key=lambda value: str(value))
        if isinstance(self.now, str):
            from datetime import datetime
            self.now = datetime.fromisoformat(self.now)
        self.events = asyncio.Queue(maxsize=8)

    async def observations(self):
        while True:
            yield await self.events.get()


def _application(*, live: bool, guard_network: bool):
    database = guard_writable_target(_owned_path(Path(os.environ["AI_TEST_DB"])))
    with closing(__import__("sqlite3").connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as check:
        check.execute("PRAGMA query_only=ON")
        validate_schema(check, versions=(2,))
    from app.main import create_app

    source = LocalExecutionSource(database)
    ai_provider = provider_from_environment() if live else DeterministicAIProvider()
    application = create_app(provider=source, database_path=database, paper_database_path=database,
        backtest_database_path=database, paper_market_mode="constructed", clock=lambda: source.now,
        ai_provider=ai_provider)
    network = {"external_network_attempts": 0, "audio_route_invocations": 0}
    original_lifespan = application.router.lifespan_context
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def permit(address):
        host = address[0] if isinstance(address, tuple) and address else None
        try:
            local = host == "localhost" or ipaddress.ip_address(host).is_loopback
        except (TypeError, ValueError):
            local = False
        if not local:
            network["external_network_attempts"] += 1
            raise OSError("External network is disabled for the deterministic AI fixture.")

    def connect(instance, address):
        permit(address)
        return original_connect(instance, address)

    def connect_ex(instance, address):
        permit(address)
        return original_connect_ex(instance, address)

    @asynccontextmanager
    async def lifespan(app):
        manager = patch.object(socket.socket, "connect", connect)
        manager_ex = patch.object(socket.socket, "connect_ex", connect_ex)
        if guard_network:
            manager.start(); manager_ex.start()
        try:
            async with original_lifespan(app):
                yield
        finally:
            if guard_network:
                manager_ex.stop(); manager.stop()

    application.router.lifespan_context = lifespan

    @application.middleware("http")
    async def count_audio_route(request, call_next):
        if request.method == "POST" and request.url.path == "/api/ai/audio/session":
            network["audio_route_invocations"] += 1
        return await call_next(request)

    @application.get("/api/ai-fixture/evidence")
    async def evidence():
        calls = getattr(ai_provider, "calls", [])
        return {**network, "provider_state": ai_provider.state,
            "provider_calls": [item["capability"] for item in calls],
            "observation_count": len(ObservationStore(database).read())}

    @application.post("/api/ai-fixture/failure/{capability}")
    async def failure(capability: str):
        if not isinstance(ai_provider, DeterministicAIProvider) or capability not in {"decision", "chat", "vision", "audio"}:
            from fastapi import HTTPException
            raise HTTPException(422, "Unsupported deterministic failure.")
        ai_provider.failures[capability] = "provider_unavailable"
        return {"capability": capability, "failure_code": "provider_unavailable"}

    @application.post("/api/ai-fixture/advance")
    async def advance():
        ordinal = len(ObservationStore(database).read())
        if ordinal >= 4:
            from fastapi import HTTPException
            raise HTTPException(409, "The deterministic execution sequence is complete.")
        observation = execution_observation(ordinal, (100, 101, 102, 103)[ordinal])
        # Keep the owned saved observation unchanged while evaluating after its
        # minute closes so the rendered chart has completed-candle evidence.
        source.now = observation.received_at + timedelta(minutes=1)
        await source.events.put(observation)
        try:
            async with asyncio.timeout(5):
                while len(ObservationStore(database).read()) != ordinal + 1:
                    await asyncio.sleep(0.01)
        except TimeoutError:
            from fastapi import HTTPException
            raise HTTPException(500, "The deterministic observation did not complete.") from None
        return {"observation_id": ordinal + 1, "price": observation.price}

    return application


def create_ai_test_app():
    return _application(live=False, guard_network=True)


def create_ai_live_app():
    return _application(live=True, guard_network=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(create_ai_fixture(args.path))


if __name__ == "__main__":
    main()
