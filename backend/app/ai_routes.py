"""Sanitized HTTP routes for the Part 4.3 AI Trading Assistant."""

import asyncio
import json
import re

from fastapi import APIRouter, HTTPException, Request

from .ai_service import AIService, AIServiceError
from .paper_streams import owner_cookie


MAX_BODY = 3_200_000
LOCAL_ORIGINS = frozenset({
    "http://127.0.0.1:5173", "http://localhost:5173",
    "http://127.0.0.1:8000", "http://localhost:8000",
})


def _error(code: str) -> HTTPException:
    safe = code if re.fullmatch(r"[a-z_]{1,64}", code) else "assistant_unavailable"
    status = 422 if safe.startswith("invalid_") else 409 if safe == "stale_context" else 503
    return HTTPException(status, {"code": safe, "message": "The AI assistant could not use this sanitized workstation request."})


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


async def _body(request: Request) -> dict[str, object]:
    if request.query_params:
        raise _error("invalid_request")
    data = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > MAX_BODY:
                    raise ValueError
        value = json.loads(data, object_pairs_hook=_unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, UnicodeError, TimeoutError, RecursionError):
        raise _error("invalid_request") from None


def _selection(value: dict[str, object], *, required_account=True) -> dict[str, object]:
    required = {"account_id"} if required_account else set()
    allowed = {"account_id", "run_id", "candle_index"}
    if not required <= value.keys() or not set(value) <= allowed:
        raise _error("invalid_request")
    return {key: value[key] for key in allowed if key in value}


def ai_router(service: AIService) -> APIRouter:
    router = APIRouter(prefix="/api/ai")

    @router.get("/status")
    async def status(request: Request):
        if request.query_params:
            raise _error("invalid_request")
        return service.status()

    @router.get("/context")
    async def context(request: Request, account_id: str | None = None,
                      run_id: str | None = None, candle_index: int | None = None):
        keys = [key for key, _ in request.query_params.multi_items()]
        if len(keys) != len(set(keys)) or not set(keys) <= {"account_id", "run_id", "candle_index"}:
            raise _error("invalid_request")
        try:
            return await service.context(account_id=account_id, run_id=run_id, candle_index=candle_index)
        except AIServiceError as error:
            raise _error(error.code) from None

    @router.post("/decision")
    async def decision(request: Request):
        value = await _body(request)
        try:
            return await service.decide(**_selection(value))
        except AIServiceError as error:
            raise _error(error.code) from None

    @router.post("/bot-cycles")
    async def bot_cycle(request: Request):
        value = await _body(request)
        required = {"request_id", "context_version", "account_id"}
        allowed = required | {"run_id", "candle_index"}
        if set(value) != required and not (required <= value.keys() and set(value) <= allowed):
            raise _error("invalid_request")
        selection = {key: value[key] for key in ("account_id", "run_id", "candle_index") if key in value}
        try:
            return await service.run_cycle(request_id=value["request_id"],
                context_version=value["context_version"], owner=owner_cookie(request.cookies), **selection)
        except AIServiceError as error:
            raise _error(error.code) from None

    @router.post("/chat")
    async def chat(request: Request):
        value = await _body(request)
        if "question" not in value:
            raise _error("invalid_request")
        question = value.pop("question")
        try:
            return await service.chat(question, **_selection(value))
        except AIServiceError as error:
            raise _error(error.code) from None

    @router.post("/vision")
    async def vision(request: Request):
        value = await _body(request)
        if not {"image_data_url", "metadata"} <= value.keys():
            raise _error("invalid_request")
        image, metadata = value.pop("image_data_url"), value.pop("metadata")
        try:
            return await service.vision(image, metadata, **_selection(value))
        except AIServiceError as error:
            raise _error(error.code) from None

    @router.post("/audio/session")
    async def audio(request: Request):
        origin = request.headers.get("origin")
        if origin is not None and origin not in LOCAL_ORIGINS:
            raise _error("invalid_origin")
        value = await _body(request)
        if "sdp" not in value:
            raise _error("invalid_request")
        offer = value.pop("sdp")
        try:
            return await service.audio(offer, **_selection(value))
        except AIServiceError as error:
            raise _error(error.code) from None

    return router
