"""
Unit tests for parse_freetrade_csv.

Fixture format mirrors the real Freetrade activity-feed CSV export.
All personal data has been replaced with generic values.
"""
import pytest
from src.data_pipeline.parsers.freetrade import parse_freetrade_csv

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

FREETRADE_HEADER = (
    "Title,Type,Timestamp,Account Currency,"
    "Total Amount in Account Currency,Buy / Sell,"
    "Ticker,ISIN,Price per Share in Account Currency,"
    "Stamp Duty,Quantity,Venue,Order ID,Order Type,"
    "Instrument Currency,Total Amount in Instrument Currency,"
    "Price per Share,FX Rate,Base FX Rate,FX Fee (BPS),FX Fee Amount,"
    "Dividend Ex Date,Dividend Pay Date,Dividend Eligible Quantity,"
    "Dividend Amount Per Share,Dividend Gross Distribution Amount,"
    "Dividend Net Distribution Amount,Dividend Withheld Tax Percentage,"
    "Dividend Withheld Tax Amount,Stock Split Ex Date,Stock Split Pay Date,"
    "Stock Split New ISIN,Stock Split Rate of Share Outturn From,"
    "Stock Split Rate of Share Outturn To,Stock Split Maintain Holding of Initial ISIN,"
    "Stock Split New Share Quantity,Stock Split Rate of Cash Outturn Amount,"
    "Stock Split Rate of Cash Outturn Currency,Stock Split Cash Outturn Received Amount,"
    "Stock Split Has Fractional Payout,Stock Split Rate of Fractional Payout Amount,"
    "Stock Split Rate of Fractional Payout Currency,"
    "Stock Split Fractional Payout Cash Received Amount,"
    "Stock Split Fractional Payout Cash Received Currency"
)

_EMPTY_TAIL = "," * 14  # trailing empty columns for stock-split fields


def _row(
    title: str,
    type_: str,
    timestamp: str,
    currency: str,
    total: str,
    side: str,
    ticker: str,
    isin: str,
    quantity: str,
) -> str:
    return (
        f"{title},{type_},{timestamp},{currency},"
        f"{total},{side},{ticker},{isin},"
        f"0,0,{quantity},Venue,ORDER_ID,MARKET,"
        f"USD,0,0,1.0,1.0,0,0,,,0,0,0,0,0,0"
        + _EMPTY_TAIL
    )


FREETRADE_BUY = f"""\
{FREETRADE_HEADER}
{_row('Widget Corp','ORDER','2025-03-24T16:11:00.000Z','GBP','103.50','BUY','WDGT','GB0000000001','5.7457')}
"""

FREETRADE_SELL = f"""\
{FREETRADE_HEADER}
{_row('Widget Corp','ORDER','2025-06-01T10:00:00.000Z','GBP','55.20','SELL','WDGT','GB0000000001','2.0')}
"""

FREETRADE_DIVIDEND_SKIPPED = f"""\
{FREETRADE_HEADER}
Apple,DIVIDEND,2023-11-16T19:20:00.000Z,GBP,0,,AAPL,US0000000001,0,,8.4871,,,,USD,,,,0.80,,,,0,0,0,0,0,0{_EMPTY_TAIL}
"""

FREETRADE_MIXED = f"""\
{FREETRADE_HEADER}
{_row('Widget Corp','ORDER','2025-03-24T16:11:00.000Z','GBP','103.50','BUY','WDGT','GB0000000001','5.7457')}
Apple,DIVIDEND,2023-11-16T19:20:00.000Z,GBP,0,,AAPL,US0000000001,0,,8.4871,,,,USD,,,,0.80,,,,0,0,0,0,0,0{_EMPTY_TAIL}
{_row('Steel Inc','ORDER','2025-10-17T15:10:00.000Z','GBP','285.60','BUY','STEL','GB0000000002','9.2078')}
"""


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestFreetradeBuy:
    def test_returns_one_transaction(self, tmp_csv):
        txns = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")
        assert len(txns) == 1

    def test_action_is_buy(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")[0]
        assert txn.action == "BUY"

    def test_ticker_and_isin(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")[0]
        assert txn.ticker == "WDGT"
        assert txn.isin == "GB0000000001"

    def test_quantity(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")[0]
        assert txn.quantity == pytest.approx(5.7457)

    def test_total_amount_is_positive(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")[0]
        assert txn.total_amount == pytest.approx(103.50)

    def test_broker_and_account_type(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")[0]
        assert txn.broker == "freetrade"
        assert txn.account_type == "GIA"

    def test_currency(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_BUY), "freetrade", "GIA")[0]
        assert txn.currency == "GBP"


class TestFreetradeFilteredRows:
    def test_dividend_row_is_skipped(self, tmp_csv):
        txns = parse_freetrade_csv(tmp_csv(FREETRADE_DIVIDEND_SKIPPED), "freetrade", "GIA")
        assert txns == []

    def test_mixed_file_returns_only_orders(self, tmp_csv):
        txns = parse_freetrade_csv(tmp_csv(FREETRADE_MIXED), "freetrade", "GIA")
        assert len(txns) == 2
        assert all(t.action in ("BUY", "SELL") for t in txns)

    def test_sell_action(self, tmp_csv):
        txn = parse_freetrade_csv(tmp_csv(FREETRADE_SELL), "freetrade", "GIA")[0]
        assert txn.action == "SELL"

    def test_empty_file_returns_empty_list(self, tmp_csv):
        txns = parse_freetrade_csv(tmp_csv(FREETRADE_HEADER + "\n"), "freetrade", "GIA")
        assert txns == []
