"""Bind simulated execution to server-owned feed and replay arrival prefixes."""

import asyncio
import re
import secrets
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .indicators import candle_fingerprint
from .market_feed import _finish_store_work
from .paper_accounts import PaperConflict, PaperNotFound, StreamSnapshot


COOKIE_NAME = "paper_stream"
COOKIE_PATTERN = re.compile(r"[0-9a-f]{64}")
MAX_SESSIONS = 16
MAX_CONTEXT_ACCOUNTS = 1000
MAX_ATTACHMENTS = MAX_SESSIONS * MAX_CONTEXT_ACCOUNTS


def owner_cookie(cookies):
    value = cookies.get(COOKIE_NAME, "")
    return value if COOKIE_PATTERN.fullmatch(value) else None


def _utc(value):
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z") if value else None


@dataclass
class ReplayExecution:
    owner: str
    epoch: str
    selection: object
    cursor: object
    watermark: datetime | None = None
    price: object | None = None
    failed: bool = False


class PaperStreams:
    def __init__(self, store, *, clock, market_mode=None, same_database=False):
        self.store = store
        self.clock = clock
        self.market_mode = market_mode
        self.same_database = same_database
        self.lock = asyncio.Lock()
        self.feed = None
        self.market_epoch = secrets.token_hex(16)
        self.market_watermark = None
        self.market_price = None
        self.market_failed = False
        self.sessions = {}
        self.attachments = {}

    @staticmethod
    def _eligible(row, watermark, replay=False):
        source = datetime.fromisoformat(row.source_time_utc)
        receipt = datetime.fromisoformat(row.receipt_time_utc)
        return (row.revision_of is None and row.price > 0
                and (watermark is None or source >= watermark)
                and (replay or timedelta(0) <= receipt - source <= timedelta(seconds=120)))

    async def _accounts(self, source, mode):
        result, cursor = [], None
        while True:
            page = await _finish_store_work(self.store.list_accounts, source=source, data_mode=mode, cursor=cursor)
            result.extend(page["items"])
            if len(result) > MAX_CONTEXT_ACCOUNTS:
                raise PaperConflict("context_unavailable")
            cursor = page["next_cursor"]
            if cursor is None:
                return result

    def _market_mode(self, feed):
        if feed.provider is None or not self.same_database:
            return None
        if feed.provider.data_mode == "live":
            return "live"
        return "constructed" if self.market_mode == "constructed" else None

    def _market_snapshot(self, interval):
        feed = self.feed
        mode = self._market_mode(feed) if feed else None
        if not mode or self.market_failed or feed._closed:
            raise PaperConflict("context_unavailable")
        return StreamSnapshot(feed.source, mode, self.clock(), interval=interval,
            observation_id=feed._observation_id, source_watermark=self.market_watermark,
            price=self.market_price, generation=self.market_epoch)

    async def market_ready(self, feed):
        # Called only while feed._lock is held. The same order is used by HTTP.
        async with self.lock:
            self.feed = feed
            if not self._market_mode(feed):
                return
            try:
                rows = ([] if feed._observation_id is None else await _finish_store_work(
                    self.store.read_prefix, feed.source, feed._observation_id))
                accounts = await self._accounts(feed.source, self._market_mode(feed))
                for row in rows:
                    if self._eligible(row, self.market_watermark):
                        self.market_watermark = datetime.fromisoformat(row.source_time_utc)
                        self.market_price = row.price
                    snapshot = replace(self._market_snapshot("1m"), observation_id=row.observation_id)
                    for account in accounts:
                        await _finish_store_work(self.store.process_observation, account["account_id"],
                            account["context_id"], row, snapshot=snapshot)
            except Exception:
                self.market_failed = True

    async def market_observation(self, feed, observation_id):
        async with self.lock:
            if self.market_failed or not self._market_mode(feed):
                return
            try:
                row = await _finish_store_work(self.store.read_observation, observation_id)
                if self._eligible(row, self.market_watermark):
                    self.market_watermark = datetime.fromisoformat(row.source_time_utc)
                    self.market_price = row.price
                snapshot = self._market_snapshot("1m")
                for account in await self._accounts(feed.source, snapshot.data_mode):
                    await _finish_store_work(self.store.process_observation, account["account_id"],
                        account["context_id"], row, snapshot=snapshot)
            except Exception:
                # Stop paper execution at the failed arrival, preserving normal chart delivery.
                self.market_failed = True

    async def replay_open(self, owner, selection, cursor):
        if owner is None or not self.same_database:
            return None
        async with self.lock:
            old = self.sessions.pop(owner, None)
            if old:
                self._retire(old)
            if len(self.sessions) >= MAX_SESSIONS:
                return None
            session = ReplayExecution(owner, secrets.token_hex(16), selection, cursor)
            self.sessions[owner] = session
            return session

    def _retire(self, session):
        self.attachments = {key: epoch for key, epoch in self.attachments.items() if epoch != session.epoch}

    async def replay_close(self, session):
        if session is None:
            return
        async with self.lock:
            self._retire(session)
            if self.sessions.get(session.owner) is session:
                self.sessions.pop(session.owner)

    def _replay_snapshot(self, session, interval):
        if session.failed or self.sessions.get(session.owner) is not session:
            raise PaperConflict("context_unavailable")
        cursor, selection = session.cursor, session.selection
        return StreamSnapshot(selection.source, "replay", cursor.evaluated_at, interval=interval,
            observation_id=cursor.observation.observation_id if cursor.observation else None,
            source_watermark=session.watermark, price=session.price,
            replay_start=datetime.fromisoformat(selection.start), replay_end=datetime.fromisoformat(selection.end),
            generation=session.epoch)

    async def replay_transition(self, session, operation, *, arrival=False, reset=False):
        if session is None:
            return await _finish_store_work(operation)
        async with self.lock:
            history = await _finish_store_work(operation)
            if self.sessions.get(session.owner) is not session:
                return history
            if reset:
                self._retire(session)
                session.epoch = secrets.token_hex(16)
                session.watermark = session.price = None
                session.failed = False
            elif arrival and not session.failed:
                try:
                    row = session.cursor.observation
                    if self._eligible(row, session.watermark, replay=True):
                        session.watermark = datetime.fromisoformat(row.source_time_utc)
                        session.price = row.price
                    snapshot = self._replay_snapshot(session, session.selection.interval)
                    for account in await self._accounts(snapshot.source, "replay"):
                        if self.attachments.get(account["context_id"]) == session.epoch:
                            await _finish_store_work(self.store.process_observation, account["account_id"],
                                account["context_id"], row, snapshot=snapshot)
                except Exception:
                    session.failed = True
            return history

    @asynccontextmanager
    async def capture(self, mode, owner, interval, account=None):
        if mode == "market" and self.feed is not None:
            async with self.feed._lock:
                async with self.lock:
                    interval = interval or "1m"
                    snapshot = self._market_snapshot(interval)
                    if account is not None and (account["data_mode"] != snapshot.data_mode or account["source"] != snapshot.source):
                        raise PaperConflict("context_unavailable")
                    history = await _finish_store_work(self.feed._history, interval, snapshot.evaluated_at)
                    snapshot = replace(snapshot, evidence={"candle_fingerprint": candle_fingerprint(
                        history["candles"], history["metadata"]), "availability": "backend_candles"})
                    yield snapshot
        else:
            async with self.lock:
                session = self.sessions.get(owner) if mode == "replay" and owner else None
                if session is None or (account is not None and self.attachments.get(account["context_id"]) != session.epoch):
                    raise PaperConflict("context_unavailable")
                interval = interval or session.selection.interval
                snapshot = self._replay_snapshot(session, interval)
                history = await _finish_store_work(session.cursor.frame)
                # The cursor's selection interval is authoritative for replay evidence.
                if interval != session.selection.interval:
                    raise PaperConflict("context_unavailable")
                snapshot = replace(snapshot, evidence={"candle_fingerprint": candle_fingerprint(
                    history["candles"], history["metadata"]), "availability": "backend_candles",
                    "execution_scope": "selected_replay_arrivals_only", "preselection_context_execution_eligible": False})
                yield snapshot

    def attach(self, account, snapshot):
        if snapshot.data_mode == "replay":
            self.attachments[account["context_id"]] = snapshot.generation

    def check_attachment_capacity(self, snapshot):
        if snapshot.data_mode == "replay" and len(self.attachments) >= MAX_ATTACHMENTS:
            raise PaperConflict("context_unavailable")

    @staticmethod
    def public_context(snapshot):
        return {"source": snapshot.source, "data_mode": snapshot.data_mode, "symbol": snapshot.symbol,
            "interval": snapshot.interval, "evaluation_time": _utc(snapshot.evaluated_at),
            "generation": snapshot.generation, "replay_start": _utc(snapshot.replay_start),
            "replay_end": _utc(snapshot.replay_end)}
