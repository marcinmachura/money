import yfinance as yf
import os
import sys
import json
from src.data_pipeline.models import PortfolioPosition
from src.data_pipeline.ticker_mapping import resolve_configured_yf_candidates, resolve_manual_price_override


def _sanitize_price_cache(price_cache: object) -> tuple[dict[str, float | int], int]:
    if not isinstance(price_cache, dict):
        return {}, 0

    sanitized: dict[str, float | int] = {}
    removed_count = 0

    for ticker, value in price_cache.items():
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            sanitized[str(ticker)] = value
            continue

        if numeric_value > 0:
            sanitized[str(ticker)] = value
        else:
            removed_count += 1

    return sanitized, removed_count

class SuppressOutput:
    def __enter__(self):
        self._original_stdout = sys.stdout
        self._original_stderr = sys.stderr
        self._devnull = open(os.devnull, 'w')
        sys.stdout = self._devnull
        sys.stderr = self._devnull
    def __exit__(self, exc_type, exc_val, exc_tb):
        sys.stdout = self._original_stdout
        sys.stderr = self._original_stderr
        self._devnull.close()

def fetch_current_prices(positions: list[PortfolioPosition], cache_file: str | None = None) -> list[PortfolioPosition]:
    print("Fetching live FX rates and market prices via Yahoo Finance (this may take a minute)...")
    
    price_cache = {}
    if cache_file and os.path.exists(cache_file):
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                price_cache = json.load(f)
            price_cache, removed_count = _sanitize_price_cache(price_cache)
            print(f"  [Cache] Loaded {len(price_cache)} prices from {cache_file}")
            if removed_count:
                print(f"  [Cache] Removed {removed_count} non-positive cached prices")
        except Exception as e:
            print(f"  [Cache Error] Failed to read {cache_file}: {e}")
    try:
        with SuppressOutput():
            usd_to_gbp = yf.Ticker('USDGBP=X').fast_info.get('lastPrice', 0.75)
            eur_to_gbp = yf.Ticker('EURGBP=X').fast_info.get('lastPrice', 0.85)
            pln_to_gbp = yf.Ticker('PLNGBP=X').fast_info.get('lastPrice', 0.20)
            czk_to_gbp = yf.Ticker('CZKGBP=X').fast_info.get('lastPrice', 0.034)
    except Exception:
        usd_to_gbp = 0.75
        eur_to_gbp = 0.85
        pln_to_gbp = 0.20
        czk_to_gbp = 0.034

    for p in positions:
        if getattr(p, 'total_invested_gbp', None) is None:
            if p.currency.upper() == 'USD':
                p.total_invested_gbp = p.total_invested * usd_to_gbp
            elif p.currency.upper() == 'EUR':
                p.total_invested_gbp = p.total_invested * eur_to_gbp
            elif p.currency.upper() == 'PLN':
                p.total_invested_gbp = p.total_invested * pln_to_gbp
            elif p.currency.upper() == 'CZK':
                p.total_invested_gbp = p.total_invested * czk_to_gbp
            elif p.currency.upper() == 'GBX':
                p.total_invested_gbp = p.total_invested / 100.0
            else:
                p.total_invested_gbp = p.total_invested

        manual_price_override = resolve_manual_price_override(p.ticker, p.broker)
        if manual_price_override is not None:
            manual_price = manual_price_override.get('price_gbp')
            if manual_price is not None:
                p.current_price = float(manual_price)
                val = p.current_price * p.quantity * getattr(p, 'contract_multiplier', 1.0)
                p.current_value = val if val != 0 else None
                if cache_file:
                    price_cache[p.ticker] = p.current_price
                continue

        if p.ticker in price_cache:
            cached_price = price_cache[p.ticker]
            try:
                cached_price_value = float(cached_price)
            except (TypeError, ValueError):
                cached_price_value = None

            if cached_price_value is not None and cached_price_value > 0:
                p.current_price = cached_price_value
                val = p.current_price * p.quantity * getattr(p, 'contract_multiplier', 1.0)
                p.current_value = val if val != 0 else None
                continue
            
        raw_ticker = p.ticker.rstrip('.')
        configured_candidates = resolve_configured_yf_candidates(p.ticker, p.broker)
        
        candidates = []
        if configured_candidates:
            candidates = configured_candidates
        elif raw_ticker == 'CFD:GOLD':
            candidates = ['GC=F', 'XAUUSD=X']
        elif raw_ticker == 'CFD:SILVER':
            candidates = ['SI=F', 'XAGUSD=X']
        elif raw_ticker == 'CFD:NATGAS':
            candidates = ['NG=F']
        elif raw_ticker == 'CFD:PALLADIUM':
            candidates = ['PA=F']
        elif raw_ticker == 'CFD:PLATINIUM':
            candidates = ['PL=F']
        elif raw_ticker.startswith('CFD:'):
            base = raw_ticker[4:] # remove CFD:
            if base.endswith('.US'):
                base = base[:-3]
            elif base.endswith('.NL'):
                base = base[:-3] + '.AS'
            elif base.endswith('.UK'):
                base = base[:-3] + '.L'
            elif base.endswith('.DE'):
                base = base[:-3] + '.DE'
            elif base.endswith('.MI'):
                base = base[:-3] + '.MI'
            elif base.endswith('.PA'):
                base = base[:-3] + '.PA'
            candidates = [base]
        elif raw_ticker.endswith('.US') and not raw_ticker.isupper():
            candidates = [raw_ticker[:-3].upper()]
        elif raw_ticker.endswith('.NL') and not raw_ticker.isupper():
            candidates = [f"{raw_ticker[:-3].upper()}.AS"]
        elif raw_ticker.endswith('m') and not raw_ticker.isupper():
            candidates = [f"{raw_ticker[:-1].upper()}.MI"]
        elif raw_ticker.endswith('d') and not raw_ticker.isupper():
            candidates = [f"{raw_ticker[:-1].upper()}.DE"]
        elif raw_ticker.endswith('p') and not raw_ticker.isupper():
            candidates = [f"{raw_ticker[:-1].upper()}.PA"]
        elif raw_ticker.endswith('a') and not raw_ticker.isupper():
            candidates = [f"{raw_ticker[:-1].upper()}.AS"]
        else:
            raw_ticker = raw_ticker.upper()
            
            # Additional fallback heuristics for .US and .NL
            if raw_ticker.endswith('.US'):
                candidates = [raw_ticker[:-3]]
            elif raw_ticker.endswith('.NL'):
                candidates = [f"{raw_ticker[:-3]}.AS"]
            elif p.currency in ['GBP', 'GBX']:
                candidates = [f"{raw_ticker}.L", raw_ticker, f"{raw_ticker}.IL"]
            else:
                candidates = [raw_ticker, f"{raw_ticker}.L"]
            
        for cand in candidates:
            try:
                native_currency = 'UNKNOWN'
                with SuppressOutput():
                    tk = yf.Ticker(cand)
                    history = tk.history(period="1d")
                    if history.empty:
                        history = tk.history(period="5d", interval="1d")
                if not history.empty:
                    closes = history['Close'].dropna()
                    if closes.empty:
                        continue
                    current_price = float(closes.iloc[-1])
                    native_currency = tk.fast_info.get('currency', 'UNKNOWN')
                else:
                    current_price = None
                    with SuppressOutput():
                        fast_info = tk.fast_info or {}
                        info = tk.info or {}
                    fallback_price = (
                        fast_info.get('lastPrice')
                        or fast_info.get('regularMarketPrice')
                        or info.get('currentPrice')
                        or info.get('regularMarketPrice')
                    )
                    native_currency = (
                        fast_info.get('currency')
                        or info.get('currency')
                        or 'UNKNOWN'
                    )
                    if fallback_price is not None:
                        current_price = float(fallback_price)

                if current_price is None:
                    continue

                # Normalizacja do funta brytyjskiego (GBP)
                if native_currency == 'GBp':
                    current_price = current_price / 100.0
                elif native_currency == 'USD':
                    current_price = current_price * usd_to_gbp
                elif native_currency == 'EUR':
                    current_price = current_price * eur_to_gbp
                elif native_currency == 'PLN':
                    current_price = current_price * pln_to_gbp
                elif native_currency == 'CZK':
                    current_price = current_price * czk_to_gbp

                p.current_price = current_price
                val = current_price * p.quantity * getattr(p, 'contract_multiplier', 1.0)
                p.current_value = val if val != 0 else None

                if cache_file:
                    price_cache[p.ticker] = current_price

                break
            except Exception:
                continue

    missing = [p for p in positions if p.current_price is None]
    if missing:
        print("\n" + "!"*60)
        print("⚠️  MISSING DATA: Could not fetch prices for these assets:")
        print("!"*60)
        for m in missing:
            print(f"  - Ticker: {m.ticker:10s} | ISIN: {m.isin:15s} | Qty: {m.quantity}")
        print("!"*60 + "\n")

    if cache_file:
        try:
            price_cache, removed_count = _sanitize_price_cache(price_cache)
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(price_cache, f, indent=4)
            if removed_count:
                print(f"  [Cache] Purged {removed_count} non-positive entries before saving {cache_file}")
        except Exception as e:
            print(f"  [Cache Error] Failed to write {cache_file}: {e}")

    return positions
