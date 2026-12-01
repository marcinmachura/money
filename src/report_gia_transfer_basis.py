#!/usr/bin/env python3
"""
Cost-basis report for positions transferred in-specie from Trading 212 GIA to II GIA.

Neither broker carries the cost basis across, so this script rebuilds it:
  (a) 212 GIA: Section 104 pool of each transferred position at the time of transfer-out
  (b) II GIA:  pool of what II already held in the same tickers *before* the transfer
  (c) II GIA:  combined pool = (b) + (a)

Usage: python src/report_gia_transfer_basis.py [--tickers EGAS GOOGL IPOL]
"""

import argparse
import glob
import sys
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR))

from src.list_freetrade_isa_transfers import get_historical_fx_rate  # noqa: E402

PORTFOLIO_DIR = BASE_DIR / "portfolio"
DEFAULT_TICKERS = ["EGAS", "GOOGL", "IPOL"]


class Trade(BaseModel):
    timestamp: pd.Timestamp
    ticker: str
    action: str  # BUY | SELL
    quantity: float
    cost_gbp: float  # GBP cost (BUY) or proceeds (SELL)
    estimated: bool = False  # True when GBP figure relies on an FX estimate

    model_config = {"arbitrary_types_allowed": True}


class Pool(BaseModel):
    quantity: float = 0.0
    cost_gbp: float = 0.0
    estimated: bool = False

    @property
    def avg_gbp(self) -> float:
        return self.cost_gbp / self.quantity if self.quantity else 0.0


def clean_header(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = pd.Index([str(c).replace("\ufeff", "").replace("\u200b", "").strip() for c in df.columns])
    return df


def money(value: object) -> float | None:
    """Parses II money cells such as '£1,319.38', '£-4.00', 'n/a'."""
    text = str(value).replace("\ufeff", "").replace("£", "").replace(",", "").strip()
    if text in {"", "n/a", "nan"}:
        return None
    return float(text)


def apply_trade(pool: Pool, trade: Trade) -> None:
    """Section 104 pooling: buys add cost, sells remove cost at the average."""
    if trade.action == "BUY":
        pool.quantity += trade.quantity
        pool.cost_gbp += trade.cost_gbp
    else:
        avg = pool.avg_gbp
        pool.quantity -= trade.quantity
        pool.cost_gbp -= avg * trade.quantity
    pool.estimated = pool.estimated or trade.estimated


def build_pool(trades: list[Trade]) -> Pool:
    pool = Pool()
    for trade in sorted(trades, key=lambda t: t.timestamp):
        apply_trade(pool, trade)
    return pool


# ---------------------------------------------------------------- II GIA

def load_ii_trades(tickers: list[str]) -> list[Trade]:
    """II transactions: Debit = BUY, Credit = SELL, both already in GBP (Price column is native ccy)."""
    trades: list[Trade] = []
    seen: set[str] = set()
    for path in sorted(glob.glob(str(PORTFOLIO_DIR / "ii_gia" / "ii-gia-transactions*.csv"))):
        df = clean_header(pd.read_csv(path, dtype=str, encoding="utf-8-sig"))
        for _, row in df.iterrows():
            ticker = str(row["Symbol"]).replace("\ufeff", "").strip()
            if ticker not in tickers:
                continue
            reference = str(row["Reference"]).strip()
            if reference in seen:
                continue
            seen.add(reference)

            debit, credit = money(row["Debit"]), money(row["Credit"])
            if (debit is None and credit is None) or str(row["Quantity"]).strip() in {"n/a", "nan", ""}:
                continue
            date = pd.to_datetime(str(row["Date"]).replace("\ufeff", ""), dayfirst=True)
            trades.append(Trade(
                timestamp=date,
                ticker=ticker,
                action="BUY" if debit is not None else "SELL",
                quantity=float(str(row["Quantity"]).replace(",", "")),
                cost_gbp=abs(debit if debit is not None else credit or 0.0),
            ))
    return trades


# ---------------------------------------------------------------- 212 GIA

class TransferOut(BaseModel):
    timestamp: pd.Timestamp
    ticker: str
    quantity: float
    price_currency: str
    cost_native: float  # in price_currency (GBX already converted to GBP)

    model_config = {"arbitrary_types_allowed": True}


def native_cost(quantity: float, price: float, currency: str) -> tuple[float, str]:
    if currency == "GBX":
        return quantity * price / 100.0, "GBP"
    return quantity * price, currency


def to_gbp(amount: float, currency: str, when: pd.Timestamp) -> tuple[float, float]:
    """Returns (gbp_amount, fx_rate)."""
    rate = get_historical_fx_rate(currency, when)
    return amount * rate, rate


def load_212_gia(tickers: list[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in sorted(glob.glob(str(PORTFOLIO_DIR / "212_gia" / "*.csv"))):
        df = clean_header(pd.read_csv(path))
        df = df.rename(columns={"Time (UTC)": "Time"})
        frames.append(df[df["Ticker"].isin(tickers)])
    df = pd.concat(frames, ignore_index=True)
    df["Time"] = pd.to_datetime(df["Time"], utc=True, format="mixed")
    # Export ranges overlap: de-duplicate by order ID, falling back to a content signature
    df = df.drop_duplicates(subset=["Action", "Time", "Ticker", "No. of shares", "Price / share"])
    return df.sort_values("Time")


def build_212_pool(df: pd.DataFrame, ticker: str) -> tuple[Pool, TransferOut | None, float, str]:
    """Replays 212 trades for a ticker up to its transfer-out.

    Returns (pool of known trades in GBP, the transfer-out, native cost of the known trades, native ccy).
    """
    rows = df[(df["Ticker"] == ticker) & df["Action"].isin(["Market buy", "Market sell", "Transfer out"])]
    pool = Pool()
    native_pool_qty = 0.0
    native_pool_cost = 0.0
    native_ccy = "GBP"
    transfer: TransferOut | None = None

    for r in rows.itertuples():
        qty = float(r[df.columns.get_loc("No. of shares") + 1])
        price = float(r[df.columns.get_loc("Price / share") + 1])
        ccy = str(r[df.columns.get_loc("Currency (Price / share)") + 1])
        ts: pd.Timestamp = r.Time  # type: ignore[assignment]
        cost_native, native_ccy = native_cost(qty, price, ccy)

        if r.Action == "Transfer out":
            transfer = TransferOut(timestamp=ts, ticker=ticker, quantity=qty,
                                   price_currency=native_ccy, cost_native=cost_native)
            continue

        cost_gbp, _ = to_gbp(cost_native, native_ccy, ts)
        trade = Trade(timestamp=ts, ticker=ticker, action="BUY" if r.Action == "Market buy" else "SELL",
                      quantity=qty, cost_gbp=cost_gbp, estimated=native_ccy != "GBP")
        if trade.action == "BUY":
            native_pool_qty += qty
            native_pool_cost += cost_native
        else:
            native_pool_cost -= native_pool_cost / native_pool_qty * qty if native_pool_qty else 0.0
            native_pool_qty -= qty
        apply_trade(pool, trade)

    return pool, transfer, native_pool_cost, native_ccy


def transferred_basis(df: pd.DataFrame, ticker: str) -> tuple[Pool, str]:
    """GBP cost basis of the transferred lot plus a human-readable note on how it was derived."""
    pool, transfer, known_native_cost, ccy = build_212_pool(df, ticker)
    if transfer is None:
        return Pool(), "no transfer-out found in 212 GIA"

    notes = [f"212 transfer-out {transfer.timestamp:%Y-%m-%d}: {transfer.quantity:g} sh, "
             f"cost {transfer.cost_native:,.2f} {transfer.price_currency}"]

    if transfer.price_currency == "GBP":
        return Pool(quantity=transfer.quantity, cost_gbp=transfer.cost_native), "; ".join(notes)

    # Foreign ccy: known lots converted at trade-date FX; any history missing from the exports
    # (transfer qty/cost not explained by the replayed trades) is converted at the transfer-date FX.
    missing_qty = transfer.quantity - pool.quantity
    missing_native = transfer.cost_native - known_native_cost
    missing_gbp, rate = to_gbp(missing_native, transfer.price_currency, transfer.timestamp)
    notes.append(f"{pool.quantity:g} sh explained by exported trades (trade-date FX), "
                 f"{missing_qty:g} sh from history not in exports (FX {rate:.4f} at transfer date)")
    return Pool(quantity=transfer.quantity, cost_gbp=pool.cost_gbp + missing_gbp, estimated=True), "; ".join(notes)


# ---------------------------------------------------------------- report

def fmt(pool: Pool) -> str:
    flag = " (~FX est.)" if pool.estimated else ""
    return f"qty {pool.quantity:>9.4f} | cost £{pool.cost_gbp:>10,.2f} | avg £{pool.avg_gbp:>9,.4f}{flag}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tickers", nargs="+", default=DEFAULT_TICKERS)
    tickers: list[str] = parser.parse_args().tickers

    df_212 = load_212_gia(tickers)
    ii_trades = load_ii_trades(tickers)

    summary: list[tuple[str, Pool, Pool, Pool]] = []
    for ticker in tickers:
        print(f"\n=== {ticker} ===")
        moved, note = transferred_basis(df_212, ticker)
        print(f"(a) 212 GIA, transferred lot : {fmt(moved)}")
        print(f"      {note}")

        ii_before = build_pool([t for t in ii_trades if t.ticker == ticker])
        if ii_before.quantity:
            print(f"(b) II GIA, held before      : {fmt(ii_before)}")
            for t in sorted((t for t in ii_trades if t.ticker == ticker), key=lambda t: t.timestamp):
                print(f"      {t.timestamp:%Y-%m-%d} {t.action:<4} {t.quantity:>8g} for £{t.cost_gbp:,.2f}")
        else:
            print("(b) II GIA, held before      : nothing")

        combined = Pool(
            quantity=moved.quantity + ii_before.quantity,
            cost_gbp=moved.cost_gbp + ii_before.cost_gbp,
            estimated=moved.estimated or ii_before.estimated,
        )
        print(f"(c) II GIA, updated basis    : {fmt(combined)}")
        summary.append((ticker, moved, ii_before, combined))

    print("\n=== Summary: book cost (total GBP) to set in II ===")
    print(f"{'Ticker':<7}| {'212 qty':>8} {'book cost £':>12} {'£/share':>10} "
          f"| {'II old qty':>10} {'book cost £':>12} {'£/share':>10} "
          f"| {'II new qty':>10} {'BOOK COST £':>12} {'£/share':>10}")
    for ticker, moved, ii_before, combined in summary:
        flag = " ~" if combined.estimated else ""
        print(f"{ticker:<7}| {moved.quantity:>8g} {moved.cost_gbp:>12,.2f} {moved.avg_gbp:>10,.4f} "
              f"| {ii_before.quantity:>10g} {ii_before.cost_gbp:>12,.2f} {ii_before.avg_gbp:>10,.4f} "
              f"| {combined.quantity:>10g} {combined.cost_gbp:>12,.2f} {combined.avg_gbp:>10,.4f}{flag}")
    print("~ = partly estimated using FX rates")


if __name__ == "__main__":
    main()
