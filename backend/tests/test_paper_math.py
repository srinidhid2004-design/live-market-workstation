"""Offline independent accounting and canonical-storage checks."""

import unittest
from dataclasses import FrozenInstanceError
from decimal import Decimal, localcontext
from fractions import Fraction

from app.paper_math import (
    AccountState, PaperMathError, decimal_text, fill, fraction_value, initial_state,
    rational_fields, parse_decimal, validate_quantity, valuation, money_text,
)


def independent_ledger(initial_cash, trades, mark):
    """Reconstruct a cost pool and cash-flow ledger, separate from production.

    Partial sales remove their proportional share of the cost pool.  This
    oracle never calls the production parser, state transition, or valuation.
    """
    quantity, pool, realized = 0, Fraction(0), Fraction(0)
    flows = []
    for side, shares, price_text in trades:
        price = Fraction(Decimal(price_text))
        proceeds = shares * price
        if side == "buy":
            pool += proceeds
            quantity += shares
            flows.append(-proceeds)
        else:
            assigned_cost = pool * Fraction(shares, quantity)
            pool -= assigned_cost
            quantity -= shares
            realized += proceeds - assigned_cost
            flows.append(proceeds)
    cash = Fraction(Decimal(initial_cash)) + sum(flows, Fraction(0))
    value = quantity * Fraction(Decimal(mark))
    return {
        "cash": cash, "quantity": quantity, "average_cost": pool / quantity if quantity else None,
        "realized_pnl": realized, "market_value": value, "equity": cash + value,
        "unrealized_pnl": value - pool, "total_pnl": realized + value - pool,
    }


class PaperMathTests(unittest.TestCase):
    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(PaperMathError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(str(caught.exception), code)

    def assert_oracle(self, state, trades, mark, initial="1000"):
        expected = independent_ledger(initial, trades, mark)
        snapshot = valuation(state, mark)
        for name in ("cash", "quantity", "average_cost", "realized_pnl"):
            self.assertEqual(getattr(state, name), expected[name], name)
        for name in ("market_value", "equity", "unrealized_pnl", "total_pnl"):
            self.assertEqual(getattr(snapshot, name), expected[name], name)
        self.assertEqual(snapshot.equity - Fraction(Decimal(initial)), snapshot.total_pnl)

    def test_default_account_and_exact_instructor_fill_sequence(self):
        state = initial_state()
        self.assertEqual(state, AccountState(Fraction(1000), 0, None, Fraction(0)))
        trades = []
        expected = [
            ("buy", 4, "100", 600, 4, Fraction(100), 0, 0, 1000),
            ("sell", 1, "110", 710, 3, Fraction(100), 10, 30, 1040),
            ("sell", 3, "105", 1025, 0, None, 25, 0, 1025),
        ]
        for side, quantity, price, cash, shares, average, realized, unrealized, equity in expected:
            before = state
            result = fill(state, side, quantity, price)
            state = result.state
            trades.append((side, quantity, price))
            self.assertEqual((state.cash, state.quantity, state.average_cost, state.realized_pnl),
                             (cash, shares, average, realized))
            self.assertEqual((result.valuation.unrealized_pnl, result.valuation.equity), (unrealized, equity))
            self.assertEqual(result.cash_delta, state.cash - before.cash)
            self.assertEqual((result.side, result.quantity, result.price), (side, quantity, Fraction(price)))
            self.assert_oracle(state, trades, price)
        self.assertEqual(state.realized_pnl, 25)
        self.assertEqual(rational_fields("average_cost", state.average_cost),
                         {"average_cost_num": None, "average_cost_den": None})

    def test_required_marks_are_values_without_fills(self):
        state = fill(initial_state(), "buy", 4, "100").state
        high = valuation(state, "110")
        self.assertEqual((high.market_value, high.unrealized_pnl, high.equity, high.total_pnl),
                         (440, 40, 1040, 40))
        state = fill(state, "sell", 1, "110").state
        low = valuation(state, "95")
        self.assertEqual((low.market_value, low.unrealized_pnl, low.equity, low.total_pnl),
                         (285, -15, 995, -5))
        self.assertEqual((state.cash, state.quantity, state.average_cost, state.realized_pnl),
                         (710, 3, 100, 10))

    def test_weighted_average_partial_sale_and_repeat_nonterminating_cost(self):
        trades = [
            ("buy", 1, "1"), ("buy", 2, "2"), ("sell", 1, "3"),
            ("buy", 5, "0.11"), ("sell", 3, "0.29"),
            ("buy", 3, "0.07"), ("sell", 2, "0.2"),
        ]
        state = initial_state()
        for index, trade in enumerate(trades):
            with self.subTest(index=index):
                previous_average = state.average_cost
                state = fill(state, *trade).state
                if trade[0] == "sell":
                    self.assertEqual(state.average_cost, previous_average)
                self.assert_oracle(state, trades[:index + 1], trade[2])
                if index == 1:
                    self.assertEqual(state.average_cost, Fraction(5, 3))
                if index == 2:
                    self.assertEqual(state.realized_pnl, Fraction(4, 3))
        self.assertGreater(state.average_cost.denominator, 1)
        final = fill(state, "sell", state.quantity, "0.31").state
        self.assert_oracle(final, [*trades, ("sell", state.quantity, "0.31")], "0.31")
        self.assertIsNone(final.average_cost)

    def test_exact_arithmetic_is_independent_of_decimal_context_precision(self):
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(parse_decimal(358.1301), Fraction(3581301, 10000))
            state = initial_state("1000.000000000000000000000001")
            state = fill(state, "buy", 3, "0.12345678901234567890123456789").state
            state = fill(state, "buy", 2, "0.98765432109876543210987654321").state
            state = fill(state, "sell", 1, "0.33333333333333333333333333333").state
            self.assert_oracle(state, [
                ("buy", 3, "0.12345678901234567890123456789"),
                ("buy", 2, "0.98765432109876543210987654321"),
                ("sell", 1, "0.33333333333333333333333333333"),
            ], "0.33333333333333333333333333333", "1000.000000000000000000000001")

    def test_canonical_terminating_decimal_serialization(self):
        for value, expected in (
            (Fraction(1, 8), "0.125"), (Fraction(1, 40), "0.025"),
            (Fraction(-7, 20), "-0.35"), (Fraction(0), "0"), (Fraction(100), "100"),
            (Fraction(123000, 1000), "123"),
        ):
            with self.subTest(value=value):
                self.assertEqual(decimal_text(value), expected)
        for value in ("1.2300", "1e2", Decimal("-0.000"), 1, 0.125):
            self.assertEqual(parse_decimal(value), Fraction(Decimal(str(value))))
        self.assert_code("non_terminating_decimal", decimal_text, Fraction(1, 3))
        self.assert_code("non_terminating_decimal", parse_decimal, Fraction(1, 3))

    def test_display_only_exact_half_even_cents(self):
        for value, expected in (
            ("2.345", "2.34"), ("2.355", "2.36"), ("-2.345", "-2.34"),
            ("-2.355", "-2.36"), ("0.005", "0.00"), ("-0.005", "0.00"),
            ("0.015", "0.02"), ("-0.015", "-0.02"), ("9.995", "10.00"),
            ("2.34499999999999999999", "2.34"), ("2.34500000000000000001", "2.35"),
        ):
            with self.subTest(value=value):
                fraction = Fraction(Decimal(value))
                with localcontext() as context:
                    context.prec = 2
                    self.assertEqual(money_text(fraction), expected)
                self.assertEqual(fraction, Fraction(Decimal(value)))
        self.assertEqual(money_text(Fraction(5, 3)), "1.67")
        self.assertEqual(money_text(Fraction(-4, 3)), "-1.33")
        self.assertEqual(money_text(1000), "1000.00")
        self.assertEqual(money_text(0), "0.00")

    def test_decimal_storage_limits_and_preflight_exponent_bound(self):
        self.assertEqual(len(decimal_text(Fraction(10 ** 128 - 1))), 128)
        self.assertEqual(len(decimal_text(Fraction(-(10 ** 127 - 1)))), 128)
        self.assertEqual(len(decimal_text(Fraction(1, 10 ** 126))), 128)
        for value in (Fraction(10 ** 128), Fraction(-(10 ** 128 - 1)), Fraction(1, 10 ** 127)):
            self.assert_code("numeric_limit", decimal_text, value)
        for value in ("1e999999999", "1e-999999999", Decimal("1e999999999"), 10 ** 1024):
            self.assert_code("numeric_limit", parse_decimal, value)

    def test_reduced_rational_storage_and_optional_pairs(self):
        self.assertEqual(rational_fields("pnl", Fraction(-14, 10)), {"pnl_num": "-7", "pnl_den": "5"})
        self.assertEqual(rational_fields("pnl", 0), {"pnl_num": "0", "pnl_den": "1"})
        self.assertIsNone(fraction_value(None, None))
        self.assertEqual(fraction_value("-7", "5"), Fraction(-7, 5))
        self.assertEqual(fraction_value("0", "1"), 0)
        for pair in ((None, "1"), ("1", None), (1, "1"), ("01", "1"), ("-0", "1"),
                     ("+1", "1"), ("1", "0"), ("1", "-1"), ("1", "01"), ("2", "4"), ("0", "2")):
            with self.subTest(pair=pair):
                self.assert_code("invalid_numeric", fraction_value, *pair)

    def test_rational_integer_digit_bounds(self):
        largest = 10 ** 1024 - 1
        encoded = rational_fields("exact", Fraction(largest))
        self.assertEqual(len(encoded["exact_num"]), 1024)
        self.assertEqual(fraction_value(encoded["exact_num"], "1"), largest)
        self.assertEqual(len(rational_fields("exact", Fraction(-largest))["exact_num"]), 1025)
        for value in (Fraction(10 ** 1024), Fraction(1, 10 ** 1024)):
            self.assert_code("numeric_limit", rational_fields, "exact", value)
        self.assert_code("numeric_limit", fraction_value, "1" * 1025, "1")
        self.assert_code("numeric_limit", fraction_value, "1", "1" * 1025)

    def test_invalid_numeric_and_price_inputs_are_rejected(self):
        for value in (True, False, None, object(), "", " 1", "1 ", "NaN", "Infinity", "-Infinity",
                      float("nan"), float("inf"), Decimal("NaN")):
            with self.subTest(type=type(value).__name__, value=repr(value)):
                self.assert_code("invalid_numeric", parse_decimal, value)
        for value in (0, "0", "-1", True, "NaN", None):
            with self.subTest(price=value):
                self.assert_code("invalid_price", fill, initial_state(), "buy", 1, value)
        for value in (0, -1, "1000000000.01"):
            self.assert_code("invalid_initial_cash", initial_state, value)
        self.assertEqual(initial_state("1000000000").cash, 1_000_000_000)

    def test_quantity_side_and_state_invariants(self):
        for value in (True, False, 0, -1, 1.0, "1", Fraction(1), 1_000_001, None):
            with self.subTest(quantity=value):
                self.assert_code("invalid_quantity", validate_quantity, value)
                self.assert_code("invalid_quantity", fill, initial_state(), "buy", value, "1")
        self.assertEqual(validate_quantity(0, allow_zero=True), 0)
        self.assertEqual(validate_quantity(1_000_000), 1_000_000)
        self.assert_code("invalid_side", fill, initial_state(), "close", 1, "1")
        for state in (AccountState(Fraction(-1), 0, None, Fraction(0)),
                      AccountState(Fraction(100), 0, Fraction(1), Fraction(0)),
                      AccountState(Fraction(100), 1, None, Fraction(0)),
                      AccountState(Fraction(100), 1, Fraction(0), Fraction(0))):
            self.assert_code("invalid_state", valuation, state, "1")
        maximum = AccountState(Fraction(100), 1_000_000, Fraction(1), Fraction(0))
        self.assert_code("invalid_quantity", fill, maximum, "buy", 1, "1")

    def test_insufficient_cash_oversell_and_numeric_overflow_leave_input_unchanged(self):
        state = initial_state()
        self.assert_code("insufficient_cash", fill, state, "buy", 11, "100")
        self.assert_code("position_quantity_unavailable", fill, state, "sell", 1, "100")
        self.assertEqual(state, initial_state())
        state = fill(state, "buy", 4, "100").state
        before = state
        self.assert_code("position_quantity_unavailable", fill, state, "sell", 5, "110")
        self.assertEqual(state, before)
        large = AccountState(Fraction(10 ** 128 - 1), 1, Fraction(1), Fraction(0))
        self.assert_code("numeric_limit", fill, large, "sell", 1, str(10 ** 128 - 1))
        self.assertEqual(large.cash, 10 ** 128 - 1)
        self.assertEqual(large.quantity, 1)
        almost_limit = AccountState(Fraction(1000), 1, Fraction(1), Fraction(10 ** 1024 - 1))
        self.assert_code("numeric_limit", fill, almost_limit, "sell", 1, "2")
        self.assertEqual(almost_limit.quantity, 1)

    def test_state_and_fill_results_are_immutable(self):
        state = initial_state()
        result = fill(state, "buy", 1, "10")
        with self.assertRaises(FrozenInstanceError):
            state.cash = Fraction(0)
        with self.assertRaises(FrozenInstanceError):
            result.cash_delta = Fraction(0)
        with self.assertRaises(FrozenInstanceError):
            result.valuation.equity = Fraction(0)
        self.assertEqual(state.cash, 1000)


if __name__ == "__main__":
    unittest.main()
