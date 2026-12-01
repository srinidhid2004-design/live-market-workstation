"""Expose explicitly configured, versioned chart-indicator storage over HTTP."""

import asyncio
import json
import re
from collections.abc import Mapping

from fastapi import APIRouter, HTTPException, Request

from .indicator_configurations import (
    ConfigurationConflict,
    ConfigurationNotFound,
    ConfigurationStore,
    ConfigurationUnavailable,
    ConfigurationValidationError,
)
from .indicator_registry import indicator_types
from .replay_routes import _worker


SCOPE_FIELDS = {"chart_key", "source", "data_mode", "symbol", "interval"}
CONFIGURATION_ERRORS = (
    ConfigurationValidationError, ConfigurationNotFound, ConfigurationConflict, ConfigurationUnavailable,
)
MAX_BODY_BYTES = 4096
MAX_QUERY_BYTES = 2048


def public_configuration(row: Mapping[str, object]) -> dict[str, object]:
    # is_current is a mutable projection, separate from an operation's immutable result.
    return {key: value for key, value in row.items() if key != "is_current"}


def configuration_http_error(error: Exception) -> HTTPException:
    if isinstance(error, ConfigurationNotFound):
        return HTTPException(404, {"code": "configuration_not_found", "message": "Indicator configuration was not found."})
    if isinstance(error, ConfigurationConflict):
        codes = {"request_conflict", "duplicate_name", "stale_version", "chart_context_conflict", "configuration_limit"}
        code = getattr(error, "code", "configuration_conflict")
        if code not in codes:
            code = "configuration_conflict"
        return HTTPException(409, {"code": code, "message": "Indicator configuration conflicts with saved state."})
    if isinstance(error, ConfigurationUnavailable):
        return HTTPException(503, {"code": "storage_unavailable", "message": "Indicator configuration storage is unavailable."})
    return HTTPException(422, {"code": "invalid_configuration", "message": "Choose valid indicator settings and chart context."})


def require_configuration_store(store: ConfigurationStore | None) -> ConfigurationStore:
    if store is None:
        raise configuration_http_error(ConfigurationUnavailable())
    return store


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


async def _body(request: Request) -> dict[str, object]:
    data = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > MAX_BODY_BYTES:
                    raise ValueError
        result = json.loads(data, object_pairs_hook=_unique_object)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (ValueError, UnicodeError, TimeoutError):
        raise configuration_http_error(ConfigurationValidationError()) from None


def configuration_router(store: ConfigurationStore | None) -> APIRouter:
    router = APIRouter(prefix="/api/indicators")

    @router.get("/types")
    async def types(request: Request) -> dict[str, object]:
        if request.query_params:
            raise configuration_http_error(ConfigurationValidationError())
        return {"types": indicator_types(), "configuration_storage_available": store is not None}

    @router.get("/configurations")
    async def configurations(request: Request) -> dict[str, object]:
        query = request.query_params
        keys = [key for key, _ in query.multi_items()]
        if (len(request.scope.get("query_string", b"")) > MAX_QUERY_BYTES
                or len(keys) != len(set(keys)) or not SCOPE_FIELDS <= query.keys()
                or not set(keys) <= SCOPE_FIELDS | {"generation"}):
            raise configuration_http_error(ConfigurationValidationError())
        generation = query.get("generation", "0")
        if not re.fullmatch(r"[0-9]{1,10}", generation) or int(generation) > 2_147_483_647:
            raise configuration_http_error(ConfigurationValidationError())
        scope = {key: query[key] for key in SCOPE_FIELDS}
        configured = require_configuration_store(store)
        try:
            rows = await _worker(configured.list, scope)
            return {**scope, "generation": int(generation), "configurations": [public_configuration(row) for row in rows]}
        except CONFIGURATION_ERRORS as error:
            raise configuration_http_error(error) from None
        except Exception:
            raise configuration_http_error(ConfigurationUnavailable()) from None

    @router.post("/configurations", status_code=201)
    async def create_configuration(request: Request) -> dict[str, object]:
        if request.query_params:
            raise configuration_http_error(ConfigurationValidationError())
        configured = require_configuration_store(store)
        payload = await _body(request)
        try:
            return public_configuration(await _worker(configured.create, payload))
        except CONFIGURATION_ERRORS as error:
            raise configuration_http_error(error) from None
        except Exception:
            raise configuration_http_error(ConfigurationUnavailable()) from None

    @router.put("/configurations/{configuration_id}")
    async def update_configuration(configuration_id: str, request: Request) -> dict[str, object]:
        if request.query_params:
            raise configuration_http_error(ConfigurationValidationError())
        configured = require_configuration_store(store)
        payload = await _body(request)
        try:
            return public_configuration(await _worker(configured.update, configuration_id, payload))
        except CONFIGURATION_ERRORS as error:
            raise configuration_http_error(error) from None
        except Exception:
            raise configuration_http_error(ConfigurationUnavailable()) from None

    return router
