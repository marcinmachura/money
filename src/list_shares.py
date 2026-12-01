import argparse
import glob
import os
import re
import pandas as pd
import yfinance as yf
from src.data_pipeline.etl import run_etl
from src.data_pipeline.enrichment import fetch_current_prices, SuppressOutput


UK_TBILL_ISIN_RE = re.compile(r"^GB00[A-Z0-9]{8}$")


def is_freetrade_uk_tbill(record) -> bool:
    broker = getattr(record, 'broker', '')
    ticker = str(getattr(record, 'ticker', '') or '')
    isin = str(getattr(record, 'isin', '') or '')

    return (
        broker.lower() == 'freetrade'
        and ticker == isin
        and bool(UK_TBILL_ISIN_RE.fullmatch(ticker))
    )


def print_freetrade_uk_tbill_log(all_transactions) -> None:
    tbill_transactions = sorted(
        [t for t in all_transactions if is_freetrade_uk_tbill(t)],
        key=lambda transaction: transaction.timestamp,
    )

    if not tbill_transactions:
        return

    print("\n" + "=" * 80)
    print("=== FREETRADE UK T-BILL LOG (poza główną tabelą portfela) ===")
    print("=" * 80)

    running_quantities = {}
    for idx, transaction in enumerate(tbill_transactions, 1):
        key = (transaction.ticker, transaction.broker, transaction.account_type)
        current_qty = running_quantities.get(key, 0.0)
        if transaction.action == 'BUY':
            current_qty += transaction.quantity
        elif transaction.action == 'SELL':
            current_qty -= transaction.quantity
        running_quantities[key] = current_qty

        date_str = transaction.timestamp.strftime('%Y-%m-%d')
        print(
            f"{idx:02d}. Data: {date_str} | Ticker/ISIN: {transaction.ticker:12s} "
            f"| Broker: {transaction.broker:10s} [{transaction.account_type:3s}] "
            f"| Akcja: {transaction.action:4s} | Ilość: {transaction.quantity:>10.4f} "
            f"| Kwota: {transaction.total_amount:>9.2f} {transaction.currency} "
            f"| Bilans po tx: {current_qty:>10.4f}"
        )

    print("\nPodsumowanie serii UK T-Bill:")
    for idx, (key, quantity) in enumerate(sorted(running_quantities.items()), 1):
        ticker, broker, account_type = key
        status = 'ZAMKNIETA' if abs(quantity) <= 0.0001 else 'OTWARTA'
        print(
            f"{idx:02d}. {ticker:12s} | Broker: {broker:10s} [{account_type:3s}] "
            f"| Końcowa ilość: {quantity:>10.4f} | Status: {status}"
        )


def print_positions_with_missing_pricing(positions) -> None:
    flagged_positions = [
        position
        for position in positions
        if position.total_invested_gbp is None
        or position.current_price is None
        or position.current_value is None
    ]

    if not flagged_positions:
        return

    print("\n" + "=" * 80)
    print("=== POZYCJE Z NIEPEŁNĄ WYCENĄ / BRAKIEM KOSZTU WEJŚCIA ===")
    print("=" * 80)

    flagged_positions.sort(key=lambda p: (p.broker, p.account_type, p.ticker))

    for idx, position in enumerate(flagged_positions, 1):
        reasons = []
        if position.total_invested_gbp is None:
            reasons.append('brak kosztu wejścia GBP')
        if position.current_price is None or position.current_value is None:
            reasons.append('brak bieżącej wyceny')

        status = 'ZAMKNIETA' if abs(position.quantity) <= 0.0001 else 'OTWARTA'

        price_str = f"{position.current_price:.2f}" if position.current_price is not None else "BRAK"
        val_str = f"{position.current_value:.2f}" if position.current_value is not None else "BRAK"

        print(
            f"{idx:02d}. Ticker: {position.ticker:10s} | Broker: {position.broker:15s} [{position.account_type:3s}] "
            f"| Ilość szt: {position.quantity:>8.4f} | Suma Zainwestowana: {position.total_invested:>8.2f} {position.currency} "
            f"| Cena (GBP): {price_str:>8s} | Wartosc (GBP): {val_str:>10s} | Status: {status:>9s} | Problem: {', '.join(reasons)}"
        )


def load_ii_snapshot_quantities(data_dir: str) -> dict[tuple[str, str], float]:
    snapshot_quantities: dict[tuple[str, str], float] = {}

    for entry in os.scandir(data_dir):
        if not entry.is_dir() or not entry.name.lower().startswith('ii_'):
            continue

        account_type = entry.name.split('_', 1)[1].strip().upper()
        for file_path in glob.glob(os.path.join(entry.path, '*snapshot*.csv')):
            try:
                df = pd.read_csv(file_path)
            except Exception:
                continue

            df.columns = [str(column).lstrip('\ufeff').strip() for column in df.columns]

            if 'Symbol' not in df.columns or 'Qty' not in df.columns:
                continue

            for _, row in df.iterrows():
                symbol = str(row.get('Symbol', '')).strip().strip('"')
                if not symbol or symbol.lower() == 'nan' or symbol.lower() == 'totals':
                    continue

                qty_raw = str(row.get('Qty', '')).replace(',', '').strip().strip('"')
                try:
                    qty = float(qty_raw)
                except ValueError:
                    continue

                snapshot_quantities[(symbol, account_type)] = qty

    return snapshot_quantities


def build_quantity_summary(all_transactions, *, broker: str | None = None, action: str | None = None) -> dict[tuple[str, str], float]:
    quantities: dict[tuple[str, str], float] = {}

    for transaction in all_transactions:
        if broker is not None and transaction.broker.lower() != broker.lower():
            continue
        if action is not None and transaction.action != action:
            continue

        key = (transaction.ticker, transaction.account_type)
        quantities[key] = quantities.get(key, 0.0)

        if action == 'TRANSFER_OUT':
            quantities[key] += transaction.quantity
        elif transaction.action == 'BUY':
            quantities[key] += transaction.quantity
        elif transaction.action in ['SELL', 'TRANSFER_OUT']:
            quantities[key] -= transaction.quantity

    return quantities


def print_transfer_and_ii_checks(all_transactions, data_dir: str) -> None:
    transfer_out_quantities = {}
    for transaction in all_transactions:
        if transaction.broker.lower() in ['212', 'trading212'] and transaction.action == 'TRANSFER_OUT':
            key = (transaction.ticker, transaction.account_type)
            transfer_out_quantities[key] = transfer_out_quantities.get(key, 0.0) + transaction.quantity

    ii_log_quantities = build_quantity_summary(all_transactions, broker='ii')
    ii_snapshot_quantities = load_ii_snapshot_quantities(data_dir)

    if not transfer_out_quantities and not ii_log_quantities and not ii_snapshot_quantities:
        return

    print("\n" + "=" * 80)
    print("=== CHECK: TRANSFERS + II RECONCILIATION ===")
    print("=" * 80)
    print("Uwaga: jawne TRANSFER_OUT śledzimy obecnie tylko z Trading 212. Parser II widzi tylko BUY/SELL z Debit/Credit.")

    if transfer_out_quantities:
        print("\n212 TRANSFER OUT vs II GIA (exact ticker check):")
        for idx, ((ticker, source_account), quantity) in enumerate(sorted(transfer_out_quantities.items()), 1):
            ii_log_qty = ii_log_quantities.get((ticker, 'GIA'), 0.0)
            ii_snapshot_qty = ii_snapshot_quantities.get((ticker, 'GIA'), 0.0)
            exact_status = 'ZGODNE' if abs(quantity - ii_snapshot_qty) <= 0.0001 else 'ROZNICA'
            print(
                f"{idx:02d}. Ticker: {ticker:10s} | Z 212 [{source_account:3s}] out: {quantity:>8.4f} "
                f"| II log [GIA]: {ii_log_qty:>8.4f} | II snapshot [GIA]: {ii_snapshot_qty:>8.4f} | Status: {exact_status}"
            )
    else:
        print("\nBrak jawnych TRANSFER_OUT z 212 w bieżących danych.")

    ii_accounts = sorted({account_type for _, account_type in ii_snapshot_quantities} | {account_type for _, account_type in ii_log_quantities})
    if ii_accounts:
        print("\nII log vs snapshot:")
        for account_type in ii_accounts:
            mismatches = []
            account_symbols = sorted(
                {ticker for ticker, acc in ii_log_quantities if acc == account_type}
                | {ticker for ticker, acc in ii_snapshot_quantities if acc == account_type}
            )

            for ticker in account_symbols:
                log_qty = ii_log_quantities.get((ticker, account_type), 0.0)
                snapshot_qty = ii_snapshot_quantities.get((ticker, account_type), 0.0)
                if abs(log_qty - snapshot_qty) > 0.0001:
                    mismatches.append((ticker, log_qty, snapshot_qty))

            if not mismatches:
                print(f"- II [{account_type}] snapshot pokrywa się z logiem transakcji.")
            else:
                print(f"- II [{account_type}] rozjazdy log vs snapshot:")
                for idx, (ticker, log_qty, snapshot_qty) in enumerate(mismatches, 1):
                    print(
                        f"  {idx:02d}. Ticker: {ticker:10s} | Log: {log_qty:>10.4f} | Snapshot: {snapshot_qty:>10.4f}"
                    )

    print("\nII transfer-out:")
    print("- W obecnym kodzie nie wykrywamy jawnych transferów wychodzących z II, bo parser II mapuje tylko Debit->BUY i Credit->SELL.")


def print_account_type_investment_summary(positions) -> None:
    totals_by_account_type = {
        'ISA': 0.0,
        'GIA': 0.0,
        'SIPP': 0.0,
        'CFD': 0.0,
    }

    for position in positions:
        account_type = str(getattr(position, 'account_type', '') or '').upper()
        if account_type not in totals_by_account_type:
            continue

        total_invested_gbp = getattr(position, 'total_invested_gbp', None)
        if total_invested_gbp is None:
            continue

        totals_by_account_type[account_type] += float(total_invested_gbp)

    print("\n" + "=" * 80)
    print("=== PODSUMOWANIE INWESTYCJI WG TYPU KONTA (GBP) ===")
    print("=" * 80)
    print(f"Ile mam w sumie (GBP) inwestycji na ISA:  {totals_by_account_type['ISA']:.2f}")
    print(f"Ile mam w sumie (GBP) inwestycji na GIA:  {totals_by_account_type['GIA']:.2f}")
    print(f"Ile mam w sumie (GBP) inwestycji na SIPP: {totals_by_account_type['SIPP']:.2f}")
    print(f"Ile mam w sumie (GBP) inwestycji na CFD:  {totals_by_account_type['CFD']:.2f}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache', type=str, help='Path to JSON cache file for prices', default=None)
    parser.add_argument('--data', type=str, help='Directory containing the data (default: portfolio)', default='portfolio')
    args = parser.parse_args()

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base_dir, args.data)
    
    print("Odcytuję bazę twojej historii i liczę ilość akcji...")
    positions, all_transactions = run_etl(data_dir)
    transfers_out = [t for t in all_transactions if t.action == 'TRANSFER_OUT']
    positions = [position for position in positions if not is_freetrade_uk_tbill(position)]
    
    if not positions and not transfers_out:
         print("Brak otwartych pozycji z logów.")
         return
         
    # Pobieranie aktualnych cen z YF (lub z cache)
    positions = fetch_current_prices(positions, cache_file=args.cache)
    
    print("\n" + "="*80)
    print("=== TWOJE AKTUALNE AKCJE (Wielkość Portfela & Wartość dzis - YFinance) ===")
    print("="*80)
    
    positions.sort(key=lambda p: (p.broker, p.account_type, p.ticker))
    
    for idx, p in enumerate(positions, 1):
        price_str = f"{p.current_price:.2f}" if p.current_price else "BRAK"
        val_str = f"{p.current_value:.2f}" if p.current_value else "BRAK"
        
        pnl_str = "BRAK"
        if p.current_value is not None and getattr(p, 'total_invested_gbp', None) is not None:
            if p.quantity >= 0:
                pnl = p.current_value - p.total_invested_gbp
            else:
                pnl = p.total_invested_gbp + p.current_value
            pnl_str = f"{pnl:+.2f}"
            
        print(f"{idx:02d}. Ticker: {p.ticker:10s} | Broker: {p.broker:15s} [{p.account_type:3s}] | Ilość szt: {p.quantity:>8.4f} | Suma Zainwestowana: {p.total_invested:>8.2f} {p.currency} | Cena (GBP): {price_str:>8s} | Wartosc (GBP): {val_str:>10s} | P/L (GBP): {pnl_str:>10s}")

    if transfers_out:
        print("\n" + "="*80)
        print("=== TRANSFER OUT (Wytransferowane pozycje do zewn. brokerów, np. ii) ===")
        print("="*80)
        
        transfers_grouped = {}
        avg_buy_prices = {}
        
        fx_hist = {}
        def get_hist_fx(curr: str, dt) -> float:
            curr = curr.upper()
            if curr == 'GBP': return 1.0
            if curr == 'GBX': return 0.01
            
            if curr not in fx_hist:
                try:
                    with SuppressOutput():
                         h = yf.Ticker(f"{curr}GBP=X").history(period="5y")
                         if not h.empty:
                             h.index = pd.to_datetime(h.index, utc=True)
                             fx_hist[curr] = h['Close']
                         else:
                             fx_hist[curr] = None
                except Exception:
                    fx_hist[curr] = None
                    
            series = fx_hist[curr]
            if series is not None and not series.empty:
                dt_tz = pd.to_datetime(dt, utc=True)
                rate = series.asof(dt_tz)
                if pd.notna(rate):
                    return float(rate)
            return 0.75 if curr == 'USD' else 0.85

        # Calculate average buy prices
        for t in all_transactions:
            if t.action == 'BUY':
                key = (t.ticker, t.broker, t.account_type)
                if key not in avg_buy_prices:
                    avg_buy_prices[key] = {'qty': 0.0, 'val': 0.0, 'val_gbp': 0.0, 'curr': t.currency}
                avg_buy_prices[key]['qty'] += t.quantity
                avg_buy_prices[key]['val'] += t.total_amount
                
                fx = get_hist_fx(t.currency, t.timestamp)
                avg_buy_prices[key]['val_gbp'] += t.total_amount * fx
                
        for t in transfers_out:
            key = (t.ticker, t.broker, t.account_type)
            if key not in transfers_grouped:
                transfers_grouped[key] = 0.0
            transfers_grouped[key] += t.quantity
            
        for idx, (key, qty) in enumerate(sorted(transfers_grouped.items()), 1):
            ticker, broker, acc = key
            avg_price = 0.0
            avg_price_gbp = 0.0
            currency = 'GBP'
            
            if key in avg_buy_prices and avg_buy_prices[key]['qty'] > 0:
                avg_price = avg_buy_prices[key]['val'] / avg_buy_prices[key]['qty']
                avg_price_gbp = avg_buy_prices[key]['val_gbp'] / avg_buy_prices[key]['qty']
                currency = avg_buy_prices[key]['curr']
                
            avg_price_str = f"{avg_price:.2f} {currency}" if avg_price > 0 else "BRAK"
            total_transfer_val = qty * avg_price
            val_str = f"{total_transfer_val:.2f} {currency}" if avg_price > 0 else "BRAK"
            
            book_cost_gbp_str = f"{(qty * avg_price_gbp):.2f}" if avg_price_gbp > 0 else "BRAK"
            
            print(f"{idx:02d}. Ticker: {ticker:10s} | Odesłano z: {broker:15s} [{acc:3s}] | Łączna Ilość: {qty:>8.4f} | Szac. Cena Zakupu: {avg_price_str:>12s} | Wartość Oryg.: {val_str:>14s} | Book Cost (GBP): {book_cost_gbp_str:>10s}")

    print_freetrade_uk_tbill_log(all_transactions)
    print_positions_with_missing_pricing(positions)
    print_transfer_and_ii_checks(all_transactions, data_dir)
    print_account_type_investment_summary(positions)
        
if __name__ == "__main__":
    main()
