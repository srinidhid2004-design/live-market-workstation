"""Constructed SMA browser input, kept separate from protected recordings."""

import argparse
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from app.observations import UNIX_EPOCH, Observation, ObservationStore
from app.timeframes import aggregate_minutes


START = datetime.fromisoformat("2026-11-09T14:30:00Z")
CLOSES = (13, 10, 7, 13, 19, 7, 1)


def seed_indicator_fixture(path: Path) -> None:
    path = Path(path)
    path.touch(exist_ok=False)
    store = ObservationStore(path)
    for index, price in enumerate(CLOSES):
        source_time = START + timedelta(minutes=index)
        store.record(Observation(
            source_name="constructed_sma_test", ticker="AAPL",
            source_timestamp=(source_time - UNIX_EPOCH) // timedelta(seconds=1),
            source_timestamp_unit="s", received_at=source_time + timedelta(minutes=1),
            price=price,
        ))


def create_indicator_test_app():
    import app.main as main_module

    now = START + timedelta(minutes=7)
    include_forming = False

    def fixture_history(interval, as_of):
        prices = (*CLOSES, 999) if include_forming else CLOSES
        minutes = [
            {"timestamp": (START + timedelta(minutes=index)).isoformat().replace("+00:00", "Z"),
             "open": price, "high": price, "low": price, "close": price, "volume": None}
            for index, price in enumerate(prices)
        ]
        return {
            **aggregate_minutes(minutes, interval=interval, as_of=as_of),
            "source": "constructed_test", "data_mode": "recorded",
        }

    main_module.synthetic_history = fixture_history
    application = main_module.create_app(database_path=Path(os.environ["INDICATOR_TEST_DB"]), clock=lambda: now)
    original_lifespan = application.router.lifespan_context

    @asynccontextmanager
    async def constructed_lifespan(app):
        async with original_lifespan(app):
            app.state.market_feed.source = "constructed_test"
            app.state.market_feed.data_mode = "recorded"
            yield

    application.router.lifespan_context = constructed_lifespan

    @application.post("/api/indicator-fixture/forming", status_code=202)
    async def add_forming() -> dict[str, bool]:
        nonlocal include_forming, now
        include_forming = True
        now = START + timedelta(minutes=7, seconds=30)
        await application.state.market_feed.refresh()
        return {"accepted": True}

    return application


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    seed_indicator_fixture(args.path)
    print(json.dumps({"count": len(CLOSES), "closes": CLOSES}))


if __name__ == "__main__":
    main()
