"""Read-only grounding plus checked simulated actions for Part 4.3."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import re
import struct
import zlib
from collections import OrderedDict, defaultdict, deque
from collections.abc import Mapping

from .ai_provider import AIProvider, ProviderFailure
from .backtest_store import BacktestNotFound, BacktestUnavailable, BacktestValidation
from .market_feed import _finish_store_work
from .paper_accounts import PaperConflict, PaperNotFound, PaperUnavailable, PaperValidation


REQUEST_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
SDP_LIMIT = 65_536
QUESTION_LIMIT = 500
PNG_LIMIT = 1_500_000
RESULT_LIMIT = 128
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
STORE_ERRORS = (BacktestNotFound, BacktestUnavailable, BacktestValidation,
    PaperConflict, PaperNotFound, PaperUnavailable, PaperValidation)


class AIServiceError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _canonical(value: object) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
            allow_nan=False).encode("ascii")
    except (TypeError, ValueError, OverflowError):
        raise AIServiceError("invalid_context") from None


def _version(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _signal(value: object) -> str:
    return {"up": "upward", "down": "downward", "none": "none"}.get(value, "unavailable")


def _png(data_url: object) -> tuple[bytes, dict[str, object]]:
    prefix = "data:image/png;base64,"
    if not isinstance(data_url, str) or not data_url.startswith(prefix) or len(data_url) > PNG_LIMIT * 2:
        raise AIServiceError("invalid_chart_image")
    try:
        data = base64.b64decode(data_url[len(prefix):], validate=True)
    except (ValueError, binascii.Error):
        raise AIServiceError("invalid_chart_image") from None
    if not 64 <= len(data) <= PNG_LIMIT or not data.startswith(PNG_SIGNATURE):
        raise AIServiceError("invalid_chart_image")
    offset, width, height, ended = len(PNG_SIGNATURE), None, None, False
    while offset < len(data):
        if offset + 12 > len(data):
            raise AIServiceError("invalid_chart_image")
        size = int.from_bytes(data[offset:offset + 4], "big")
        kind = data[offset + 4:offset + 8]
        finish = offset + 12 + size
        if size > PNG_LIMIT or finish > len(data):
            raise AIServiceError("invalid_chart_image")
        body = data[offset + 8:offset + 8 + size]
        crc = int.from_bytes(data[offset + 8 + size:finish], "big")
        if zlib.crc32(kind + body) & 0xffffffff != crc:
            raise AIServiceError("invalid_chart_image")
        if kind == b"IHDR":
            if width is not None or size != 13:
                raise AIServiceError("invalid_chart_image")
            width, height = struct.unpack(">II", body[:8])
            if not 1 <= width <= 4096 or not 1 <= height <= 4096 or width * height > 8_000_000:
                raise AIServiceError("invalid_chart_image")
        if kind == b"IEND":
            if size != 0:
                raise AIServiceError("invalid_chart_image")
            ended = True
        offset = finish
        if ended:
            break
    if not ended or offset != len(data) or width is None or height is None:
        raise AIServiceError("invalid_chart_image")
    return data, {"media_type": "image/png", "width": width, "height": height,
        "byte_length": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class AIService:
    """One bounded AAPL workflow with Python validation before paper action."""

    def __init__(self, *, provider: AIProvider, backtest_store=None, paper_streams=None):
        self.provider = provider
        self.backtest_store = backtest_store
        self.paper_streams = paper_streams
        self.paper_store = paper_streams.store if paper_streams else None
        self._results: OrderedDict[tuple[str, str], dict[str, object]] = OrderedDict()
        self._latest: dict[str, dict[str, object]] = {}
        self._chat = defaultdict(lambda: deque(maxlen=6))
        self._cycle_lock = asyncio.Lock()

    def status(self) -> dict[str, object]:
        return {
            "provider_state": self.provider.state,
            "provider": self.provider.provider_name,
            "models": {
                "responses": self.provider.response_model,
                "vision": self.provider.vision_model,
                "realtime": self.provider.realtime_model,
            },
            "live_requires_explicit_opt_in": True,
            "trading_mode": "simulated_only",
        }

    async def _all(self, method, *args, **kwargs) -> list[dict[str, object]]:
        items, cursor = [], None
        while True:
            page = await _finish_store_work(method, *args, cursor=cursor, limit=100, **kwargs)
            items.extend(page["items"])
            if len(items) > 10_000:
                raise AIServiceError("context_unavailable")
            cursor = page["next_cursor"]
            if cursor is None:
                return items

    async def _account(self, account_id: object | None) -> dict[str, object]:
        if self.paper_store is None:
            raise AIServiceError("account_unavailable")
        try:
            if account_id is not None:
                if not isinstance(account_id, str):
                    raise AIServiceError("invalid_request")
                account = await _finish_store_work(self.paper_store.get_account, account_id)
            else:
                accounts = await self._all(self.paper_store.list_accounts)
                active = [item for item in accounts if item.get("state") == "active"]
                if len(active) != 1:
                    raise AIServiceError("select_one_simulated_account")
                account = active[0]
        except AIServiceError:
            raise
        except STORE_ERRORS:
            raise AIServiceError("account_unavailable") from None
        if account.get("state") != "active" or account.get("symbol") != "AAPL":
            raise AIServiceError("account_unavailable")
        return account

    async def _historical(self, run_id: object | None, candle_index: object | None):
        if self.backtest_store is None:
            raise AIServiceError("historical_context_unavailable")
        try:
            runs = await self._all(self.backtest_store.runs)
            eligible = [run for run in runs if (
                run.get("status") == "completed"
                and run.get("settings", {}).get("short_window") == 5
                and run.get("settings", {}).get("long_window") == 20
                and run.get("dataset", {}).get("origin_type") == "historical_yahoo"
                and run.get("dataset", {}).get("source_name") == "yahoo_finance"
                and run.get("dataset", {}).get("symbol") == "AAPL"
                and run.get("dataset", {}).get("interval") == "1d"
            )]
            if run_id is None:
                if not eligible:
                    raise AIServiceError("historical_context_unavailable")
                run = max(eligible, key=lambda value: int(value["run_id"]))
            else:
                if not isinstance(run_id, str) or not run_id.isdigit():
                    raise AIServiceError("invalid_request")
                matches = [item for item in eligible if item["run_id"] == run_id]
                if len(matches) != 1:
                    raise AIServiceError("historical_context_unavailable")
                run = matches[0]
            decisions, candles = await asyncio.gather(
                self._all(self.backtest_store.decisions, run["run_id"]),
                self._all(self.backtest_store.candles, run["run_id"]),
            )
        except AIServiceError:
            raise
        except STORE_ERRORS:
            raise AIServiceError("historical_context_unavailable") from None
        by_index = {item["candle_index"]: item for item in candles}
        if candle_index is None:
            candidates = [item for item in decisions if item.get("long_sma") is not None]
            if not candidates:
                raise AIServiceError("historical_context_unavailable")
            decision = candidates[-1]
        else:
            if type(candle_index) is not int or not 0 <= candle_index <= 1_000_000:
                raise AIServiceError("invalid_request")
            matches = [item for item in decisions if item.get("candle_index") == candle_index]
            if len(matches) != 1 or matches[0].get("long_sma") is None:
                raise AIServiceError("historical_context_unavailable")
            decision = matches[0]
        candle = by_index.get(decision["candle_index"])
        if not candle or not candle.get("is_complete") or candle.get("candle_fingerprint") != decision.get("candle_fingerprint"):
            raise AIServiceError("historical_context_unavailable")
        return run, decision, candle

    async def context(self, *, account_id=None, run_id=None, candle_index=None) -> dict[str, object]:
        account, selected = await asyncio.gather(
            self._account(account_id), self._historical(run_id, candle_index),
        )
        run, decision, candle = selected
        valuation = account.get("valuation") if isinstance(account.get("valuation"), Mapping) else {}
        metadata = run["dataset"].get("metadata", {})
        injected = isinstance(metadata, Mapping) and metadata.get("injected_fixture") is True
        context = {
            "market": {
                "symbol": "AAPL", "interval": "1d", "source": "yahoo_finance",
                "source_label": ("Injected historical provider fixture" if injected
                    else "Yahoo Finance historical snapshot"),
                "data_mode": "injected_historical_fixture" if injected else "historical_static",
                "candle_timestamp_utc": candle["timestamp_utc"],
                "candle_end_utc": candle["end_time_utc"],
                "available_at_utc": candle["available_at_utc"], "is_complete": True,
                "candle_index": candle["candle_index"], "close": candle["close_dec"],
                "candle_fingerprint": candle["candle_fingerprint"],
                "dataset_id": run["dataset_id"], "run_id": run["run_id"],
                "dataset_content_hash": run["dataset"]["content_hash"],
                "dataset_provenance_hash": run["dataset"]["provenance_hash"],
            },
            "sma": {
                "short_window": 5, "long_window": 20,
                "short_value": decision["display"]["short_sma"],
                "long_value": decision["display"]["long_sma"],
                "side": decision["current_side"], "signal": _signal(decision["signal"]),
                "calculation": "completed_candles_only",
            },
            "simulated_account": {
                "account_id": account["account_id"], "context_id": account["context_id"],
                "state_version": account["state_version"], "position_version": account["position_version"],
                "cash": account["cash_dec"], "position_quantity": account["quantity"],
                "average_cost": account["average_cost"], "realized_pnl": account["realized_pnl"],
                "unrealized_pnl": valuation.get("unrealized_pnl"),
                "equity": valuation.get("equity_dec"), "pending_order_count": account["pending_order_count"],
                "source": account["source"], "data_mode": account["data_mode"], "simulated": True,
            },
            "execution_policy": {
                "quantity": 1, "orders": "simulated_only", "broker": "none",
                "fill_rule": account["fill_rule"],
                "historical_signal_is_static": True,
                "execution_stream_is_separately_labeled": True,
            },
        }
        return {"context_version": _version(context), "context": context}

    async def decide(self, **selection) -> dict[str, object]:
        prepared = await self.context(**selection)
        try:
            decision = await self.provider.decision(prepared["context"])
            status, failure = "completed", None
        except ProviderFailure as error:
            decision, status, failure = None, "failed", error.code
        return {**prepared, "provider_state": self.provider.state, "status": status,
            "decision": decision, "failure_code": failure, "read_only": True}

    @staticmethod
    def _skip(prepared, decision, reason, account, *, failure_code=None):
        return {
            **prepared, "provider_state": prepared.get("provider_state"),
            "model_decision": decision, "sma_signal": prepared["context"]["sma"]["signal"],
            "validation_outcome": "skipped", "action": "skipped", "skip_reason": reason,
            "failure_code": failure_code, "resulting_simulated_account": account,
            "simulated": True, "broker": "none", "duplicate": False,
        }

    def _remember(self, key, result):
        self._results[key] = result
        self._results.move_to_end(key)
        while len(self._results) > RESULT_LIMIT:
            self._results.popitem(last=False)
        self._latest[key[0]] = result
        return result

    async def run_cycle(self, *, request_id, context_version, account_id=None, run_id=None,
                        candle_index=None, owner=None) -> dict[str, object]:
        if not isinstance(request_id, str) or REQUEST_ID.fullmatch(request_id) is None:
            raise AIServiceError("invalid_request_id")
        if not isinstance(context_version, str) or re.fullmatch(r"[0-9a-f]{64}", context_version) is None:
            raise AIServiceError("invalid_context_version")
        async with self._cycle_lock:
            account = await self._account(account_id)
            key = account["account_id"], request_id
            if key in self._results:
                result = dict(self._results[key])
                result.update({
                    "validation_outcome": "skipped", "action": "skipped",
                    "skip_reason": "duplicate_request", "failure_code": None,
                    "resulting_simulated_account": account, "duplicate": True,
                })
                return result
            prepared = await self.context(account_id=account["account_id"], run_id=run_id, candle_index=candle_index)
            prepared["provider_state"] = self.provider.state
            if prepared["context_version"] != context_version:
                return self._remember(key, self._skip(prepared, None, "stale_context", account))
            try:
                decision = await self.provider.decision(prepared["context"])
            except ProviderFailure as error:
                return self._remember(key, self._skip(prepared, None, "model_unavailable", account,
                    failure_code=error.code))
            # The model call is outside execution authority. Rebuild every fact afterwards.
            current = await self.context(account_id=account["account_id"], run_id=run_id, candle_index=candle_index)
            if current["context_version"] != context_version:
                return self._remember(key, self._skip(prepared, decision, "stale_context",
                    await self._account(account["account_id"])))
            account = await self._account(account["account_id"])
            signal, proposed = prepared["context"]["sma"]["signal"], decision["decision"]
            if proposed == "hold":
                return self._remember(key, self._skip(prepared, decision, "model_hold", account))
            if proposed == "buy" and signal != "upward" or proposed == "sell" and signal != "downward":
                return self._remember(key, self._skip(prepared, decision, "model_signal_disagreement", account))
            if account["pending_order_count"]:
                return self._remember(key, self._skip(prepared, decision, "pending_order_exists", account))
            if proposed == "sell" and account["quantity"] < 1:
                return self._remember(key, self._skip(prepared, decision, "position_quantity_unavailable", account))
            if proposed == "buy" and float(account["cash_dec"]) <= 0:
                return self._remember(key, self._skip(prepared, decision, "insufficient_cash", account))
            if self.paper_streams is None:
                return self._remember(key, self._skip(prepared, decision, "execution_context_unavailable", account))
            mode = "replay" if account["data_mode"] == "replay" else "market"
            try:
                async with self.paper_streams.capture(mode, owner, "1m", account) as snapshot:
                    basis = await _finish_store_work(self.paper_store.basis, account["account_id"], snapshot)
                    payload = {
                        **basis, "request_id": request_id, "action": proposed, "quantity": 1,
                        "context_id": account["context_id"], "symbol": "AAPL",
                        "expected_position_version": account["position_version"],
                    }
                    outcome = await _finish_store_work(self.paper_store.action, account["account_id"], payload, snapshot)
            except STORE_ERRORS as error:
                reason = getattr(error, "code", "execution_context_unavailable")
                safe = reason if reason in {"stale_position_version", "pending_order_exists", "insufficient_cash",
                    "position_quantity_unavailable", "context_unavailable", "stale_evidence"} else "execution_context_unavailable"
                return self._remember(key, self._skip(prepared, decision, safe,
                    await self._account(account["account_id"])))
            result = {
                **prepared, "model_decision": decision, "sma_signal": signal,
                "validation_outcome": "accepted", "action": "submitted_simulated_order",
                "skip_reason": None, "failure_code": None, "paper_outcome": outcome["outcome"],
                "order": outcome["order"], "fill": outcome["fill"],
                "resulting_simulated_account": outcome["account"],
                "simulated": True, "broker": "none", "duplicate": False,
            }
            return self._remember(key, result)

    async def grounding(self, **selection) -> dict[str, object]:
        prepared = await self.context(**selection)
        account_id = prepared["context"]["simulated_account"]["account_id"]
        try:
            orders, fills = await asyncio.gather(
                _finish_store_work(self.paper_store.orders, account_id, limit=5),
                _finish_store_work(self.paper_store.fills, account_id, limit=5),
            )
        except STORE_ERRORS:
            raise AIServiceError("account_unavailable") from None
        return {"market": prepared["context"]["market"], "sma": prepared["context"]["sma"],
            "simulated_account": prepared["context"]["simulated_account"],
            "recent_orders": orders["items"][-5:], "recent_fills": fills["items"][-5:],
            "latest_bot_result": self._latest.get(account_id),
            "limitations": ["saved workstation data only", "read-only chat", "simulated trading only"]}

    async def chat(self, question: object, **selection) -> dict[str, object]:
        if not isinstance(question, str) or not 1 <= len(question) <= QUESTION_LIMIT or not question.isprintable():
            raise AIServiceError("invalid_question")
        question = question.strip()
        if not question:
            raise AIServiceError("invalid_question")
        grounding = await self.grounding(**selection)
        try:
            answer = await self.provider.chat(question, grounding)
        except ProviderFailure as error:
            return {"status": "failed", "failure_code": error.code, "answer": None,
                "grounding": grounding, "provider_state": self.provider.state, "read_only": True}
        account_id = grounding["simulated_account"]["account_id"]
        self._chat[account_id].append({"question": question, "answer": answer})
        return {"status": "completed", "failure_code": None, "answer": answer,
            "grounding": grounding, "history": list(self._chat[account_id]),
            "provider_state": self.provider.state, "read_only": True}

    async def vision(self, image_data_url: object, metadata: object, **selection) -> dict[str, object]:
        _data, image = _png(image_data_url)
        if not isinstance(metadata, Mapping) or set(metadata) != {
            "symbol", "interval", "source", "data_mode", "cutoff", "short_window", "long_window",
        }:
            raise AIServiceError("invalid_chart_metadata")
        clean = dict(metadata)
        if (clean["symbol"] != "AAPL" or clean["short_window"] != 5 or clean["long_window"] != 20
                or any(not isinstance(clean[key], str) or not 1 <= len(clean[key]) <= 80
                    for key in ("interval", "source", "data_mode", "cutoff"))):
            raise AIServiceError("invalid_chart_metadata")
        grounding = await self.context(**selection)
        supplied = {**clean, "image": image, "grounding_context_version": grounding["context_version"],
            "purpose": "explanation_only_cannot_trade"}
        try:
            interpretation = await self.provider.vision(image_data_url, supplied)
        except ProviderFailure as error:
            return {"status": "failed", "failure_code": error.code, "interpretation": None,
                "metadata": supplied, "provider_state": self.provider.state, "read_only": True}
        return {"status": "completed", "failure_code": None, "interpretation": interpretation,
            "metadata": supplied, "provider_state": self.provider.state, "read_only": True}

    async def audio(self, offer: object, **selection) -> dict[str, object]:
        if not isinstance(offer, str) or not 4 <= len(offer) <= SDP_LIMIT or not offer.startswith("v=0"):
            raise AIServiceError("invalid_sdp_offer")
        grounding = await self.grounding(**selection)
        compact = {
            "market": grounding["market"], "sma": grounding["sma"],
            "simulated_account": grounding["simulated_account"],
            "latest_bot_result": grounding["latest_bot_result"],
            "rules": "Explain only this saved snapshot. Read-only. Never place or claim to place an order.",
        }
        instructions = json.dumps(compact, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        try:
            session = await self.provider.exchange_sdp(offer, instructions)
        except ProviderFailure as error:
            return {"status": "failed", "failure_code": error.code, "answer_sdp": None,
                "provider_state": self.provider.state, "grounding": compact, "read_only": True}
        return {"status": "connected", "failure_code": None, **session,
            "provider_state": self.provider.state, "grounding": compact, "read_only": True}
