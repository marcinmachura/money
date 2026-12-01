import pandas as pd
from src.data_pipeline.models import BrokerTransaction

def parse_freetrade_csv(file_path: str, mapped_broker: str, mapped_account_type: str) -> list[BrokerTransaction]:
    df = pd.read_csv(file_path)
    transactions = []
    
    for _, row in df.iterrows():
        if row.get('Type') == 'ORDER' and pd.notna(row.get('ISIN')):
            action = str(row.get('Buy / Sell')).upper()
            if action in ['BUY', 'SELL']:
                
                # Freetrade Total amount extraction
                total_col = 'Total Amount' if 'Total Amount' in row else 'Total Amount in Account Currency'
                total_val = row[total_col] if pd.notna(row.get(total_col)) else 0.0
                
                transactions.append(
                    BrokerTransaction(
                        timestamp=pd.to_datetime(row['Timestamp']),
                        broker=mapped_broker,
                        account_type=mapped_account_type,
                        action=action, # type: ignore
                        ticker=str(row['Ticker']),
                        isin=str(row['ISIN']),
                        quantity=float(row['Quantity']),
                        total_amount=abs(float(total_val)),
                        currency=str(row.get('Account Currency', 'GBP'))
                    )
                )
    return transactions
