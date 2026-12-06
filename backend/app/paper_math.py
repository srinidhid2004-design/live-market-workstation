"""Pure, exact accounting for long-only simulated accounts.

The service owns event eligibility and transactions.  This module only prepares a
fully validated transition; it performs no I/O and never rounds stored values.
"""

import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction


MAX_QUANTITY = 1_000_000
MAX_INITIAL_CASH = Fraction(1_000_000_000)
MAX_DECIMAL_CHARACTERS = 128
MAX_INTEGER_DIGITS = 1024
_INTEGER_LIMIT = 10 ** MAX_INTEGER_DIGITS
_INTEGER = re.compile(r"(?:0|-?[1-9][0-9]*)\Z")
_POSITIVE_INTEGER = re.compile(r"[1-9][0-9]*\Z")


class PaperMathError(ValueError):
    """A safe accounting rejection with a stable service-facing reason code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class AccountState:
    cash: Fraction
    quantity: int
    average_cost: Fraction | None
    realized_pnl: Fraction


@dataclass(frozen=True)
class Valuation:
    price: Fraction
    market_value: Fraction
    equity: Fraction
    unrealized_pnl: Fraction
    total_pnl: Fraction


@dataclass(frozen=True)
class FillTransition:
    state: AccountState
    cash_delta: Fraction
    price: Fraction
    quantity: int
    side: str
    valuation: Valuation


def _exact(value: Fraction | int) -> Fraction:
    if type(value) not in (Fraction, int):
        raise PaperMathError("invalid_numeric")
    result = Fraction(value)
    if abs(result.numerator) >= _INTEGER_LIMIT or result.denominator >= _INTEGER_LIMIT:
        raise PaperMathError("numeric_limit")
    return result


def decimal_text(value: Fraction | int) -> str:
    """Serialize a terminating rational without Decimal-context rounding."""
    value = _exact(value)
    if value == 0:
        return "0"
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise PaperMathError("non_terminating_decimal")
    scale = max(twos, fives)
    absolute = abs(value.numerator)
    whole = str(absolute // value.denominator)
    length = len(whole) + (1 if value < 0 else 0) + (scale + 1 if scale else 0)
    if length > MAX_DECIMAL_CHARACTERS:
        raise PaperMathError("numeric_limit")
    digits = str(absolute * (10 ** scale) // value.denominator).rjust(scale + 1, "0")
    text = digits if not scale else digits[:-scale] + "." + digits[-scale:]
    return ("-" if value < 0 else "") + text


def money_text(value: Fraction | int) -> str:
    """Format display-only cents with exact half-even rounding.

    This text is never used as an input to account arithmetic or persistence.
    Repeating cost/P&L fractions remain unchanged in their canonical fields.
    """
    value = _exact(value)
    cents, remainder = divmod(abs(value.numerator) * 100, value.denominator)
    comparison = remainder * 2 - value.denominator
    if comparison > 0 or (comparison == 0 and cents % 2):
        cents += 1
    whole, fraction = divmod(cents, 100)
    sign = "-" if value < 0 and cents else ""
    return f"{sign}{whole}.{fraction:02d}"


def parse_decimal(value: str | int | float | Decimal | Fraction) -> Fraction:
    """Normalize finite input into an exact, storage-bounded decimal value.

    Stored observation floats use their existing decimal spelling, never their
    binary expansion.  Canonical storage is produced by ``decimal_text``.
    """
    if type(value) is Fraction:
        result = value
    elif type(value) in (str, int, float, Decimal):
        if type(value) is str and (not value or value != value.strip() or len(value) > MAX_INTEGER_DIGITS):
            raise PaperMathError("invalid_numeric")
        if type(value) is int and abs(value) >= _INTEGER_LIMIT:
            raise PaperMathError("numeric_limit")
        if type(value) is float and not math.isfinite(value):
            raise PaperMathError("invalid_numeric")
        try:
            decimal = value if type(value) is Decimal else Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise PaperMathError("invalid_numeric") from None
        if not decimal.is_finite():
            raise PaperMathError("invalid_numeric")
        parts = decimal.as_tuple()
        if len(parts.digits) > MAX_INTEGER_DIGITS or abs(parts.exponent) > MAX_INTEGER_DIGITS:
            raise PaperMathError("numeric_limit")
        result = Fraction(decimal)
    else:
        raise PaperMathError("invalid_numeric")
    decimal_text(result)
    return result


def rational_fields(name: str, value: Fraction | int | None) -> dict[str, str | None]:
    """Return canonical, reduced integer text, including co-null optional pairs."""
    if value is None:
        return {name + "_num": None, name + "_den": None}
    value = _exact(value)
    return {name + "_num": str(value.numerator), name + "_den": str(value.denominator)}


def fraction_value(numerator: str | None, denominator: str | None) -> Fraction | None:
    """Decode canonical stored rational evidence; reject malformed pairs."""
    if numerator is None and denominator is None:
        return None
    if type(numerator) is not str or type(denominator) is not str:
        raise PaperMathError("invalid_numeric")
    if len(numerator.removeprefix("-")) > MAX_INTEGER_DIGITS or len(denominator) > MAX_INTEGER_DIGITS:
        raise PaperMathError("numeric_limit")
    if not _INTEGER.fullmatch(numerator) or not _POSITIVE_INTEGER.fullmatch(denominator):
        raise PaperMathError("invalid_numeric")
    result = Fraction(int(numerator), int(denominator))
    if str(result.numerator) != numerator or str(result.denominator) != denominator:
        raise PaperMathError("invalid_numeric")
    return _exact(result)


def validate_quantity(value: int, *, allow_zero: bool = False) -> int:
    if type(value) is not int or not (0 if allow_zero else 1) <= value <= MAX_QUANTITY:
        raise PaperMathError("invalid_quantity")
    return value


def _validate_state(state: AccountState) -> None:
    if not isinstance(state, AccountState):
        raise PaperMathError("invalid_state")
    validate_quantity(state.quantity, allow_zero=True)
    cash = _exact(state.cash)
    if cash < 0:
        raise PaperMathError("invalid_state")
    decimal_text(cash)
    _exact(state.realized_pnl)
    if state.quantity == 0:
        if state.average_cost is not None:
            raise PaperMathError("invalid_state")
    elif state.average_cost is None or _exact(state.average_cost) <= 0:
        raise PaperMathError("invalid_state")


def initial_state(initial_cash: str | int | float | Decimal | Fraction = "1000") -> AccountState:
    cash = parse_decimal(initial_cash)
    if not 0 < cash <= MAX_INITIAL_CASH:
        raise PaperMathError("invalid_initial_cash")
    return AccountState(cash, 0, None, Fraction(0))


def _price(value: str | int | float | Decimal | Fraction) -> Fraction:
    try:
        price = parse_decimal(value)
    except PaperMathError as error:
        if error.code == "invalid_numeric":
            raise PaperMathError("invalid_price") from None
        raise
    if price <= 0:
        raise PaperMathError("invalid_price")
    return price


def valuation(state: AccountState, price: str | int | float | Decimal | Fraction) -> Valuation:
    """Value an account at one usable positive mark, without mutating it."""
    _validate_state(state)
    price = _price(price)
    market_value = state.quantity * price
    equity = state.cash + market_value
    unrealized = Fraction(0) if not state.quantity else state.quantity * (price - state.average_cost)
    total = state.realized_pnl + unrealized
    for value in (market_value, equity):
        decimal_text(value)
    for value in (unrealized, total):
        _exact(value)
    return Valuation(price, market_value, equity, unrealized, total)


def fill(state: AccountState, side: str, quantity: int,
         price: str | int | float | Decimal | Fraction) -> FillTransition:
    """Prepare a zero-fee, all-or-nothing buy/sell and its exact fill snapshot.

    A close is a sell of the caller's already fixed acceptance-time quantity.
    Every numeric field is validated before a caller can persist this result.
    """
    _validate_state(state)
    if type(side) is not str or side not in ("buy", "sell"):
        raise PaperMathError("invalid_side")
    quantity = validate_quantity(quantity)
    price = _price(price)
    amount = quantity * price
    if side == "buy":
        after_quantity = state.quantity + quantity
        validate_quantity(after_quantity)
        if amount > state.cash:
            raise PaperMathError("insufficient_cash")
        previous_cost = Fraction(0) if state.average_cost is None else state.quantity * state.average_cost
        average = (previous_cost + amount) / after_quantity
        delta = -amount
        realized = state.realized_pnl
    else:
        if quantity > state.quantity:
            raise PaperMathError("position_quantity_unavailable")
        after_quantity = state.quantity - quantity
        average = state.average_cost if after_quantity else None
        delta = amount
        realized = state.realized_pnl + quantity * (price - state.average_cost)
    after = AccountState(state.cash + delta, after_quantity, average, realized)
    _validate_state(after)
    decimal_text(delta)
    snapshot = valuation(after, price)
    return FillTransition(after, delta, price, quantity, side, snapshot)
