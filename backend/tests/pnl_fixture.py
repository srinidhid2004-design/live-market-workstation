"""Disposable copied observations and an independent constructed P&L oracle."""

import argparse
import asyncio
import hashlib
import ipaddress
import json
import os
import shutil
import socket
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Literal
from unittest.mock import patch

from app.migrations import guard_writable_target, migrate_database, validate_schema
from app.observations import UNIX_EPOCH, Observation, ObservationStore


START = datetime.fromisoformat("2026-11-09T14:30:00Z")
SOURCE = "constructed_pnl_test"
SOURCE_FILENAME = "constructed-source.sqlite"


def _hash_bytes(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest()


def _fraction(row, prefix):
    numerator, denominator = row[prefix + "_num"], row[prefix + "_den"]
    return None if numerator is None else Fraction(int(numerator), int(denominator))


def _exact(value):
    return None if value is None else {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def observation(second, price):
    source_time = START + timedelta(seconds=second)
    return Observation(
        source_name=SOURCE, ticker="AAPL",
        source_timestamp=(source_time - UNIX_EPOCH) // timedelta(seconds=1),
        source_timestamp_unit="s", received_at=source_time + timedelta(seconds=1), price=price,
        source_fields={"fixture": "Prompt 09I constructed"},
    )


def seed_pnl_fixture(path):
    path = Path(path).resolve()
    backend = Path(__file__).resolve().parents[1]
    if (path.name != "constructed.sqlite" or path.parent.parent != backend
            or not path.parent.name.startswith(("pnl-smoke-", "pnl-probe-"))):
        raise ValueError("Choose an owned disposable P&L fixture directory.")
    source = path.with_name(SOURCE_FILENAME)
    if path.exists() or source.exists():
        raise ValueError("The disposable P&L fixture already exists.")
    source.touch(exist_ok=False)
    path.touch(exist_ok=False)
    source = guard_writable_target(source)
    path = guard_writable_target(path)
    ObservationStore(source).record(observation(0, 99))
    before = _hash_bytes(source)
    shutil.copyfile(source, path)
    assert _hash_bytes(path) == before
    migrate_database(path)
    assert _hash_bytes(source) == before


def independent_history(accounts, positions, fills, snapshots, observations):
    """Calculate the complete ledger using raw rows, never production accounting."""
    result = []
    for account in accounts:
        initial = Fraction(Decimal(account["initial_cash_dec"]))
        cash, quantity, average, realized = initial, 0, None, Fraction(0)
        selected = [row for row in snapshots if row["account_id"] == account["account_id"]]
        events = []
        for row in selected:
            price = Fraction(Decimal(row["valuation_price_dec"]))
            if row["event_type"] == "fill":
                matching = [item for item in fills if item["fill_id"] == row["fill_id"]]
                assert len(matching) == 1
                fill = matching[0]
                assert fill["account_id"] == account["account_id"]
                assert price == Fraction(Decimal(fill["price_dec"]))
                amount = fill["quantity"]
                if fill["side"] == "buy":
                    average = (quantity * (average or 0) + amount * price) / (quantity + amount)
                    cash -= amount * price
                    quantity += amount
                else:
                    assert average is not None and amount <= quantity
                    realized += amount * (price - average)
                    cash += amount * price
                    quantity -= amount
                    if quantity == 0:
                        average = None
                assert Fraction(Decimal(fill["cash_after_dec"])) == cash
                assert fill["position_after"] == quantity
                assert _fraction(fill, "average_cost_after") == average
                assert _fraction(fill, "realized_pnl_after") == realized
                assert row["observed_prefix_id"] == fill["observation_id"]
            else:
                assert row["event_type"] == "completed_candle" and row["fill_id"] is None
                assert quantity > 0 and row["candle_is_complete"] == 1 and row["interval"] == "1m"
                candle_start = datetime.fromisoformat(row["candle_timestamp_utc"])
                candle_end = candle_start + timedelta(minutes=1)
                known = [item for item in observations
                    if item["observation_id"] <= row["observed_prefix_id"]
                    and item["source_name"] == account["source_name"] and item["ticker"] == account["symbol"]
                    and candle_start <= datetime.fromisoformat(item["source_time_utc"]) < candle_end]
                assert known
                # This constructed fixture has no corrections. The independently ordered
                # raw source rows determine the completed candle's close.
                latest = max(known, key=lambda item: (item["source_time_utc"], item["observation_id"]))
                assert price == Fraction(Decimal(str(latest["price"])))
                assert datetime.fromisoformat(row["evaluation_time_utc"]) >= candle_end
                assert isinstance(row["candle_fingerprint"], str) and len(row["candle_fingerprint"]) == 64
            market_value = quantity * price
            unrealized = quantity * (price - average) if average is not None else Fraction(0)
            equity, total = cash + market_value, realized + unrealized
            assert total == equity - initial
            assert Fraction(Decimal(row["cash_dec"])) == cash and row["position_quantity"] == quantity
            assert _fraction(row, "average_cost") == average and _fraction(row, "realized_pnl") == realized
            assert Fraction(Decimal(row["market_value_dec"])) == market_value
            assert Fraction(Decimal(row["equity_dec"])) == equity
            assert _fraction(row, "unrealized_pnl") == unrealized and _fraction(row, "total_pnl") == total
            events.append({
                "snapshot_id": row["snapshot_id"], "event_type": row["event_type"], "fill_id": row["fill_id"],
                "observed_prefix_id": row["observed_prefix_id"], "position_version": row["position_version"],
                "cash": _exact(cash), "quantity": quantity, "average_cost": _exact(average),
                "market_value": _exact(market_value), "realized": _exact(realized), "unrealized": _exact(unrealized),
                "equity": _exact(equity), "total": _exact(total), "valuation_price": _exact(price),
                "valuation_source": row["valuation_source"], "valuation_time_utc": row["valuation_time_utc"],
            })
        position = next(item for item in positions if item["account_id"] == account["account_id"])
        assert Fraction(Decimal(account["cash_dec"])) == cash
        assert _fraction(account, "realized_pnl") == realized
        assert position["quantity"] == quantity and _fraction(position, "average_cost") == average
        result.append({"account_id": account["account_id"], "state": account["state"],
            "supersedes_account_id": account["supersedes_account_id"], "events": events,
            "cash": _exact(cash), "quantity": quantity, "average_cost": _exact(average), "realized": _exact(realized)})
    return result


def fixture_evidence(path):
    path = guard_writable_target(Path(path))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        rows = lambda table, order: [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}")]
        observations = rows("observations", "observation_id")
        accounts, positions = rows("paper_accounts", "account_id"), rows("paper_positions", "account_id")
        orders, fills = rows("paper_orders", "order_id"), rows("paper_fills", "fill_id")
        for order in orders:
            order.pop("basis_context_json")
        snapshots = rows("paper_pnl_snapshots", "snapshot_id")
        return {"schema_version": db.execute("PRAGMA user_version").fetchone()[0],
            "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall()),
            "sidecars": len(list(path.parent.glob(path.name + "-*"))),
            "observation_count": len(observations), "observations_sha256": _digest(observations),
            "baseline_sha256": _digest(observations[:1]), "source_sha256": _hash_bytes(path.with_name(SOURCE_FILENAME)),
            "observations": observations, "accounts": accounts, "positions": positions, "orders": orders,
            "fills": fills, "snapshots": snapshots,
            "independent_history": independent_history(accounts, positions, fills, snapshots, observations)}


def create_pnl_test_app():
    """Drive normal provider/heartbeat processing; all transport is local-only."""
    database = guard_writable_target(Path(os.environ["PAPER_PNL_TEST_DB"]))
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as check:
        check.execute("PRAGMA query_only=ON")
        validate_schema(check, versions=(2,))
    from fastapi import HTTPException
    from app.main import create_app

    class ConstructedSource:
        source_name = SOURCE
        data_mode: Literal["recorded"] = "recorded"
        cumulative_volume_field = None

        def __init__(self):
            self.now = max(datetime.fromisoformat(row.receipt_time_utc) for row in ObservationStore(database).read())
            self.events = asyncio.Queue(maxsize=8)

        async def observations(self):
            while True:
                yield await self.events.get()

    source = ConstructedSource()
    app = create_app(provider=source, database_path=database, paper_database_path=database,
        paper_market_mode="constructed", clock=lambda: source.now)
    network = {"external_network_attempts": 0}
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex
    original_lifespan = app.router.lifespan_context

    def permit_local(address):
        if isinstance(address, tuple) and address:
            if address[0] == "localhost":
                return
            try:
                if ipaddress.ip_address(address[0]).is_loopback:
                    return
            except ValueError:
                pass
        network["external_network_attempts"] += 1
        raise OSError("External network is disabled for this constructed check.")

    def local_connect(connection, address):
        permit_local(address)
        return original_connect(connection, address)

    def local_connect_ex(connection, address):
        permit_local(address)
        return original_connect_ex(connection, address)

    @asynccontextmanager
    async def guarded_lifespan(application):
        with patch.object(socket.socket, "connect", local_connect), patch.object(socket.socket, "connect_ex", local_connect_ex):
            async with original_lifespan(application):
                yield

    app.router.lifespan_context = guarded_lifespan

    @app.get("/api/pnl-fixture/network")
    async def network_evidence():
        return {**network, "source": SOURCE, "data_mode": "constructed"}

    @app.post("/api/pnl-fixture/advance", status_code=202)
    async def advance(step: Literal["buy", "form110", "mark110", "sell", "form95", "mark95", "close"]):
        before = await asyncio.to_thread(fixture_evidence, database)
        second, price, previous_rows, target_snapshots = {
            "buy": (10, 100, 1, 1), "form110": (50, 110, 2, 1), "mark110": (60, None, 3, 2),
            "sell": (70, 110, 3, 3), "form95": (110, 95, 4, 3), "mark95": (120, None, 5, 4),
            "close": (130, 105, 5, 5),
        }[step]
        if before["observation_count"] != previous_rows:
            raise HTTPException(409, "The constructed sequence is out of order.")
        if price is None:
            source.now = START + timedelta(seconds=second)
        else:
            event = observation(second, price)
            source.now = event.received_at
            await source.events.put(event)
        target_rows = previous_rows + (price is not None)
        try:
            async with asyncio.timeout(5):
                while True:
                    evidence = await asyncio.to_thread(fixture_evidence, database)
                    if (evidence["observation_count"] == target_rows and len(evidence["snapshots"]) == target_snapshots
                            and all(row["last_processed_observation_id"] == target_rows for row in evidence["accounts"])):
                        return {"observation_count": target_rows, "snapshot_count": target_snapshots}
                    await asyncio.sleep(0.01)
        except TimeoutError:
            raise HTTPException(500, "Normal constructed processing did not reach its expected result.") from None

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "inspect"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        seed_pnl_fixture(args.path)
    print(json.dumps(fixture_evidence(args.path)))


if __name__ == "__main__":
    main()
