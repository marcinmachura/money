from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from typing import Literal

class BrokerTransaction(BaseModel):
    model_config = ConfigDict(strict=True)

    timestamp: datetime
    broker: str
    account_type: str = "GIA"
    action: Literal['BUY', 'SELL', 'TRANSFER_OUT']
    ticker: str
    isin: str
    quantity: float
    total_amount: float
    currency: str
    contract_multiplier: float = 1.0
    total_amount_gbp: float | None = None
    realized_pnl: float | None = None
    external_id: str | None = None

class PortfolioPosition(BaseModel):
    model_config = ConfigDict(strict=True)

    ticker: str
    isin: str
    title: str
    broker: str = "Unknown"
    account_type: str = "GIA"
    quantity: float
    total_invested: float
    currency: str
    contract_multiplier: float = 1.0
    current_price: float | None = None
    current_value: float | None = None
    total_invested_gbp: float | None = None
