import pandas as pd
from src.data_pipeline.models import BrokerTransaction

def parse_trading212_csv(file_path: str, mapped_broker: str, mapped_account_type: str) -> list[BrokerTransaction]:
    df = pd.read_csv(file_path)
    transactions = []
    
    for _, row in df.iterrows():
        action_raw = str(row.get('Action', '')).upper()
        
        if 'BUY' in action_raw or action_raw == 'STOCK DISTRIBUTION':
            action = 'BUY'
        elif 'SELL' in action_raw:
            action = 'SELL'
        elif action_raw == 'TRANSFER OUT':
            action = 'TRANSFER_OUT'
        else:
            continue

        if pd.isna(row.get('Ticker')):
            continue

        total_val = row.get('Total', 0.0)
        if pd.isna(total_val):
            total_val = 0.0

        realized_pnl = row.get('Result')
        if pd.isna(realized_pnl):
            realized_pnl = None
            
        transactions.append(
            BrokerTransaction(
                timestamp=pd.to_datetime(row['Time']),
                broker=mapped_broker,
                account_type=mapped_account_type,
                action=action, # type: ignore
                ticker=str(row['Ticker']),
                isin=str(row['ISIN']),
                quantity=float(row['No. of shares']),
                total_amount=abs(float(total_val)),
                currency=str(row.get('Currency (Total)', 'GBP')),
                realized_pnl=None if realized_pnl is None else float(realized_pnl),
                external_id=None if pd.isna(row.get('ID')) else str(row.get('ID')).strip(),
            )
        )
    return transactions
