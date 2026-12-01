"""
Unit tests for parse_manual_dat.

The .dat format is a hand-edited file used for XTB, Plus500, Fidelity, and
other brokers that don't export standard CSVs.

Format:
  #{date="YYYY-MM-DD"}          <- optional date header
  ticker,quantity,price[,currency_or_contract_val[,contract_val_gbp]]

Quirks tested:
  - Positive qty → BUY; negative qty → SELL.
  - Currency auto-detected from ticker suffix (.US → USD, .DE → EUR, etc.).
  - Explicit currency column overrides suffix heuristic.
  - 5-column format (with explicit GBP contract value) sets total_amount_gbp.
  - Empty lines and header lines are skipped.
  - Date header propagates to subsequent rows.

All personal data has been replaced with generic values.
"""
import pytest
from src.data_pipeline.parsers.manual_dat import parse_manual_dat

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

DAT_SIMPLE_BUY = """\
#{date="2025-01-15"}
ticker,qty,price
WDGT,5,20.00
"""

DAT_SIMPLE_SELL = """\
#{date="2025-01-15"}
WDGT,-3,22.00
"""

DAT_USD_FROM_SUFFIX = """\
#{date="2025-02-01"}
WDGT.US,10,150.00
"""

DAT_EUR_FROM_SUFFIX = """\
#{date="2025-02-01"}
WDGT.DE,4,80.00
"""

DAT_EXPLICIT_CURRENCY = """\
#{date="2025-03-01"}
GOLD,0.013,4690.00,USD
"""

DAT_FIVE_COLUMNS = """\
#{date="2025-04-01"}
GOLD,0.013,4690.41,USD,4577.77
"""

DAT_EMPTY_LINES = """\
#{date="2025-01-15"}

WDGT,5,20.00

STEL,10,30.00
"""

DAT_MULTIPLE_DATES = """\
#{date="2025-01-10"}
WDGT,5,20.00
#{date="2025-06-20"}
STEL,2,50.00
"""

DAT_BAD_PRICE = """\
#{date="2025-01-15"}
WDGT,5,bad_price
"""

DAT_NO_DATE_HEADER = """\
WDGT,5,20.00
"""


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestManualDatBuyAndSell:
    def test_positive_qty_is_buy(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_BUY), "xtb", "ISA")[0]
        assert txn.action == "BUY"

    def test_negative_qty_is_sell(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_SELL), "xtb", "ISA")[0]
        assert txn.action == "SELL"

    def test_quantity_is_absolute(self, tmp_dat):
        """Quantity stored as abs value regardless of sign in file."""
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_SELL), "xtb", "ISA")[0]
        assert txn.quantity == pytest.approx(3.0)

    def test_total_amount_is_qty_times_price(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_BUY), "xtb", "ISA")[0]
        assert txn.total_amount == pytest.approx(5 * 20.00)

    def test_ticker(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_BUY), "xtb", "ISA")[0]
        assert txn.ticker == "WDGT"


class TestManualDatCurrencyDetection:
    def test_us_suffix_sets_usd(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_USD_FROM_SUFFIX), "xtb", "ISA")[0]
        assert txn.currency == "USD"

    def test_de_suffix_sets_eur(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_EUR_FROM_SUFFIX), "xtb", "ISA")[0]
        assert txn.currency == "EUR"

    def test_explicit_currency_overrides_suffix(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_EXPLICIT_CURRENCY), "xtb", "CFD")[0]
        assert txn.currency == "USD"

    def test_no_suffix_defaults_to_gbp(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_BUY), "xtb", "ISA")[0]
        assert txn.currency == "GBP"


class TestManualDatFiveColumnFormat:
    def test_total_amount_gbp_set(self, tmp_dat):
        """5-column format stores the provided GBP contract value."""
        txn = parse_manual_dat(tmp_dat(DAT_FIVE_COLUMNS), "xtb", "CFD")[0]
        assert txn.total_amount_gbp == pytest.approx(4577.77)

    def test_contract_multiplier_not_one(self, tmp_dat):
        """When a GBP contract value is provided the multiplier differs from 1."""
        txn = parse_manual_dat(tmp_dat(DAT_FIVE_COLUMNS), "xtb", "CFD")[0]
        assert txn.contract_multiplier != pytest.approx(1.0)


class TestManualDatDatePropagation:
    def test_date_from_header(self, tmp_dat):
        txn = parse_manual_dat(tmp_dat(DAT_SIMPLE_BUY), "xtb", "ISA")[0]
        assert txn.timestamp.year == 2025
        assert txn.timestamp.month == 1
        assert txn.timestamp.day == 15

    def test_multiple_date_headers(self, tmp_dat):
        txns = parse_manual_dat(tmp_dat(DAT_MULTIPLE_DATES), "xtb", "ISA")
        assert len(txns) == 2
        assert txns[0].timestamp.month == 1
        assert txns[1].timestamp.month == 6

    def test_no_date_header_uses_today(self, tmp_dat):
        """Without a date header the parser falls back to today — just ensure no crash."""
        txns = parse_manual_dat(tmp_dat(DAT_NO_DATE_HEADER), "xtb", "ISA")
        assert len(txns) == 1


class TestManualDatSkipping:
    def test_empty_lines_skipped(self, tmp_dat):
        txns = parse_manual_dat(tmp_dat(DAT_EMPTY_LINES), "xtb", "ISA")
        assert len(txns) == 2

    def test_header_line_skipped(self, tmp_dat):
        """Lines starting with 'ticker,' are treated as column headers and skipped."""
        txns = parse_manual_dat(tmp_dat(DAT_SIMPLE_BUY), "xtb", "ISA")
        # DAT_SIMPLE_BUY has one header line and one data line
        assert len(txns) == 1

    def test_bad_price_skipped(self, tmp_dat):
        txns = parse_manual_dat(tmp_dat(DAT_BAD_PRICE), "xtb", "ISA")
        assert txns == []

    def test_empty_file_returns_empty_list(self, tmp_dat):
        txns = parse_manual_dat(tmp_dat(""), "xtb", "ISA")
        assert txns == []
