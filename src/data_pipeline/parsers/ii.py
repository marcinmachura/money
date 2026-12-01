import math
import pandas as pd
from src.data_pipeline.models import BrokerTransaction

def parse_ii_csv(file_path: str, mapped_broker: str, mapped_account_type: str) -> list[BrokerTransaction]:
    df = pd.read_csv(file_path)
    df.columns = [str(column).replace('\ufeff', '').replace('\u200b', '').strip() for column in df.columns]
    transactions = []
    
    for _, row in df.iterrows():
        if pd.isna(row.get('Symbol')) or row.get('Symbol') == 'n/a':
            continue
            
        ticker = str(row['Symbol'])
        qty_raw = str(row.get('Quantity', '0'))
        if qty_raw == 'n/a':
            continue
            
        try:
            qty = float(qty_raw.replace(',', ''))
        except ValueError:
            continue
        if math.isnan(qty):
            continue
            
        debit_raw = str(row.get('Debit', 'n/a')).replace('£', '').replace(',', '').strip()
        credit_raw = str(row.get('Credit', 'n/a')).replace('£', '').replace(',', '').strip()
        
        if debit_raw != 'n/a' and debit_raw != 'nan':
            action = 'BUY'
            total = float(debit_raw)
        elif credit_raw != 'n/a' and credit_raw != 'nan':
            action = 'SELL'
            total = float(credit_raw)
        else:
            continue
            
        date_value = row.get('Date')
        if pd.isna(date_value) or str(date_value).strip() in {'', 'n/a', 'nan'}:
            date_value = row.get('Settlement Date')

        parsed_timestamp = pd.to_datetime(date_value, dayfirst=True, errors='coerce')
        
        transactions.append(
            BrokerTransaction(
                timestamp=parsed_timestamp,
                broker=mapped_broker,
                account_type=mapped_account_type,
                action=action, # type: ignore
                ticker=ticker,
                isin=ticker, # II uses Sedol instead of ISIN, but we will store ticker
                quantity=qty,
                total_amount=abs(total),
                currency='GBP' # II always provides debit/credit in GBP
            )
        )
    return transactions
