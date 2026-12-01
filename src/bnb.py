import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

from src.data_pipeline.etl import run_etl

def main():
    parser = argparse.ArgumentParser(description="Bed and Breakfast (BnB) checker: lists recently sold positions on GIA accounts.")
    parser.add_argument('--data', type=str, default='portfolio', help='Directory containing the portfolio data')
    args = parser.parse_args()

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base_dir, args.data)

    if not os.path.exists(data_dir):
        print(f"Błąd: Katalog '{data_dir}' nie istnieje.")
        sys.exit(1)

    print("Wczytywanie danych...")
    _, all_transactions = run_etl(data_dir)

    now = datetime.now(timezone.utc)
    cutoff_date = now - timedelta(days=60)

    sold_positions = []
    
    for t in all_transactions:
        ts = t.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
            
        if t.account_type.upper() == 'GIA' and t.action == 'SELL' and ts >= cutoff_date:
            price = 0.0
            if t.quantity != 0:
                price = abs(t.total_amount / t.quantity)
                
            sold_positions.append({
                'ticker': t.ticker,
                'broker': t.broker,
                'date': ts,
                'quantity': abs(t.quantity),
                'amount': abs(t.total_amount),
                'currency': t.currency,
                'price': price,
                'pnl': t.realized_pnl
            })

    if not sold_positions:
        print("\nBrak sprzedanych pozycji na kontach GIA w ciągu ostatnich 30 dni.")
        return

    sold_positions.sort(key=lambda x: (x['ticker'].upper(), x['date']))

    print("\n" + "=" * 105)
    print("=== SPRZEDANE POZYCJE GIA (OSTATNIE 30 DNI - UWAGA NA BED AND BREAKFAST) ===")
    print("=" * 105)
    print(f"{'Data':<12} | {'Ticker':<10} | {'Broker':<15} | {'Ilość':>10} | {'Cena':>10} | {'Kwota':>12} | {'Zysk Netto':>14}")
    print("-" * 105)
    
    for p in sold_positions:
        date_str = p['date'].strftime('%Y-%m-%d')
        price_str = f"{p['price']:.2f} {p['currency']}"
        amount_str = f"{p['amount']:.2f} {p['currency']}"
        pnl_str = f"{p['pnl']:.2f} {p['currency']}" if p['pnl'] is not None else "BRAK"
        print(f"{date_str:<12} | {p['ticker']:<10} | {p['broker']:<15} | {p['quantity']:>10.4f} | {price_str:>10} | {amount_str:>12} | {pnl_str:>14}")
        
if __name__ == '__main__':
    main()
