"""Disposable schema-v2 recording for the configurable range browser check."""

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta
from pathlib import Path

from app.candles import form_candles
from app.migrations import migrate_database
from app.observations import UNIX_EPOCH, Observation, ObservationStore
from app.timeframes import aggregate_minutes


START = datetime.fromisoformat("2026-11-09T14:30:00Z")
PRICES = ((12, 9, 10), (15, 10, 12), (13, 11, 12))


def seed_range_fixture(path: Path) -> None:
    path = Path(path)
    path.touch(exist_ok=False)
    store = ObservationStore(path)
    for minute, prices in enumerate(PRICES):
        for index, price in enumerate(prices):
            source_time = START + timedelta(minutes=minute, seconds=20 * index)
            store.record(Observation(
                source_name="constructed_test", ticker="AAPL",
                source_timestamp=(source_time - UNIX_EPOCH) // timedelta(seconds=1),
                source_timestamp_unit="s", received_at=source_time + timedelta(seconds=1), price=price,
            ))
    migrate_database(path)


def fixture_evidence(path: Path) -> dict[str, object]:
    path = Path(path).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        observations = [dict(row) for row in db.execute("SELECT * FROM observations ORDER BY observation_id")]
        configurations = [dict(row) for row in db.execute("""
            SELECT configuration_id, configuration_key, configuration_version, is_current,
                name, indicator_type, settings_json, enabled
            FROM indicator_configurations ORDER BY configuration_id
        """)]
        # This raw-row SQL oracle deliberately does not call candle or indicator code.
        high_low = [list(row) for row in db.execute("""
            SELECT MAX(price), MIN(price) FROM observations
            WHERE source_name = 'constructed_test' AND source_timestamp_unit = 's'
            GROUP BY CAST(source_timestamp / 60 AS INTEGER)
            ORDER BY CAST(source_timestamp / 60 AS INTEGER)
        """)]
        independent_reference = {
            "high_low": high_low,
            "range_2": max(row[0] for row in high_low[-2:]) - min(row[1] for row in high_low[-2:]),
            "range_3": max(row[0] for row in high_low) - min(row[1] for row in high_low),
        }
        return {
            "schema_version": db.execute("PRAGMA user_version").fetchone()[0],
            "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall()),
            "observation_count": len(observations),
            "observations_sha256": hashlib.sha256(json.dumps(observations, sort_keys=True).encode()).hexdigest(),
            "configurations": configurations,
            "independent_reference": independent_reference,
        }


def create_range_test_app():
    import app.main as main_module

    database = Path(os.environ["RANGE_TEST_DB"])
    store = ObservationStore(database)
    now = START + timedelta(minutes=3)

    def fixture_history(interval, as_of):
        minutes = form_candles(
            store, source_name="constructed_test", ticker="AAPL", evaluated_at=as_of, as_of=as_of,
        )
        return {
            **aggregate_minutes((minute.data for minute in minutes), interval=interval, as_of=as_of),
            "source": "constructed_test", "data_mode": "recorded",
        }

    main_module.synthetic_history = fixture_history
    application = main_module.create_app(
        database_path=database, configuration_database_path=database, clock=lambda: now,
    )
    original_lifespan = application.router.lifespan_context

    @asynccontextmanager
    async def constructed_lifespan(app):
        async with original_lifespan(app):
            app.state.market_feed.source = "constructed_test"
            app.state.market_feed.data_mode = "recorded"
            yield

    application.router.lifespan_context = constructed_lifespan
    return application


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "inspect"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        seed_range_fixture(args.path)
    print(json.dumps(fixture_evidence(args.path)))


if __name__ == "__main__":
    main()
