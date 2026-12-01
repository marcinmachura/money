"""
Unit tests for parse_ii_csv.

II-specific quirks tested here:
  - BOM / zero-width-space in column headers (stripped by the parser).
  - Debit column → BUY, Credit column → SELL.
  - Comma-formatted amounts (e.g. "£1,552.45").
  - Rows with Symbol == 'n/a' or Quantity == 'n/a' are skipped.
  - Dates parsed with dayfirst=True (UK format).
  - Currency is always GBP (II provides GBP debit/credit values).

All personal data has been replaced with generic values.
"""
import pytest
from src.data_pipeline.parsers.ii import parse_ii_csv

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Note the BOM prefix on the first column to mirror real II exports.
HEADER = "\ufeff\ufeffDate,Settlement Date,Symbol,Sedol,Quantity,Price,Description,Reference,Debit,Credit,Running Balance"


def _buy_row(
    date: str = "23/03/2026",
    settle: str = "25/03/2026",
    symbol: str = "BRNT",
    qty: str = "9.9203",
    debit: str = "£963.77",
) -> str:
    return f"{date},{settle},{symbol},B78CGV9,{qty},£79.67,Description,REF,{debit},,£6159.27"


def _sell_row(
    date: str = "01/04/2026",
    settle: str = "07/04/2026",
    symbol: str = "3SLV",
    qty: str = "6.4504",
    credit: str = "\"£2,433.04\"",
) -> str:
    return f"{date},{settle},{symbol},BP2NBY2,{qty},£24.37,Description,REF,,{credit},£5201.88"


II_BUY = f"{HEADER}\n{_buy_row()}\n"
II_SELL = f"{HEADER}\n{_sell_row()}\n"
II_COMMA_AMOUNT = f"{HEADER}\n{_sell_row(credit='\"£2,433.04\"')}\n"

II_SKIPPED_NA_SYMBOL = f"{HEADER}\n30/03/2026,01/04/2026,n/a,,0,0,Cash,,,,£100\n"
II_SKIPPED_NA_QTY = f"{HEADER}\n30/03/2026,01/04/2026,BRNT,B78CGV9,n/a,£79.67,Desc,REF,£963.77,,£6159.27\n"

II_MIXED = "\n".join([
    HEADER,
    _buy_row(),
    "30/03/2026,01/04/2026,n/a,,0,0,Cash,,,,£100",
    _sell_row(),
])


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestIIBuy:
    def test_single_transaction(self, tmp_csv):
        txns = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")
        assert len(txns) == 1

    def test_action_is_buy(self, tmp_csv):
        txn = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")[0]
        assert txn.action == "BUY"

    def test_ticker(self, tmp_csv):
        txn = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")[0]
        assert txn.ticker == "BRNT"

    def test_quantity(self, tmp_csv):
        txn = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")[0]
        assert txn.quantity == pytest.approx(9.9203)

    def test_total_amount_positive(self, tmp_csv):
        txn = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")[0]
        assert txn.total_amount == pytest.approx(963.77)

    def test_currency_always_gbp(self, tmp_csv):
        txn = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")[0]
        assert txn.currency == "GBP"

    def test_timestamp_dayfirst(self, tmp_csv):
        """23/03/2026 must parse as day=23, month=3 (not month=23 which would fail)."""
        txn = parse_ii_csv(tmp_csv(II_BUY), "ii", "GIA")[0]
        assert txn.timestamp.day == 23
        assert txn.timestamp.month == 3


class TestIISell:
    def test_action_is_sell(self, tmp_csv):
        txn = parse_ii_csv(tmp_csv(II_SELL), "ii", "GIA")[0]
        assert txn.action == "SELL"

    def test_comma_formatted_amount_parsed(self, tmp_csv):
        """£2,433.04 with comma thousands separator must parse correctly."""
        txn = parse_ii_csv(tmp_csv(II_COMMA_AMOUNT), "ii", "GIA")[0]
        assert txn.total_amount == pytest.approx(2433.04)


class TestIIFiltering:
    def test_na_symbol_row_skipped(self, tmp_csv):
        txns = parse_ii_csv(tmp_csv(II_SKIPPED_NA_SYMBOL), "ii", "GIA")
        assert txns == []

    def test_na_quantity_row_skipped(self, tmp_csv):
        txns = parse_ii_csv(tmp_csv(II_SKIPPED_NA_QTY), "ii", "GIA")
        assert txns == []

    def test_mixed_file_skips_cash_rows(self, tmp_csv):
        txns = parse_ii_csv(tmp_csv(II_MIXED), "ii", "GIA")
        assert len(txns) == 2

    def test_empty_file_returns_empty_list(self, tmp_csv):
        txns = parse_ii_csv(tmp_csv(HEADER + "\n"), "ii", "GIA")
        assert txns == []
