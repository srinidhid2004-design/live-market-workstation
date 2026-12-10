"""Disposable constructed observations and an independent SQL accounting oracle."""

import argparse
import asyncio
import hashlib
import json
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Literal

from app.migrations import guard_writable_target, migrate_database, validate_schema
from app.observations import UNIX_EPOCH, Observation, ObservationStore


START = datetime.fromisoformat("2026-11-09T14:30:00Z")
SOURCE = "constructed_test"


def constructed_observation(ordinal: int, price: int) -> Observation:
    source_time = START + timedelta(seconds=ordinal * 10)
    return Observation(
        source_name=SOURCE, ticker="AAPL",
        source_timestamp=(source_time - UNIX_EPOCH) // timedelta(seconds=1),
        source_timestamp_unit="s", received_at=source_time + timedelta(seconds=1), price=price,
        source_fields={"fixture": "Prompt 09H constructed"},
    )


def seed_paper_fixture(path: Path) -> None:
    path = Path(path)
    path.touch(exist_ok=False)
    store = ObservationStore(path)
    store.record(constructed_observation(0, 99))
    migrate_database(path)


def _digest(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest()


def _fraction(row: dict, prefix: str) -> Fraction | None:
    numerator, denominator = row[prefix + "_num"], row[prefix + "_den"]
    return None if numerator is None else Fraction(int(numerator), int(denominator))


def _exact(value: Fraction | None) -> dict[str, str] | None:
    return None if value is None else {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def independent_ledger(accounts: list[dict], fills: list[dict], snapshots: list[dict]) -> list[dict]:
    """Derive balances from raw fills, without importing production account math."""
    results = []
    for account in accounts:
        cash, quantity, average, realized = Fraction(Decimal(account["initial_cash_dec"])), 0, None, Fraction(0)
        steps = []
        selected = [fill for fill in fills if fill["account_id"] == account["account_id"]]
        for index, fill in enumerate(selected, 1):
            price, amount = Fraction(Decimal(fill["price_dec"])), fill["quantity"]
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
            assert fill["position_version_before"] == index - 1
            assert fill["position_version_after"] == index
            matching = [row for row in snapshots if row["fill_id"] == fill["fill_id"]]
            assert len(matching) == 1
            snapshot = matching[0]
            assert snapshot["event_type"] == "fill" and snapshot["observed_prefix_id"] == fill["observation_id"]
            assert snapshot["position_version"] == index
            assert Fraction(Decimal(snapshot["cash_dec"])) == cash and snapshot["position_quantity"] == quantity
            assert _fraction(snapshot, "average_cost") == average and _fraction(snapshot, "realized_pnl") == realized
            market_value = quantity * price
            unrealized = quantity * (price - average) if average is not None else Fraction(0)
            assert Fraction(Decimal(snapshot["valuation_price_dec"])) == price
            assert Fraction(Decimal(snapshot["market_value_dec"])) == market_value
            assert Fraction(Decimal(snapshot["equity_dec"])) == cash + market_value
            assert _fraction(snapshot, "unrealized_pnl") == unrealized
            assert _fraction(snapshot, "total_pnl") == realized + unrealized
            assert realized + unrealized == cash + market_value - Fraction(Decimal(account["initial_cash_dec"]))
            steps.append({
                "fill_id": fill["fill_id"], "order_id": fill["order_id"], "observation_id": fill["observation_id"],
                "snapshot_id": snapshot["snapshot_id"], "cash": _exact(cash), "quantity": quantity,
                "average_cost": _exact(average), "realized_pnl": _exact(realized),
                "position_version": index, "state_version": fill["state_version_after"],
            })
        assert Fraction(Decimal(account["cash_dec"])) == cash
        assert _fraction(account, "realized_pnl") == realized
        results.append({"account_id": account["account_id"], "steps": steps,
            "cash": _exact(cash), "quantity": quantity, "average_cost": _exact(average), "realized_pnl": _exact(realized)})
    return results


def fixture_evidence(path: Path) -> dict:
    path = Path(path).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN")
        rows = lambda table, order: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY {order}")]
        observations = rows("observations", "observation_id")
        accounts = rows("paper_accounts", "account_id")
        positions = rows("paper_positions", "account_id")
        orders = rows("paper_orders", "order_id")
        for order in orders:
            # Keep immutable evidence fingerprints, never print internal session evidence.
            order.pop("basis_context_json")
        fills = rows("paper_fills", "fill_id")
        snapshots = rows("paper_pnl_snapshots", "snapshot_id")
        return {
            "schema_version": connection.execute("PRAGMA user_version").fetchone()[0],
            "integrity": connection.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_errors": len(connection.execute("PRAGMA foreign_key_check").fetchall()),
            "sidecars": len(list(path.parent.glob(path.name + "-*"))),
            "observations": observations, "observation_count": len(observations),
            "observations_sha256": _digest(observations), "baseline_sha256": _digest(observations[:1]),
            "accounts": accounts, "positions": positions, "orders": orders, "fills": fills, "snapshots": snapshots,
            "independent_ledger": independent_ledger(accounts, fills, snapshots),
        }


def create_paper_test_app():
    """Inject constructed input through the normal recorder and account observer."""
    import os
    import ipaddress
    import socket
    from unittest.mock import patch

    database = guard_writable_target(Path(os.environ["PAPER_TEST_DB"]))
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
            existing = ObservationStore(database).read()
            self.now = max(datetime.fromisoformat(row.receipt_time_utc) for row in existing)
            self.events = asyncio.Queue(maxsize=8)

        async def observations(self):
            # Existing rows are restored by MarketFeed; restart never redelivers them.
            while True:
                yield await self.events.get()

    source = ConstructedSource()
    application = create_app(
        provider=source, database_path=database, paper_database_path=database,
        paper_market_mode="constructed", clock=lambda: source.now,
    )
    network = {"external_network_attempts": 0}
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_lifespan = application.router.lifespan_context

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
    async def guarded_lifespan(app):
        with patch.object(socket.socket, "connect", local_connect), patch.object(socket.socket, "connect_ex", local_connect_ex):
            async with original_lifespan(app):
                yield

    application.router.lifespan_context = guarded_lifespan

    @application.get("/api/paper-fixture/network")
    async def network_evidence():
        return {**network, "source": SOURCE, "data_mode": "constructed"}

    @application.post("/api/paper-fixture/advance", status_code=202)
    async def advance(step: Literal["buy", "sell", "close"]):
        ordinal, price = {"buy": (1, 100), "sell": (2, 110), "close": (3, 105)}[step]
        before = await asyncio.to_thread(fixture_evidence, database)
        if before["observation_count"] != ordinal:
            raise HTTPException(409, "The constructed sequence has already advanced or is out of order.")
        observation = constructed_observation(ordinal, price)
        source.now = observation.received_at
        await source.events.put(observation)
        try:
            async with asyncio.timeout(5):
                while True:
                    evidence = await asyncio.to_thread(fixture_evidence, database)
                    if evidence["observation_count"] == ordinal + 1 and all(
                        row["last_processed_observation_id"] == ordinal + 1 for row in evidence["accounts"]
                    ):
                        return {"observation_id": ordinal + 1, "price": price}
                    await asyncio.sleep(0.01)
        except TimeoutError:
            raise HTTPException(500, "The constructed observation did not complete its normal processing.") from None

    return application


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "inspect"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        seed_paper_fixture(args.path)
    print(json.dumps(fixture_evidence(args.path)))


if __name__ == "__main__":
    main()
