"""Bounded HTTP access to explicitly enabled simulated backtest storage."""

import asyncio
import json
import re

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, Request

from .backtest_store import (
    BacktestConflict, BacktestNotFound, BacktestUnavailable, BacktestValidation,
)
from .market_feed import _finish_store_work


MAX_IMPORT_BODY_BYTES = 16 * 1024 * 1024
MAX_RUN_BODY_BYTES = 16_384
MAX_QUERY_BYTES = 2048
ERRORS = (BacktestValidation, BacktestConflict, BacktestNotFound, BacktestUnavailable)


def _error(error):
    if isinstance(error, BacktestNotFound):
        return HTTPException(404, {"code": "not_found", "message": "Simulated dataset or backtest was not found."})
    if isinstance(error, BacktestUnavailable):
        return HTTPException(503, {"code": "storage_unavailable", "message": "Simulated backtest storage is unavailable."})
    code = getattr(error, "code", "invalid_request")
    if not isinstance(code, str) or re.fullmatch(r"[a-z_]{1,48}", code) is None:
        code = "invalid_request"
    return HTTPException(409 if isinstance(error, BacktestConflict) else 422,
        {"code": code, "message": "Review the simulated backtest dataset and settings."})


async def _call(work, *args, **kwargs):
    """Drain an owned SQL operation before propagating HTTP cancellation."""
    async def operation():
        with CancelScope(shield=True):
            return await _finish_store_work(work, *args, **kwargs)

    task = asyncio.create_task(operation())
    try:
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # AnyIO's level cancellation can otherwise interrupt a plain drain.
            with CancelScope(shield=True):
                while not task.done():
                    try:
                        await asyncio.shield(task)
                    except asyncio.CancelledError:
                        if task.cancelled():
                            raise
                task.result()
            raise
    except ERRORS as error:
        raise _error(error) from None
    except Exception:
        raise _error(BacktestUnavailable()) from None


def _query(request, *, page=False, runs=False):
    query = request.query_params
    keys = [key for key, _ in query.multi_items()]
    allowed = {"limit", "cursor"} if page else set()
    if runs:
        allowed |= {"dataset_id", "request_id"}
    if (len(request.scope.get("query_string", b"")) > MAX_QUERY_BYTES
            or len(keys) != len(set(keys)) or not set(keys) <= allowed):
        raise _error(BacktestValidation())
    if not page:
        return {}
    limit = query.get("limit", "100")
    if re.fullmatch(r"[0-9]{1,3}", limit) is None or not 1 <= int(limit) <= 100:
        raise _error(BacktestValidation())
    cursor = query.get("cursor")
    if cursor is not None and (re.fullmatch(r"(?:0|[1-9][0-9]{0,18})", cursor) is None
            or int(cursor) > 9_223_372_036_854_775_807):
        raise _error(BacktestValidation())
    result = {"limit": int(limit), "cursor": cursor}
    if runs:
        result.update({key: query[key] for key in ("dataset_id", "request_id") if key in query})
    return result


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _constant(_):
    raise ValueError


async def _body(request, maximum):
    _query(request)
    data = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > maximum:
                    raise ValueError
        result = json.loads(data, object_pairs_hook=_unique, parse_constant=_constant)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (ValueError, UnicodeError, TimeoutError, RecursionError):
        raise _error(BacktestValidation()) from None


def backtest_router(store):
    router = APIRouter(prefix="/api/backtests")

    def require():
        if store is None:
            raise _error(BacktestUnavailable())
        return store

    @router.get("/datasets")
    async def datasets(request: Request):
        configured = require()
        return await _call(configured.datasets, **_query(request, page=True))

    @router.post("/datasets/import", status_code=201)
    async def import_dataset(request: Request):
        configured = require()
        return await _call(configured.import_dataset, await _body(request, MAX_IMPORT_BODY_BYTES))

    @router.get("")
    async def runs(request: Request):
        configured = require()
        return await _call(configured.runs, **_query(request, page=True, runs=True))

    @router.post("", status_code=201)
    async def run(request: Request):
        configured = require()
        return await _call(configured.run, await _body(request, MAX_RUN_BODY_BYTES))

    @router.get("/{run_id}")
    async def get_run(run_id: str, request: Request):
        configured = require()
        _query(request)
        return await _call(configured.get_run, run_id)

    @router.get("/{run_id}/decisions")
    async def decisions(run_id: str, request: Request):
        configured = require()
        return await _call(configured.decisions, run_id, **_query(request, page=True))

    @router.get("/{run_id}/candles")
    async def candles(run_id: str, request: Request):
        configured = require()
        return await _call(configured.candles, run_id, **_query(request, page=True))

    @router.get("/{run_id}/orders")
    async def orders(run_id: str, request: Request):
        configured = require()
        return await _call(configured.orders, run_id, **_query(request, page=True))

    @router.get("/{run_id}/fills")
    async def fills(run_id: str, request: Request):
        configured = require()
        return await _call(configured.fills, run_id, **_query(request, page=True))

    @router.get("/{run_id}/equity")
    async def equity(run_id: str, request: Request):
        configured = require()
        return await _call(configured.equity, run_id, **_query(request, page=True))

    return router
