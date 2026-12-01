"""Serve confirmed SMA evidence from backend-owned market or replay history."""

import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import cast

from fastapi import APIRouter, HTTPException, Request
from starlette.datastructures import QueryParams

from .indicators import calculate_sma, validate_windows
from .replay import MAX_EVENTS, ReplayArchive, ReplayUnavailable
from .replay_routes import _worker
from .timeframes import INTERVAL_MINUTES, SYMBOL, HistoryResponse, Interval, utc_text


MAX_QUERY_BYTES = 2048
MAX_GENERATION = 2_147_483_647
MAX_OBSERVATION_ID = 9_223_372_036_854_775_807
MARKET_PARAMETERS = {
    "mode", "symbol", "interval", "short_window", "long_window", "as_of", "generation",
}
REPLAY_PARAMETERS = MARKET_PARAMETERS | {"source", "start", "end", "position", "observation_id"}
MarketHistory = Callable[[Request, Interval, datetime], Awaitable[HistoryResponse]]
EvaluationTime = Callable[[str | None, datetime], datetime]


def _integer(value: str, *, maximum: int, minimum: int = 0) -> int:
    if not re.fullmatch(r"[0-9]{1,19}", value):
        raise ValueError
    result = int(value)
    if not minimum <= result <= maximum:
        raise ValueError
    return result


def _replay_time(value: str, pattern: re.Pattern[str]) -> datetime:
    if not pattern.fullmatch(value):
        raise ValueError
    return datetime.fromisoformat(value)


def _replay_history(
    archive: ReplayArchive, query: QueryParams, interval: Interval,
    evaluated_at: datetime, utc_pattern: re.Pattern[str],
) -> tuple[HistoryResponse, dict[str, object]]:
    source, start_text, end_text = query["source"], query["start"], query["end"]
    start = _replay_time(start_text, utc_pattern)
    end = _replay_time(end_text, utc_pattern)
    cursor = archive.load(source, SYMBOL, start, end, interval)
    position = _integer(query["position"], maximum=MAX_EVENTS)
    if position > cursor.count:
        raise ValueError
    observation_id = None
    if position:
        observation_id = _integer(query["observation_id"], maximum=MAX_OBSERVATION_ID, minimum=1)
    elif "observation_id" in query:
        raise ValueError

    history = cursor.advance_to(position)
    actual_id = cursor.observation.observation_id if cursor.observation is not None else None
    if observation_id != actual_id:
        raise ValueError
    if evaluated_at != cursor.evaluated_at:
        if position and position == cursor.count and evaluated_at == end:
            history = cursor.complete()
        else:
            raise ValueError
    return history, {
        "start": start_text, "end": end_text, "position": position, "observation_id": actual_id,
    }


def indicator_router(
    *, archive: ReplayArchive, market_history: MarketHistory,
    evaluation_time: EvaluationTime, clock: Callable[[], datetime], replay_enabled: bool,
    utc_pattern: re.Pattern[str],
) -> APIRouter:
    router = APIRouter(prefix="/api/indicators")

    @router.get("/values")
    async def values(request: Request) -> dict[str, object]:
        query = request.query_params
        mode = query.get("mode", "market")
        allowed = REPLAY_PARAMETERS if mode == "replay" else MARKET_PARAMETERS
        keys = [key for key, _ in query.multi_items()]
        if (len(request.scope.get("query_string", b"")) > MAX_QUERY_BYTES
                or mode not in {"market", "replay"} or len(keys) != len(set(keys))
                or any(key not in allowed for key in keys)
                or query.get("symbol", SYMBOL) != SYMBOL
                or query.get("interval", "1m") not in INTERVAL_MINUTES):
            raise HTTPException(422, "Invalid indicator selection.")
        try:
            short_window = _integer(query.get("short_window", "5"), maximum=500, minimum=1)
            long_window = _integer(query.get("long_window", "20"), maximum=500, minimum=1)
            validate_windows(short_window, long_window)
        except ValueError:
            raise HTTPException(422, "Invalid SMA windows.") from None
        try:
            generation = _integer(query.get("generation", "0"), maximum=MAX_GENERATION)
            interval = cast(Interval, query.get("interval", "1m"))
            replay = None
            if mode == "replay":
                if not replay_enabled or not {"source", "start", "end", "position", "as_of"} <= query.keys():
                    raise ValueError
                evaluated_at = _replay_time(query["as_of"], utc_pattern)
                history, replay = await _worker(
                    _replay_history, archive, query, interval, evaluated_at, utc_pattern,
                )
                source, data_mode = query["source"], "replay"
            else:
                evaluated_at = evaluation_time(query.get("as_of"), clock())
                history = await market_history(request, interval, evaluated_at)
                source = history.get("source", "synthetic_csv")
                data_mode = history.get("data_mode", "synthetic")
            context = {
                "symbol": SYMBOL, "interval": interval, "source": source, "data_mode": data_mode,
                "as_of": utc_text(evaluated_at), "generation": generation, "replay": replay,
            }
            result = await _worker(
                lambda: calculate_sma(
                    history["candles"], history["metadata"], short_window=short_window,
                    long_window=long_window, context=context,
                ),
            )
            return {**context, **result}
        except HTTPException:
            raise
        except (KeyError, ValueError):
            raise HTTPException(422, "Invalid indicator selection.") from None
        except (ReplayUnavailable, TimeoutError):
            raise HTTPException(503, "Indicator input is unavailable.") from None
        except Exception:
            raise HTTPException(500, "Indicator values are unavailable.") from None

    return router
