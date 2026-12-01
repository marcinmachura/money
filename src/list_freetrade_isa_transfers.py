#!/usr/bin/env python3
"""
Freetrade ISA Transferred-Out Positions & Cost Basis Reporter.

This script parses all Freetrade ISA activity CSV exports, deduplicates the transactions,
sorts them chronologically, and applies the official UK Section 104 Share Pooling (average cost basis)
rules to compute the exact cost basis for all positions that were transferred out
(i.e., positions with positive accumulated balances that are no longer in Freetrade).

It also fetches current market prices (via cache.json and Yahoo Finance) to show the current market
value and unrealized P/L of the transferred positions.
"""

import os
import re
import sys
import glob
import json
import pandas as pd
import yfinance as yf
from pathlib import Path
from datetime import datetime

# Adjust path to import from the project root
base_dir = Path(__file__).resolve().parent.parent
sys.path.append(str(base_dir))

from src.data_pipeline.parsers.freetrade import parse_freetrade_csv
from src.data_pipeline.models import BrokerTransaction
from src.data_pipeline.enrichment import SuppressOutput
from src.data_pipeline.ticker_mapping import resolve_configured_yf_candidates, resolve_manual_price_override

UK_TBILL_ISIN_RE = re.compile(r"^GB00[A-Z0-9]{8}$")

def is_tbill(ticker: str, isin: str) -> bool:
    """Checks if a given security is a UK Treasury Bill."""
    return ticker == isin and bool(UK_TBILL_ISIN_RE.fullmatch(ticker))

def get_historical_fx_rate(currency: str, date_val) -> float:
    """Gets historical exchange rate to GBP on a given date with caching and fallbacks."""
    currency = currency.upper()
    if currency == 'GBP':
        return 1.0
    if currency == 'GBX':
        return 0.01

    # Simple cache to avoid redundant network hits during execution
    if not hasattr(get_historical_fx_rate, "_fx_cache"):
        get_historical_fx_rate._fx_cache = {}

    cache = get_historical_fx_rate._fx_cache
    if currency not in cache:
        try:
            with SuppressOutput():
                ticker_name = f"{currency}GBP=X"
                history = yf.Ticker(ticker_name).history(period="5y")
                if not history.empty:
                    history.index = pd.to_datetime(history.index, utc=True)
                    cache[currency] = history['Close']
                else:
                    cache[currency] = None
        except Exception:
            cache[currency] = None

    series = cache[currency]
    if series is not None and not series.empty:
        dt_tz = pd.to_datetime(date_val, utc=True)
        rate = series.asof(dt_tz)
        if pd.notna(rate):
            return float(rate)

    # Hardcoded fallbacks if offline/fetch fails
    if currency == 'USD':
        return 0.75
    if currency == 'EUR':
        return 0.85
    return 1.0

def load_freetrade_isa_transactions(data_dir: str) -> list[BrokerTransaction]:
    """Loads and deduplicates all Freetrade ISA transactions from the data directory."""
    transactions = []
    folder_path = os.path.join(data_dir, "freetrade_isa")
    
    if not os.path.exists(folder_path):
        print(f"Error: Directory '{folder_path}' does not exist.")
        return []

    # Find and parse all CSV files in the freetrade_isa folder
    csv_files = glob.glob(os.path.join(folder_path, "*.csv"))
    print(f"Found {len(csv_files)} Freetrade ISA CSV file(s) to process.")
    
    for file_path in csv_files:
        print(f"  Parsing: {os.path.basename(file_path)}")
        try:
            parsed = parse_freetrade_csv(file_path, "freetrade", "ISA")
            transactions.extend(parsed)
        except Exception as e:
            print(f"  Error parsing {file_path}: {e}")

    # Deduplicate transactions based on signature to avoid double-counting across overlapping files
    unique_txs = []
    seen_sigs = set()
    for tx in transactions:
        # Signature: timestamp, ticker, action, quantity, total_amount, currency
        sig = (
            tx.timestamp.isoformat(),
            tx.ticker,
            tx.action,
            round(tx.quantity, 6),
            round(tx.total_amount, 2),
            tx.currency
        )
        if sig not in seen_sigs:
            seen_sigs.add(sig)
            unique_txs.append(tx)
            
    print(f"Loaded {len(transactions)} raw transactions. Deduplicated to {len(unique_txs)} unique orders.")
    return unique_txs

def calculate_share_pools(transactions: list[BrokerTransaction]) -> dict:
    """
    Applies Section 104 Share Pooling (average cost basis) to compute cost basis.
    Returns a dictionary of holdings with their calculated average costs and total book costs.
    """
    # Sort chronologically to simulate pool accumulation correctly
    sorted_txs = sorted(transactions, key=lambda t: t.timestamp)
    pools = {}

    for tx in sorted_txs:
        ticker = tx.ticker
        if ticker not in pools:
            pools[ticker] = {
                'ticker': ticker,
                'isin': tx.isin,
                'qty': 0.0,
                'pool_cost_local': 0.0,
                'pool_cost_gbp': 0.0,
                'currency': tx.currency,
                'is_tbill': is_tbill(ticker, tx.isin)
            }

        pool = pools[ticker]
        fx_rate = get_historical_fx_rate(tx.currency, tx.timestamp)
        tx_amount_gbp = tx.total_amount * fx_rate

        if tx.action == 'BUY':
            pool['qty'] += tx.quantity
            pool['pool_cost_local'] += tx.total_amount
            pool['pool_cost_gbp'] += tx_amount_gbp
        elif tx.action == 'SELL':
            if pool['qty'] > 0.0001:
                # Section 104 Share Pool Rule: selling reduces cost basis proportionally to quantity
                sell_ratio = tx.quantity / pool['qty']
                if sell_ratio >= 1.0:
                    pool['qty'] = 0.0
                    pool['pool_cost_local'] = 0.0
                    pool['pool_cost_gbp'] = 0.0
                else:
                    pool['qty'] -= tx.quantity
                    pool['pool_cost_local'] -= pool['pool_cost_local'] * sell_ratio
                    pool['pool_cost_gbp'] -= pool['pool_cost_gbp'] * sell_ratio
            else:
                # Handle short or data mismatch gracefully
                pool['qty'] -= tx.quantity

    # Filter out closed positions (qty <= 0.0001)
    active_transfers = {}
    for ticker, pool in pools.items():
        if pool['qty'] > 0.0001:
            # Calculate final average cost per share
            pool['avg_cost_local'] = pool['pool_cost_local'] / pool['qty']
            pool['avg_cost_gbp'] = pool['pool_cost_gbp'] / pool['qty']
            active_transfers[ticker] = pool

    return active_transfers

def fetch_current_prices_for_transfers(pools: dict, cache_file_path: str) -> dict:
    """Fetches current market prices for the transferred positions using cache and Yahoo Finance."""
    print("\nFetching current market prices and FX rates...")
    price_cache = {}
    
    if os.path.exists(cache_file_path):
        try:
            with open(cache_file_path, 'r', encoding='utf-8') as f:
                price_cache = json.load(f)
        except Exception as e:
            print(f"  Warning: Could not read price cache: {e}")

    try:
        with SuppressOutput():
            usd_to_gbp = yf.Ticker('USDGBP=X').fast_info.get('lastPrice', 0.75)
            eur_to_gbp = yf.Ticker('EURGBP=X').fast_info.get('lastPrice', 0.85)
    except Exception:
        usd_to_gbp = 0.75
        eur_to_gbp = 0.85

    for ticker, pool in pools.items():
        # Defaults
        pool['current_price_gbp'] = None
        pool['current_value_gbp'] = None
        pool['pn_l_gbp'] = None

        if pool['is_tbill']:
            # UK T-bills have a face value of 1.0 at maturity (usually sold at discount)
            pool['current_price_gbp'] = 1.0
            pool['current_value_gbp'] = pool['qty']
            pool['pn_l_gbp'] = pool['current_value_gbp'] - pool['pool_cost_gbp']
            continue

        # Check manual overrides first
        override = resolve_manual_price_override(ticker, "freetrade")
        if override and override.get('price_gbp') is not None:
            pool['current_price_gbp'] = float(override.get('price_gbp'))
            pool['current_value_gbp'] = pool['current_price_gbp'] * pool['qty']
            pool['pn_l_gbp'] = pool['current_value_gbp'] - pool['pool_cost_gbp']
            continue

        # Check local cache next
        if ticker in price_cache:
            try:
                pool['current_price_gbp'] = float(price_cache[ticker])
                pool['current_value_gbp'] = pool['current_price_gbp'] * pool['qty']
                pool['pn_l_gbp'] = pool['current_value_gbp'] - pool['pool_cost_gbp']
                continue
            except (ValueError, TypeError):
                pass

        # Fetch from Yahoo Finance
        candidates = resolve_configured_yf_candidates(ticker, "freetrade")
        if not candidates:
            # General fallbacks
            if ticker.endswith('.US'):
                candidates = [ticker[:-3]]
            elif ticker.endswith('.NL'):
                candidates = [f"{ticker[:-3]}.AS"]
            elif pool['currency'] in ['GBP', 'GBX']:
                candidates = [f"{ticker}.L", ticker, f"{ticker}.IL"]
            else:
                candidates = [ticker, f"{ticker}.L"]

        for cand in candidates:
            try:
                current_price = None
                native_currency = 'UNKNOWN'
                
                with SuppressOutput():
                    tk = yf.Ticker(cand)
                    history = tk.history(period="1d")
                    if history.empty:
                        history = tk.history(period="5d", interval="1d")
                    
                    if not history.empty:
                        closes = history['Close'].dropna()
                        if not closes.empty:
                            current_price = float(closes.iloc[-1])
                            native_currency = tk.fast_info.get('currency', 'UNKNOWN')
                    else:
                        fast_info = tk.fast_info or {}
                        info = tk.info or {}
                        fallback_price = fast_info.get('lastPrice') or info.get('currentPrice')
                        native_currency = fast_info.get('currency') or info.get('currency') or 'UNKNOWN'
                        if fallback_price is not None:
                            current_price = float(fallback_price)

                if current_price is not None:
                    # Normalize to GBP
                    if native_currency == 'GBp' or native_currency == 'GBX':
                        current_price = current_price / 100.0
                    elif native_currency == 'USD':
                        current_price = current_price * usd_to_gbp
                    elif native_currency == 'EUR':
                        current_price = current_price * eur_to_gbp

                    pool['current_price_gbp'] = current_price
                    pool['current_value_gbp'] = current_price * pool['qty']
                    pool['pn_l_gbp'] = pool['current_value_gbp'] - pool['pool_cost_gbp']
                    
                    # Update local cache dictionary
                    price_cache[ticker] = current_price
                    break
            except Exception:
                continue

    # Write updated cache back to file
    try:
        with open(cache_file_path, 'w', encoding='utf-8') as f:
            json.dump(price_cache, f, indent=4)
    except Exception as e:
        print(f"  Warning: Could not save price cache: {e}")

    return pools

def main():
    import argparse
    parser = argparse.ArgumentParser(description="List Freetrade ISA Transferred-Out Positions and Cost Basis.")
    parser.add_argument('--data', type=str, default='portfolio', help='Folder containing broker directories.')
    parser.add_argument('--cache', type=str, default='cache.json', help='Price cache JSON file.')
    args = parser.parse_args()

    data_dir = os.path.join(str(base_dir), args.data)
    cache_path = os.path.join(str(base_dir), args.cache)

    print("================================================================================")
    print("      FREETRADE ISA TRANSFERRED-OUT POSITIONS & COST BASIS RECONCILIATION")
    print("================================================================================")
    
    raw_txs = load_freetrade_isa_transactions(data_dir)
    if not raw_txs:
        print("No transactions found or folder missing. Exiting.")
        return

    pools = calculate_share_pools(raw_txs)
    pools = fetch_current_prices_for_transfers(pools, cache_path)

    # Separate Treasury Bills from standard equities
    tbills = {t: p for t, p in pools.items() if p['is_tbill']}
    equities = {t: p for t, p in pools.items() if not p['is_tbill']}

    # Print Equity transfers
    print("\n" + "=" * 105)
    print(f"{'=== EQUITY TRANSFERRED-OUT POSITIONS ===':^105}")
    print("=" * 105)
    print(f"{'Ticker':<10} | {'ISIN':<15} | {'Quantity':>12} | {'Avg Cost (Local)':>18} | {'Total Cost (GBP)':>18} | {'Current Value':>15} | {'P/L (GBP)':>12}")
    print("-" * 105)
    
    total_equity_cost_gbp = 0.0
    total_equity_value_gbp = 0.0
    total_equity_pnl_gbp = 0.0

    for ticker, p in sorted(equities.items()):
        total_equity_cost_gbp += p['pool_cost_gbp']
        
        avg_cost_str = f"{p['avg_cost_local']:.4f} {p['currency']}"
        cost_gbp_str = f"£{p['pool_cost_gbp']:.2f}"
        
        if p['current_value_gbp'] is not None:
            total_equity_value_gbp += p['current_value_gbp']
            val_str = f"£{p['current_value_gbp']:.2f}"
            pnl = p['pn_l_gbp']
            total_equity_pnl_gbp += pnl
            pnl_str = f"{'+' if pnl >= 0 else ''}£{pnl:.2f}"
        else:
            val_str = "N/A"
            pnl_str = "N/A"

        print(f"{ticker:<10} | {p['isin']:<15} | {p['qty']:>12.4f} | {avg_cost_str:>18} | {cost_gbp_str:>18} | {val_str:>15} | {pnl_str:>12}")

    print("-" * 105)
    print(f"{'TOTAL EQUITIES':<43} | Cost: £{total_equity_cost_gbp:.2f} | Value: £{total_equity_value_gbp:.2f} | P/L: {'+' if total_equity_pnl_gbp >= 0 else ''}£{total_equity_pnl_gbp:.2f}")
    
    # Print T-Bill transfers
    if tbills:
        print("\n" + "=" * 105)
        print(f"{'=== UK TREASURY BILLS TRANSFERRED/REDEEMED ===':^105}")
        print("=" * 105)
        print(f"{'ISIN':<20} | {'Quantity (Par)':>15} | {'Avg Cost (GBP)':>20} | {'Total Cost (GBP)':>20} | {'Maturity Value':>20}")
        print("-" * 105)
        
        total_tbill_cost_gbp = 0.0
        total_tbill_value_gbp = 0.0

        for ticker, p in sorted(tbills.items()):
            total_tbill_cost_gbp += p['pool_cost_gbp']
            total_tbill_value_gbp += p['qty']
            avg_cost_str = f"£{p['avg_cost_gbp']:.4f}"
            cost_gbp_str = f"£{p['pool_cost_gbp']:.2f}"
            val_str = f"£{p['qty']:.2f}"
            
            print(f"{p['isin']:<20} | {p['qty']:>15.2f} | {avg_cost_str:>20} | {cost_gbp_str:>20} | {val_str:>20}")

        print("-" * 105)
        print(f"{'TOTAL TREASURY BILLS':<38} | Cost: £{total_tbill_cost_gbp:.2f} | Maturity Value: £{total_tbill_value_gbp:.2f}")

    print("================================================================================")

if __name__ == "__main__":
    main()
