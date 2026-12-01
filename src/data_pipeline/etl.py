import pandas as pd
import glob
import os
import re
from pathlib import Path
from .models import BrokerTransaction, PortfolioPosition
from .parsers import parse_freetrade_csv, parse_trading212_csv, parse_manual_dat, parse_ii_csv, parse_saxo_snapshot_csv, parse_hsbc_snapshot_tsv
from pydantic import BaseModel, ConfigDict

from typing import Tuple


class ETLResult(BaseModel):
    model_config = ConfigDict(strict=True)

    positions: list[PortfolioPosition]
    transactions: list[BrokerTransaction]


def build_portfolio_snapshot(transactions: list[BrokerTransaction]) -> Tuple[list[PortfolioPosition], list[BrokerTransaction]]:
    positions = {} # Key: (ISIN, broker, account_type)
    
    for t in transactions:
        key = (t.isin, t.broker, t.account_type)
        if key not in positions:
            positions[key] = {
                'isin': t.isin,
                'ticker': t.ticker,
                'broker': t.broker,
                'account_type': t.account_type,
                'quantity': 0.0,
                'total_invested': 0.0, # Net investment
                'currency': t.currency,
                'contract_multiplier': t.contract_multiplier,
                'total_invested_gbp': 0.0,
                'has_explicit_gbp': False
            }
        
        pos = positions[key]
        if t.action == 'BUY':
            pos['quantity'] += t.quantity
            pos['total_invested'] += t.total_amount
            if t.total_amount_gbp is not None:
                pos['total_invested_gbp'] += t.total_amount_gbp
                pos['has_explicit_gbp'] = True
        elif t.action in ['SELL', 'TRANSFER_OUT']:
            pos['quantity'] -= t.quantity
            pos['total_invested'] -= t.total_amount
            if t.total_amount_gbp is not None:
                pos['total_invested_gbp'] -= t.total_amount_gbp
                pos['has_explicit_gbp'] = True
            
    active_positions = []
    for p in positions.values():
        val = p['quantity']
        is_cfd = (p['account_type'].upper() == 'CFD')
        
        if is_cfd and abs(val) > 0.0001:
            include_pos = True
        elif not is_cfd and val > 0.0001:
            include_pos = True
        else:
            include_pos = False
            
        if include_pos:
            active_positions.append(
                PortfolioPosition(
                    ticker=p['ticker'],
                    isin=p['isin'],
                    title=p['ticker'],
                    broker=p['broker'],
                    account_type=p['account_type'],
                    quantity=p['quantity'],
                    total_invested=abs(p['total_invested']),
                    currency=p['currency'],
                    contract_multiplier=p['contract_multiplier'],
                    total_invested_gbp=abs(p['total_invested_gbp']) if p['has_explicit_gbp'] else None
                )
            )
    
    # Do sortowania bierzemy wartość bezwzględną z ilości zainwestowanej dla shortów
    active_positions.sort(key=lambda x: abs(x.total_invested), reverse=True)
    
    return active_positions, transactions


class PortfolioETL:
    def __init__(self, data_dir: str = 'portfolio') -> None:
        self.data_dir = Path(data_dir)

    def load(self) -> ETLResult:
        transactions = self.load_transactions()
        positions, all_transactions = build_portfolio_snapshot(transactions)
        return ETLResult(positions=positions, transactions=all_transactions)

    def load_transactions(self) -> list[BrokerTransaction]:
        all_transactions: list[BrokerTransaction] = []

        if not self.data_dir.exists():
            return []

        for entry in os.scandir(self.data_dir):
            if not entry.is_dir():
                continue

            folder_name = entry.name
            if '_' not in folder_name:
                continue

            broker_name, account_type = folder_name.split('_', 1)
            account_type = account_type.strip().upper()
            all_transactions.extend(self._load_transactions_from_folder(entry.path, broker_name.strip(), account_type))

        return self._deduplicate_transactions(all_transactions)

    def _load_transactions_from_folder(self, folder_path: str, broker_name: str, account_type: str) -> list[BrokerTransaction]:
        folder_transactions: list[BrokerTransaction] = []
        folder_name = os.path.basename(folder_path)

        for file_path in glob.glob(os.path.join(folder_path, '*.*')):
            if os.path.getsize(file_path) == 0:
                continue

            fname = os.path.basename(file_path)
            ext = os.path.splitext(file_path)[1].lower()

            try:
                if broker_name.lower() in ['212', 'trading212'] and ext == '.csv':
                    print(f"  [ETL] Detected Trading 212 CSV: {folder_name}/{fname}")
                    folder_transactions.extend(parse_trading212_csv(file_path, broker_name, account_type))
                elif broker_name.lower() == 'freetrade' and ext == '.csv':
                    print(f"  [ETL] Detected Freetrade CSV: {folder_name}/{fname}")
                    folder_transactions.extend(parse_freetrade_csv(file_path, broker_name, account_type))
                elif broker_name.lower() == 'ii' and ext == '.csv':
                    if 'snapshot' not in fname.lower():
                        print(f"  [ETL] Detected II CSV: {folder_name}/{fname}")
                        folder_transactions.extend(parse_ii_csv(file_path, broker_name, account_type))
                    else:
                        print(f"  [ETL] Detected II Snapshot CSV: {folder_name}/{fname} - (Will cross-validate later)")
                elif broker_name.lower() == 'saxo' and ext == '.csv':
                    print(f"  [ETL] Detected SAXO Snapshot CSV: {folder_name}/{fname}")
                    folder_transactions.extend(parse_saxo_snapshot_csv(file_path, broker_name, account_type))
                elif broker_name.lower() == 'hsbc' and ext == '.tsv':
                    print(f"  [ETL] Detected HSBC Snapshot TSV: {folder_name}/{fname}")
                    folder_transactions.extend(parse_hsbc_snapshot_tsv(file_path, broker_name, account_type))
                elif ext == '.dat':
                    print(f"  [ETL] Detected Manual DAT: {folder_name}/{fname}")
                    folder_transactions.extend(parse_manual_dat(file_path, mapped_broker=broker_name, mapped_account_type=account_type))
            except Exception as error:
                print(f"  [ETL] Error parsing {folder_name}/{fname}: {error}")

        return folder_transactions

    def _deduplicate_transactions(self, transactions: list[BrokerTransaction]) -> list[BrokerTransaction]:
        unique_transactions: list[BrokerTransaction] = []
        seen_212 = set()

        for transaction in transactions:
            if transaction.broker.lower() in ['212', 'trading212']:
                external_id = getattr(transaction, 'external_id', None)
                if external_id:
                    signature = ('id', transaction.account_type, external_id)
                else:
                    signature = (
                        transaction.timestamp,
                        transaction.action,
                        transaction.ticker,
                        transaction.quantity,
                        transaction.total_amount,
                        transaction.currency,
                    )
                if signature in seen_212:
                    continue
                seen_212.add(signature)
            unique_transactions.append(transaction)

        return unique_transactions


def run_etl(data_dir: str = 'portfolio') -> Tuple[list[PortfolioPosition], list[BrokerTransaction]]:
    result = PortfolioETL(data_dir).load()
    return result.positions, result.transactions

