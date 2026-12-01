import re
import pandas as pd
from src.data_pipeline.models import BrokerTransaction

def parse_manual_dat(file_path: str, mapped_broker: str, mapped_account_type: str) -> list[BrokerTransaction]:
    transactions = []
    
    with open(file_path, 'r', encoding='utf-8') as f:
        broker = mapped_broker
        account_type = mapped_account_type
        date_val = pd.to_datetime('today')
        
        for line in f:
            line = line.strip()
            if not line:
                continue
                
            if line.startswith('#{'):
                m_date = re.search(r'date="([^"]+)"', line)
                if m_date: date_val = pd.to_datetime(m_date.group(1))
                continue
                
            if line.startswith('ticker,'):
                continue
                
            parts = [p.strip() for p in line.split(',')]
            if len(parts) >= 3:
                ticker = parts[0]
                try:
                    qty = float(parts[1])
                except ValueError:
                    continue
                    
                try:
                    price = float(parts[2].replace(',', '.'))
                except ValueError:
                    continue
                    
                currency = 'GBP'
                if ticker.endswith('.US') or 'USD' in ticker:
                    currency = 'USD'
                elif ticker.endswith('.DE') or ticker.endswith('.NL') or ticker.endswith('.PA') or ticker.endswith('.AS'):
                    currency = 'EUR'
                    
                contract_val_gbp = None
                if len(parts) >= 4:
                    if parts[3].strip().isalpha():
                        currency = parts[3].strip().upper()
                    else:
                        try:
                            contract_val_gbp = float(parts[3].replace(',', '.'))
                        except ValueError:
                            pass
                if len(parts) >= 5:
                    try:
                        contract_val_gbp = float(parts[4].replace(',', '.'))
                    except ValueError:
                        pass
                
                contract_multiplier = 1.0
                if contract_val_gbp is not None and qty != 0 and price != 0:
                     fx_guess = 1.33 if currency == 'USD' else (1.18 if currency == 'EUR' else 1.0)
                     contract_multiplier = (contract_val_gbp * fx_guess) / (abs(qty) * price)
                     
                total_amount = abs(qty) * price * contract_multiplier
                    
                action = 'BUY' if qty > 0 else 'SELL'
                transactions.append(
                    BrokerTransaction(
                        timestamp=date_val,
                        broker=broker,
                        account_type=account_type,
                        action=action, # type: ignore
                        ticker=ticker,
                        isin=ticker, 
                        quantity=abs(qty),
                        total_amount=total_amount,
                        currency=currency, 
                        contract_multiplier=contract_multiplier,
                        total_amount_gbp=contract_val_gbp
                    )
                )
    return transactions
