#!/usr/bin/env python3
"""
Cost-basis report for the PENDING transfer of positions from Freetrade GIA to II GIA.

Freetrade exports contain no transfer-out row yet, so the whole current Freetrade pool
(Section 104, GBP) of each position is assumed to be the transferred lot. For each position:
  (a) Freetrade GIA: pooled book cost + per-share cost
  (b) II GIA: what II already holds in the same ticker (II trades + earlier 212 transfers)
  (c) II GIA: combined book cost + per-share cost after the transfer lands

Usage: python src/report_freetrade_gia_to_ii.py [--ft-dir portfolio/freetrade_gia]
"""

import argparse
import glob
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR))

from src.data_pipeline.enrichment import SuppressOutput  # noqa: E402
from src.report_gia_transfer_basis import (  # noqa: E402
    PORTFOLIO_DIR,
    Pool,
    Trade,
    apply_trade,
    build_pool,
    clean_header,
    load_212_gia,
    load_ii_trades,
    transferred_basis,
)

# 212 -> II transfers already completed (their cost basis now lives in II)
EARLIER_212_TRANSFERS = ["EGAS", "GOOGL", "IPOL"]


class Target(BaseModel):
    name: str
    ii_ticker: str
    ft_tickers: list[str]  # Freetrade ticker aliases
    ft_isins: list[str] = []
    yf_symbol: str


TARGETS = [
    Target(name="Rolls-Royce", ii_ticker="RR.", ft_tickers=["RR."], ft_isins=["GB00B63H8491"], yf_symbol="RR.L"),
    Target(name="WisdomTree Physical Silver GBP", ii_ticker="PHSP", ft_tickers=["PHSP"],
           ft_isins=["JE00B1VS3333"], yf_symbol="PHSP.L"),
    Target(name="WisdomTree Physical Gold GBP", ii_ticker="PHGP", ft_tickers=["PHGP", "PHAU"],
           ft_isins=["JE00B1VS3770"], yf_symbol="PHGP.L"),
    Target(name="Amazon", ii_ticker="AMZN", ft_tickers=["AMZN"], ft_isins=["US0231351067"], yf_symbol="AMZN"),
    Target(name="ASML", ii_ticker="ASML", ft_tickers=["ASMLa"], ft_isins=["NL0010273215"], yf_symbol="ASML.AS"),
    # GBP-quoted line of the same ETF (IPOL.L is quoted in USD)
    Target(name="iShares MSCI Poland", ii_ticker="IPOL", ft_tickers=["IPOL", "SPOL"],
           ft_isins=["IE00B4M7GH52"], yf_symbol="SPOL.L"),
]


def fetch_price_gbp(symbol: str) -> float | None:
    """Latest Yahoo close converted to GBP, or None if unavailable."""
    try:
        with SuppressOutput():
            tk = yf.Ticker(symbol)
            closes = tk.history(period="5d")["Close"].dropna()
            currency = str(tk.fast_info.get("currency", ""))
            if closes.empty:
                return None
            price = float(closes.iloc[-1])
            if currency in {"GBp", "GBX"}:
                return price / 100.0
            if currency in {"USD", "EUR"}:
                fx = yf.Ticker(f"{currency}GBP=X").history(period="5d")["Close"].dropna()
                return price * float(fx.iloc[-1]) if not fx.empty else None
            return price
    except Exception:
        return None


def num(value: object) -> float | None:
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if pd.isna(result) else result


def order_cost_gbp(row: pd.Series) -> float:  # type: ignore[type-arg]
    """GBP cost of a Freetrade order; falls back to instrument-currency total / FX rate."""
    total = num(row.get("Total Amount in Account Currency"))
    if total:
        return abs(total)
    instrument_total = num(row.get("Total Amount in Instrument Currency")) or 0.0
    fx = num(row.get("FX Rate")) or 1.0
    return abs(instrument_total) / fx


def load_freetrade_orders(directory: Path) -> pd.DataFrame:
    frames = [clean_header(pd.read_csv(p)) for p in sorted(glob.glob(str(directory / "*.csv")))]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    df = df[(df["Type"] == "ORDER") & df["Buy / Sell"].isin(["BUY", "SELL"])].copy()
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], utc=True, format="mixed")
    # Export ranges overlap
    df = df.drop_duplicates(subset=["Timestamp", "Ticker", "Buy / Sell", "Quantity"])
    return df.sort_values("Timestamp")


def freetrade_pool(orders: pd.DataFrame, target: Target) -> tuple[Pool, int]:
    if orders.empty:
        return Pool(), 0
    mask = orders["Ticker"].isin(target.ft_tickers) | orders["ISIN"].isin(target.ft_isins)
    rows = orders[mask]
    pool = Pool()
    for _, row in rows.iterrows():
        apply_trade(pool, Trade(
            timestamp=row["Timestamp"],
            ticker=target.ii_ticker,
            action=str(row["Buy / Sell"]),
            quantity=float(row["Quantity"]),
            cost_gbp=order_cost_gbp(row),
        ))
    if abs(pool.quantity) < 1e-6:
        pool = Pool()
    return pool, len(rows)


def ii_existing_pool(ticker: str, ii_trades: list[Trade], df_212: pd.DataFrame) -> Pool:
    pool = build_pool([t for t in ii_trades if t.ticker == ticker])
    if abs(pool.quantity) < 1e-6:
        pool = Pool()
    if ticker in EARLIER_212_TRANSFERS:
        moved, _ = transferred_basis(df_212, ticker)
        pool = Pool(quantity=pool.quantity + moved.quantity,
                    cost_gbp=pool.cost_gbp + moved.cost_gbp,
                    estimated=pool.estimated or moved.estimated)
    return pool


def per_share(pool: Pool) -> str:
    return f"{pool.avg_gbp:,.4f}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ft-dir", type=Path, default=PORTFOLIO_DIR / "freetrade_gia")
    ft_dir: Path = parser.parse_args().ft_dir

    orders = load_freetrade_orders(ft_dir)
    ii_tickers = [t.ii_ticker for t in TARGETS]
    ii_trades = load_ii_trades(ii_tickers)
    df_212 = load_212_gia(EARLIER_212_TRANSFERS)
    print(f"Freetrade orders loaded from {ft_dir}: {len(orders)}")

    rows: list[tuple[Target, int, Pool, Pool, Pool, float | None]] = []
    for target in TARGETS:
        ft, n_orders = freetrade_pool(orders, target)
        ii = ii_existing_pool(target.ii_ticker, ii_trades, df_212)
        combined = Pool(quantity=ft.quantity + ii.quantity, cost_gbp=ft.cost_gbp + ii.cost_gbp,
                        estimated=ft.estimated or ii.estimated)
        rows.append((target, n_orders, ft, ii, combined, fetch_price_gbp(target.yf_symbol)))

    def gain(pool: Pool, price: float | None) -> str:
        return "n/a" if price is None else f"{pool.quantity * price - pool.cost_gbp:,.2f}"

    print("\n=== Summary: Freetrade GIA -> II GIA (pending transfer) ===")
    print(f"{'Ticker':<7}| {'Price £':>9} | {'FT qty':>10} {'book cost £':>12} {'£/share':>10} {'GAIN FT £':>11} "
          f"| {'II old qty':>10} {'book cost £':>12} {'£/share':>10} "
          f"| {'II new qty':>10} {'BOOK COST £':>12} {'£/share':>10} {'FINAL GAIN £':>13}")
    for target, n_orders, ft, ii, combined, price in rows:
        flag = " ~" if combined.estimated else ""
        note = "" if n_orders else "  <- no Freetrade orders found"
        price_txt = "n/a" if price is None else f"{price:,.4f}"
        print(f"{target.ii_ticker:<7}| {price_txt:>9} | {ft.quantity:>10.4f} {ft.cost_gbp:>12,.2f} "
              f"{per_share(ft):>10} {gain(ft, price):>11} "
              f"| {ii.quantity:>10.4f} {ii.cost_gbp:>12,.2f} {per_share(ii):>10} "
              f"| {combined.quantity:>10.4f} {combined.cost_gbp:>12,.2f} {per_share(combined):>10} "
              f"{gain(combined, price):>13}{flag}{note}")
    print("GAIN FT = unrealised gain on the Freetrade pool; FINAL GAIN = gain on the combined II position "
          "(Freetrade lot + shares already in II) at the new book cost.")
    print("Prices: latest Yahoo close converted to GBP.  ~ = II old basis partly estimated using FX rates")


if __name__ == "__main__":
    main()
