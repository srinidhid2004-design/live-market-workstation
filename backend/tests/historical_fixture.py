"""Injected historical-provider fixtures; never evidence of an actual Yahoo receipt."""

import argparse
import ipaddress
import json
import os
import socket
import sqlite3
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.migrations import guard_writable_target, validate_schema
from tests.backtest_fixture import (
    _owned_path, dataset_payload, fixture_evidence, seed_backtest_fixture,
)


RETRIEVED = datetime(2026, 1, 2, tzinfo=timezone.utc)
IMPORT_REQUEST = "d1e49f55-9288-438e-b4ed-2dc8d9284937"
CLOSES = (
    (100,) * 20
    + (98, 96, 94, 92, 90)
    + (94, 98, 102, 106, 110, 114, 118, 122, 126, 130)
    + (125, 120, 115, 110, 105, 100, 95, 90, 85, 80)
    + (85, 90, 95, 100, 105)
)


def injected_frame():
    """Fifty deterministic exchange sessions, with no provider construction or call."""
    import exchange_calendars
    import pandas as pd

    sessions = exchange_calendars.get_calendar("XNYS").sessions_in_range("2025-01-01", "2025-12-31")[:len(CLOSES)]
    index = pd.DatetimeIndex([str(session.date()) for session in sessions], tz="America/New_York")
    return pd.DataFrame({
        "Open": [close - 1 for close in CLOSES],
        "High": [close + 2 for close in CLOSES],
        "Low": [close - 2 for close in CLOSES],
        "Close": CLOSES,
        "Volume": [None if index == 1 else 0 if index == 0 else 1000 + index for index in range(len(CLOSES))],
        "Dividends": [0.25 if index == 10 else 0 for index in range(len(CLOSES))],
        "Stock Splits": [0] * len(CLOSES),
    }, index=index)


@contextmanager
def deny_external(network):
    """Allow only loopback and count even attempted external DNS/socket access."""
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex
    original_getaddrinfo = socket.getaddrinfo

    def local_host(host):
        if host == "localhost":
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except (TypeError, ValueError):
            return False

    def permit(host):
        if not local_host(host):
            network["external_network_attempts"] += 1
            raise OSError("External network is disabled for this injected historical fixture.")

    def connect(connection, address):
        permit(address[0] if isinstance(address, tuple) and address else None)
        return original_connect(connection, address)

    def connect_ex(connection, address):
        permit(address[0] if isinstance(address, tuple) and address else None)
        return original_connect_ex(connection, address)

    def getaddrinfo(host, *args, **kwargs):
        permit(host)
        return original_getaddrinfo(host, *args, **kwargs)

    with patch.object(socket.socket, "connect", connect), patch.object(socket.socket, "connect_ex", connect_ex), patch.object(socket, "getaddrinfo", getaddrinfo):
        yield


def create_fixture(path):
    """Use only a generated source and the prior verified disposable-copy migration."""
    network = {"external_network_attempts": 0}
    with deny_external(network):
        from app.backtest_store import BacktestStore
        from app.historical_yahoo import normalize_history

        seed_backtest_fixture(path)
        snapshot = normalize_history(injected_frame(), request_id=IMPORT_REQUEST,
            retrieved_at=RETRIEVED, library_version="1.8.0", injected=True)
        store = BacktestStore(path, clock=lambda: RETRIEVED + timedelta(minutes=1))
        historical = store.import_historical(snapshot)
        assert store.import_historical(snapshot) == historical
        constructed = store.import_dataset(dataset_payload())
    assert network["external_network_attempts"] == 0
    return {"historical": historical, "constructed": constructed, **network}


def inspect_fixture(path):
    """Read saved rows with two independent Fraction/SQLite evidence processors."""
    from tests.historical_reference import reference_evidence

    result = fixture_evidence(path)
    return {**result, "historical_reference": reference_evidence(path)}


def create_historical_test_app():
    """Serve an owned injected fixture with all external access denied."""
    database = guard_writable_target(_owned_path(os.environ["HISTORICAL_TEST_DB"]))
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as check:
        check.execute("PRAGMA query_only=ON")
        validate_schema(check, versions=(2,))
    from app.main import create_app

    app = create_app(database_path=database, backtest_database_path=database,
        clock=lambda: RETRIEVED + timedelta(minutes=1))
    network = {"external_network_attempts": 0}
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def guarded_lifespan(application):
        with deny_external(network):
            async with original_lifespan(application):
                yield

    app.router.lifespan_context = guarded_lifespan

    @app.get("/api/historical-fixture/network")
    async def network_evidence():
        return {**network, "data_mode": "injected_provider_fixture", "live_feed": "off"}

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "inspect"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    path = _owned_path(args.path)
    created = create_fixture(path) if args.action == "create" else None
    print(json.dumps({**inspect_fixture(path), **({"created": created} if created else {})}))


if __name__ == "__main__":
    main()
