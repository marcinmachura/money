"""
Unit tests for parse_saxo_snapshot_csv.

Saxo exports a positions snapshot (not a transaction log).
The parser synthesises a single BUY transaction per open position.

Quirks tested:
  - Only rows with Status == "open" are kept.
  - Ticker extracted from "Symbol" column; colon-prefixed exchange codes stripped.
  - ISIN must be non-empty.
  - Quantity must be > 0.
  - Total amount = abs(quantity × open_price).
  - total_amount_gbp populated from "Original value (GBP)" when present.
  - Timestamp falls back through Open Time → Value date → Last update.

All personal data has been replaced with generic values.
"""
import pytest
from src.data_pipeline.parsers.saxo import parse_saxo_snapshot_csv

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

HEADER = (
    "Status,Quantity,ISIN,Symbol,Instrument,"
    "Open price,Open Time,Value date,Last update,"
    "Currency,Original value (GBP)"
)


def _row(
    status: str = "open",
    qty: str = "10.0",
    isin: str = "GB0000000001",
    symbol: str = "WDGT",
    instrument: str = "Widget Corp",
    open_price: str = "25.00",
    open_time: str = "2025-03-01 09:00:00",
    currency: str = "GBP",
    gbp_value: str = "250.00",
) -> str:
    return (
        f"{status},{qty},{isin},{symbol},{instrument},"
        f"{open_price},{open_time},,,{currency},{gbp_value}"
    )


SAXO_OPEN = f"{HEADER}\n{_row()}\n"

SAXO_CLOSED = f"{HEADER}\n{_row(status='closed')}\n"

SAXO_ZERO_QTY = f"{HEADER}\n{_row(qty='0')}\n"

SAXO_NO_ISIN = f"{HEADER}\n{_row(isin='')}\n"

SAXO_EXCHANGE_PREFIX = f"{HEADER}\n{_row(symbol='XLON:WDGT')}\n"

SAXO_FALLBACK_DATE = (
    f"{HEADER}\n"
    "open,10.0,GB0000000001,WDGT,Widget Corp,25.00,,,2025-05-01 00:00:00,GBP,250.00\n"
)

SAXO_MIXED = "\n".join([
    HEADER,
    _row(),
    _row(status="closed"),
    _row(symbol="STEL", isin="GB0000000002", open_price="30.00", gbp_value="300.00"),
])


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestSaxoOpenPosition:
    def test_single_transaction(self, tmp_csv):
        txns = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")
        assert len(txns) == 1

    def test_action_is_buy(self, tmp_csv):
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")[0]
        assert txn.action == "BUY"

    def test_ticker_and_isin(self, tmp_csv):
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")[0]
        assert txn.ticker == "WDGT"
        assert txn.isin == "GB0000000001"

    def test_quantity(self, tmp_csv):
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")[0]
        assert txn.quantity == pytest.approx(10.0)

    def test_total_amount_qty_times_price(self, tmp_csv):
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")[0]
        assert txn.total_amount == pytest.approx(250.0)

    def test_total_amount_gbp(self, tmp_csv):
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")[0]
        assert txn.total_amount_gbp == pytest.approx(250.0)

    def test_currency(self, tmp_csv):
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_OPEN), "saxo", "GIA")[0]
        assert txn.currency == "GBP"


class TestSaxoFiltering:
    def test_closed_position_skipped(self, tmp_csv):
        txns = parse_saxo_snapshot_csv(tmp_csv(SAXO_CLOSED), "saxo", "GIA")
        assert txns == []

    def test_zero_quantity_skipped(self, tmp_csv):
        txns = parse_saxo_snapshot_csv(tmp_csv(SAXO_ZERO_QTY), "saxo", "GIA")
        assert txns == []

    def test_missing_isin_skipped(self, tmp_csv):
        txns = parse_saxo_snapshot_csv(tmp_csv(SAXO_NO_ISIN), "saxo", "GIA")
        assert txns == []

    def test_mixed_file_keeps_only_open(self, tmp_csv):
        txns = parse_saxo_snapshot_csv(tmp_csv(SAXO_MIXED), "saxo", "GIA")
        assert len(txns) == 2

    def test_empty_file_returns_empty_list(self, tmp_csv):
        txns = parse_saxo_snapshot_csv(tmp_csv(HEADER + "\n"), "saxo", "GIA")
        assert txns == []


class TestSaxoTickerCleaning:
    def test_exchange_prefix_stripped(self, tmp_csv):
        """Symbol 'XLON:WDGT' should produce ticker 'WDGT'."""
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_EXCHANGE_PREFIX), "saxo", "GIA")[0]
        assert txn.ticker == "WDGT"


class TestSaxoDateFallback:
    def test_falls_back_to_last_update_column(self, tmp_csv):
        """When Open Time is empty, parser should use Last update."""
        txn = parse_saxo_snapshot_csv(tmp_csv(SAXO_FALLBACK_DATE), "saxo", "GIA")[0]
        assert txn.timestamp.year == 2025
        assert txn.timestamp.month == 5
