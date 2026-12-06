"""HTTP controls for explicitly enabled simulated accounts."""

import asyncio
import json
import re

from fastapi import APIRouter, HTTPException, Request
from anyio import CancelScope

from .market_feed import _finish_store_work
from .paper_accounts import PaperConflict, PaperNotFound, PaperUnavailable, PaperValidation
from .paper_streams import owner_cookie
from .timeframes import INTERVAL_MINUTES


ERRORS = (PaperValidation, PaperConflict, PaperNotFound, PaperUnavailable)


def _error(error):
    if isinstance(error, PaperNotFound):
        return HTTPException(404, {"code": "not_found", "message": "Simulated account or request was not found."})
    if isinstance(error, PaperUnavailable):
        return HTTPException(503, {"code": "storage_unavailable", "message": "Simulated account storage is unavailable."})
    code = getattr(error, "code", "invalid_request")
    if not isinstance(code, str) or not re.fullmatch(r"[a-z_]{1,48}", code):
        code = "invalid_request"
    return HTTPException(409 if isinstance(error, PaperConflict) else 422,
        {"code": code, "message": "Review the simulated account context and action."})


async def _call(work, *args, **kwargs):
    try:
        return await _finish_store_work(work, *args, **kwargs)
    except ERRORS as error:
        raise _error(error) from None
    except Exception:
        raise _error(PaperUnavailable()) from None


async def _commit_context(work, reconcile, *args):
    """Finish SQL and owned-context reconciliation before a cancelled response exits."""
    async def commit_and_reconcile():
        with CancelScope(shield=True):
            result = await _call(work, *args)
            reconcile(result)
            return result

    operation = asyncio.create_task(commit_and_reconcile())
    try:
        return await asyncio.shield(operation)
    except asyncio.CancelledError:
        # Starlette's AnyIO task group uses level cancellation: a plain gather
        # can be cancelled again while draining an already committed operation.
        with CancelScope(shield=True):
            while not operation.done():
                try:
                    await asyncio.shield(operation)
                except asyncio.CancelledError:
                    if operation.cancelled():
                        raise
            operation.result()
        raise


def _query(request, *, view=False, page=False, creation=False):
    query = request.query_params
    keys = [key for key, _ in query.multi_items()]
    allowed = ({"mode", "interval", "generation"} if view else set())
    allowed |= {"limit", "cursor"} if page else set()
    allowed |= {"creation_request_id"} if creation else set()
    if len(request.scope.get("query_string", b"")) > 1024 or len(keys) != len(set(keys)) or not set(keys) <= allowed:
        raise _error(PaperValidation())
    mode, interval = query.get("mode", "market"), query.get("interval", "1m")
    if mode not in {"market", "replay"} or interval not in INTERVAL_MINUTES:
        raise _error(PaperValidation())
    numbers = {}
    for name, default, maximum, minimum in (("generation", "0", 2_147_483_647, 0), ("limit", "100", 100, 1)):
        value = query.get(name, default)
        if not re.fullmatch(r"[0-9]{1,10}", value) or not minimum <= int(value) <= maximum:
            raise _error(PaperValidation())
        numbers[name] = int(value)
    cursor = query.get("cursor")
    if cursor is not None and (not re.fullmatch(r"[0-9]{1,19}", cursor) or not 1 <= int(cursor) <= 9_223_372_036_854_775_807):
        raise _error(PaperValidation())
    return mode, interval, numbers["generation"], {"limit": numbers["limit"], "cursor": cursor}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


async def _body(request):
    if request.query_params:
        raise _error(PaperValidation())
    data = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > 16_384:
                    raise ValueError
        value = json.loads(data, object_pairs_hook=_unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, UnicodeError, TimeoutError, RecursionError):
        raise _error(PaperValidation()) from None


def paper_router(streams):
    router = APIRouter(prefix="/api/paper/accounts")
    store = streams.store if streams else None

    def require():
        if store is None:
            raise _error(PaperUnavailable())
        return store

    @router.get("")
    async def accounts(request: Request):
        mode, interval, generation, page = _query(request, view=True, page=True, creation=True)
        require()
        creation = request.query_params.get("creation_request_id")
        if creation is not None:
            account = await _call(store.by_creation_request, creation)
            result = {"items": [account], "next_cursor": None}
        else:
            result = await _call(store.list_accounts, **page)
        context = None
        try:
            async with streams.capture(mode, owner_cookie(request.cookies), interval) as snapshot:
                context = streams.public_context(snapshot)
        except PaperConflict:
            pass
        return {"available": True, "active_context": context, "accounts": result["items"],
            "next_cursor": result["next_cursor"], "generation": generation}

    @router.post("", status_code=201)
    async def create(request: Request):
        configured = require()
        payload = await _body(request)
        # Resolve creation identity before requiring a still-active execution stream.
        try:
            return await _finish_store_work(configured.create_account, payload, None)
        except PaperConflict as error:
            if error.code != "context_unavailable":
                raise _error(error) from None
        except ERRORS as error:
            raise _error(error) from None
        mode = "replay" if payload.get("data_mode") == "replay" else "market"
        try:
            async with streams.capture(mode, owner_cookie(request.cookies), None) as snapshot:
                # Replay uses the active selection interval, independently of account scope.
                streams.check_attachment_capacity(snapshot)
                return await _commit_context(configured.create_account,
                    lambda account: streams.attach(account, snapshot), payload, snapshot)
        except ERRORS as error:
            raise _error(error) from None

    @router.get("/{account_id}")
    async def state(account_id: str, request: Request):
        configured = require()
        mode, interval, generation, _ = _query(request, view=True)
        account = await _call(configured.get_account, account_id)
        basis, context = None, None
        if account["state"] == "active":
            try:
                async with streams.capture(mode, owner_cookie(request.cookies), interval, account) as snapshot:
                    account = await _call(configured.get_account, account_id)
                    if account["state"] == "active":
                        value = await _call(configured.basis, account_id, snapshot)
                        basis = {**value, "context_id": account["context_id"], "symbol": account["symbol"],
                            "expected_position_version": account["position_version"]}
                        context = streams.public_context(snapshot)
            except PaperConflict:
                pass
        return {**account, "action_basis": basis, "active_context": context, "generation": generation}

    @router.post("/{account_id}/actions")
    async def action(account_id: str, request: Request):
        configured = require()
        payload = await _body(request)
        # Shared service validates request hash before stream, position or pending checks.
        try:
            return await _finish_store_work(configured.action, account_id, payload, None)
        except PaperConflict as error:
            if error.code != "context_unavailable":
                raise _error(error) from None
        except ERRORS as error:
            raise _error(error) from None
        account = await _call(configured.get_account, account_id)
        mode = "replay" if account["data_mode"] == "replay" else "market"
        interval = payload.get("basis_context", {}).get("interval", "1m")
        if not isinstance(interval, str) or interval not in INTERVAL_MINUTES:
            raise _error(PaperValidation("invalid_basis"))
        try:
            async with streams.capture(mode, owner_cookie(request.cookies), interval, account) as snapshot:
                return await _call(configured.action, account_id, payload, snapshot)
        except ERRORS as error:
            raise _error(error) from None

    @router.get("/{account_id}/orders/by-request/{request_id}")
    async def by_request(account_id: str, request_id: str, request: Request):
        _query(request)
        return await _call(require().by_request, account_id, request_id)

    @router.get("/{account_id}/orders")
    async def orders(account_id: str, request: Request):
        _, _, _, page = _query(request, page=True)
        return await _call(require().orders, account_id, **page)

    @router.get("/{account_id}/fills")
    async def fills(account_id: str, request: Request):
        _, _, _, page = _query(request, page=True)
        return await _call(require().fills, account_id, **page)

    @router.get("/{account_id}/pnl")
    async def pnl(account_id: str, request: Request):
        _, _, _, page = _query(request, page=True)
        return await _call(require().pnl, account_id, **page)

    @router.post("/{account_id}/reset")
    async def reset(account_id: str, request: Request):
        configured = require()
        payload = await _body(request)
        # A persisted reset receipt resolves before state or live-stream checks.
        try:
            return await _finish_store_work(configured.reset, account_id, payload, None)
        except PaperConflict as error:
            if error.code != "context_unavailable":
                raise _error(error) from None
        except ERRORS as error:
            raise _error(error) from None
        account = await _call(configured.get_account, account_id)
        mode = "replay" if account["data_mode"] == "replay" else "market"
        interval = None if mode == "replay" else await _call(configured.valuation_interval, account_id)
        try:
            # Explicit reset may replace a retired account on the same currently
            # owned replay selection; it never restores the old attachment.
            async with streams.capture(mode, owner_cookie(request.cookies), interval) as snapshot:
                streams.check_attachment_capacity(snapshot, replacing=account["context_id"])
                # A lost HTTP response must not leave a committed replay account
                # detached. Drain SQL and attachment reconciliation under the
                # same captured lock before propagating request cancellation.
                return await _commit_context(configured.reset,
                    lambda result: streams.replace_attachment(account, result["account"], snapshot),
                    account_id, payload, snapshot)
        except ERRORS as error:
            raise _error(error) from None

    return router
