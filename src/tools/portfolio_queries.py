import datetime

def check_holding(ticker: str, context: dict) -> dict:
    """Sprawdza, czy mamy daną akcję w portfolio i na jakim koncie."""
    positions = context.get("positions", [])
    found = []
    for p in positions:
        if p.ticker.upper() == ticker.upper():
            found.append({
                "broker": p.broker,
                "account_type": p.account_type,
                "quantity": p.quantity
            })
    
    if not found:
        return {"status": "NOT_FOUND", "message": f"Nie posiadamy akcji {ticker} w portfolio."}
    
    return {"status": "FOUND", "holdings": found}

def check_bb_status(ticker: str, context: dict) -> dict:
    """Sprawdza datę ostatniej sprzedaży na GIA (Bed and Breakfast rule)."""
    transactions = context.get("transactions", [])
    
    # Sort transactions descending by date
    gia_sells = [
        t for t in transactions 
        if t.ticker.upper() == ticker.upper() 
        and t.account_type.upper() == "GIA" 
        and t.action.upper() == "SELL"
    ]
    
    if not gia_sells:
        return {"status": "NO_RECENT_SELL", "message": f"Brak historii sprzedaży {ticker} na koncie GIA."}
        
    gia_sells.sort(key=lambda x: x.timestamp, reverse=True)
    last_sell = gia_sells[0]
    
    # Normalize timezone: compare both as naive UTC or both as aware UTC
    sell_ts = last_sell.timestamp
    now = datetime.datetime.now(datetime.timezone.utc)
    if sell_ts.tzinfo is None:
        now = now.replace(tzinfo=None)
    days_since = (now - sell_ts).days
    
    return {
        "status": "SELL_FOUND",
        "last_sell_date": last_sell.timestamp.isoformat(),
        "days_since_sell": days_since,
        "bb_safe": days_since > 30,
        "message": f"Ostatnia sprzedaż {days_since} dni temu. B&B safe: {days_since > 30}."
    }

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "check_holding",
            "description": "Sprawdza, czy mamy daną akcję w portfolio i na jakim koncie.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "Ticker akcji, np. AAPL"}
                },
                "required": ["ticker"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "check_bb_status",
            "description": "Sprawdza, kiedy ostatni raz sprzedaliśmy daną akcję na koncie GIA (Bed and Breakfast rule).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string", "description": "Ticker akcji, np. AAPL"}
                },
                "required": ["ticker"]
            }
        }
    }
]
