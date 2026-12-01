"""
Unit tests for parse_trading212_csv.

Covers the action-name quirks unique to Trading 212:
  - "Market buy" / "Market sell" (not plain BUY/SELL)
  - "Stock distribution" → BUY
  - "Transfer out" → TRANSFER_OUT
  - Rows without a Ticker are skipped.
  - Deduplication is tested at the ETL level, not here.

All personal data has been replaced with generic values.
"""
import pytest
from src.data_pipeline.parsers.trading212 import parse_trading212_csv

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

HEADER = (
    "Action,Time,ISIN,Ticker,Name,Notes,ID,"
    "No. of shares,Price / share,Currency (Price / share),"
    "Exchange rate,Result,Currency (Result),"
    "Total,Currency (Total),"
    "Withholding tax,Currency (Withholding tax),"
    "Stamp duty reserve tax,Currency (Stamp duty reserve tax),"
    "Currency conversion from amount,Currency (Currency conversion from amount),"
    "Currency conversion to amount,Currency (Currency conversion to amount),"
    "Currency conversion fee,Currency (Currency conversion fee),"
    "Merchant name,Merchant category,"
    "French transaction tax,Currency (French transaction tax),"
    "Record Date,Total (CCY)"
)


def _row(
    action: str,
    time: str,
    isin: str,
    ticker: str,
    shares: str,
    total: str,
    currency: str = "GBP",
    result: str = "",
    id_: str = "ID001",
) -> str:
    return (
        f"{action},{time},{isin},{ticker},Name,Notes,{id_},"
        f"{shares},10.0,{currency},1.0,{result},{currency},"
        f"{total},{currency},,,,,,,,,,,,,,,"
    )


MARKET_BUY = f"{HEADER}\n" + _row(
    "Market buy", "2025-08-27 17:36:13", "US0000000001", "WDGT", "3.6463", "260.13", "USD"
)

MARKET_SELL_WITH_RESULT = f"{HEADER}\n" + _row(
    "Market sell", "2026-01-21 15:31:22", "IE00000000001", "LLEV", "9.2974", "770.03", "USD",
    result="12.51",
)

STOCK_DISTRIBUTION = f"{HEADER}\n" + _row(
    "Stock distribution", "2025-10-23 11:18:26", "DE0000000001", "TKMS", "1.4197", "0.0", "EUR"
)

TRANSFER_OUT = f"{HEADER}\n" + _row(
    "Transfer out", "2024-06-15 09:00:00", "GB0000000001", "STEL", "100.0", "1500.00"
)

CARD_DEBIT_SKIPPED = (
    f"{HEADER}\n"
    "Card debit,2026-01-10 17:51:51,,,,Notes,ID002,,,,,,,-10.81,GBP,,,,,,,,,,,TESCO,RETAIL,,,,"
)

MIXED = "\n".join([
    HEADER,
    _row("Market buy", "2025-08-27 17:36:13", "US0000000001", "WDGT", "3.6463", "260.13", "USD"),
    "Card debit,2026-01-10 17:51:51,,,,Notes,ID002,,,,,,,-10.81,GBP,,,,,,,,,,,TESCO,RETAIL,,,,",
    _row("Market sell", "2026-01-21 15:31:22", "IE00000000001", "LLEV", "9.2974", "770.03", "USD"),
])


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestTrading212MarketBuy:
    def test_single_transaction_returned(self, tmp_csv):
        txns = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")
        assert len(txns) == 1

    def test_action_normalised_to_buy(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")[0]
        assert txn.action == "BUY"

    def test_ticker_and_isin(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")[0]
        assert txn.ticker == "WDGT"
        assert txn.isin == "US0000000001"

    def test_quantity(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")[0]
        assert txn.quantity == pytest.approx(3.6463)

    def test_total_amount_is_positive(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")[0]
        assert txn.total_amount == pytest.approx(260.13)

    def test_currency_from_total_column(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")[0]
        assert txn.currency == "USD"


class TestTrading212MarketSell:
    def test_action_is_sell(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_SELL_WITH_RESULT), "trading212", "GIA")[0]
        assert txn.action == "SELL"

    def test_realized_pnl_parsed(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_SELL_WITH_RESULT), "trading212", "GIA")[0]
        assert txn.realized_pnl == pytest.approx(12.51)


class TestTrading212SpecialActions:
    def test_stock_distribution_mapped_to_buy(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(STOCK_DISTRIBUTION), "trading212", "GIA")[0]
        assert txn.action == "BUY"

    def test_transfer_out_action(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(TRANSFER_OUT), "trading212", "GIA")[0]
        assert txn.action == "TRANSFER_OUT"


class TestTrading212Filtering:
    def test_card_debit_skipped(self, tmp_csv):
        txns = parse_trading212_csv(tmp_csv(CARD_DEBIT_SKIPPED), "trading212", "GIA")
        assert txns == []

    def test_mixed_file_keeps_only_valid_rows(self, tmp_csv):
        txns = parse_trading212_csv(tmp_csv(MIXED), "trading212", "GIA")
        assert len(txns) == 2

    def test_empty_file_returns_empty_list(self, tmp_csv):
        txns = parse_trading212_csv(tmp_csv(HEADER + "\n"), "trading212", "GIA")
        assert txns == []

    def test_external_id_populated(self, tmp_csv):
        txn = parse_trading212_csv(tmp_csv(MARKET_BUY), "trading212", "GIA")[0]
        assert txn.external_id == "ID001"
