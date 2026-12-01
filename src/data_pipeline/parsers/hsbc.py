import csv
from pathlib import Path

import pandas as pd

from src.data_pipeline.models import BrokerTransaction


def _to_float(value: object) -> float | None:
    if pd.isna(value):
        return None

    text = str(value).replace('\ufeff', '').replace('\u200b', '').strip()
    if not text:
        return None

    cleaned = text.replace('£', '').replace(',', '').replace('*', '').strip()
    if not cleaned:
        return None

    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_hsbc_snapshot_tsv(file_path: str, mapped_broker: str, mapped_account_type: str) -> list[BrokerTransaction]:
    snapshot_timestamp = pd.to_datetime(Path(file_path).stem, errors='coerce')
    if pd.isna(snapshot_timestamp):
        return []

    transactions: list[BrokerTransaction] = []

    with open(file_path, 'r', encoding='utf-8', errors='ignore', newline='') as handle:
        reader = csv.reader(handle, delimiter='\t')

        for raw_row in reader:
            if not raw_row:
                continue

            row = [str(value).replace('\ufeff', '').replace('\u200b', '').strip() for value in raw_row]
            if not any(row):
                continue

            if len(row) < 6:
                row = row + [''] * (6 - len(row))

            instrument_name = row[0]
            ticker = row[2].upper()
            quantity = _to_float(row[3])
            price = _to_float(row[4])
            total_amount = _to_float(row[5])

            if not instrument_name or not ticker or quantity is None or quantity <= 0:
                continue

            if total_amount is None:
                if price is None:
                    continue
                total_amount = quantity * price

            transactions.append(
                BrokerTransaction(
                    timestamp=snapshot_timestamp.to_pydatetime(),
                    broker=mapped_broker,
                    account_type=mapped_account_type,
                    action='BUY',  # type: ignore[arg-type]
                    ticker=ticker,
                    isin=ticker,
                    quantity=quantity,
                    total_amount=abs(total_amount),
                    currency='GBP',
                    external_id=f"hsbc-snapshot:{snapshot_timestamp.date().isoformat()}:{mapped_account_type}:{ticker}",
                )
            )

    return transactions