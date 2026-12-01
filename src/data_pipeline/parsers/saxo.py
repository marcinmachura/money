import csv
import pandas as pd

from src.data_pipeline.models import BrokerTransaction


def _to_float(value) -> float | None:
    if pd.isna(value):
        return None
    text = str(value).replace(',', '').strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _clean_currency(value: object) -> str:
    if pd.isna(value):
        return 'GBP'
    return str(value).strip().upper()


def _clean_ticker(symbol_value: object, instrument_value: object) -> str:
    symbol = '' if pd.isna(symbol_value) else str(symbol_value).strip()
    if ':' in symbol:
        symbol = symbol.split(':', 1)[1]
    if symbol:
        return symbol.upper()

    instrument = '' if pd.isna(instrument_value) else str(instrument_value).strip()
    return instrument.upper()


def parse_saxo_snapshot_csv(file_path: str, mapped_broker: str, mapped_account_type: str) -> list[BrokerTransaction]:
    transactions: list[BrokerTransaction] = []
    with open(file_path, 'r', encoding='utf-8', newline='') as handle:
        reader = csv.reader(handle)
        try:
            raw_header = next(reader)
        except StopIteration:
            return []

        header = [str(column).replace('\ufeff', '').replace('\u200b', '').strip() for column in raw_header]
        width = len(header)

        for raw_row in reader:
            if not raw_row:
                continue

            if len(raw_row) < width:
                raw_row = raw_row + [''] * (width - len(raw_row))
            elif len(raw_row) > width:
                raw_row = raw_row[:width]

            row = dict(zip(header, raw_row))

            status = '' if pd.isna(row.get('Status')) else str(row.get('Status')).strip().lower()
            quantity = _to_float(row.get('Quantity'))
            isin = '' if pd.isna(row.get('ISIN')) else str(row.get('ISIN')).strip().upper()

            if status != 'open' or quantity is None or quantity <= 0 or not isin:
                continue

            open_price = _to_float(row.get('Open price'))
            if open_price is None:
                continue

            timestamp = pd.to_datetime(row.get('Open Time'), errors='coerce')
            if pd.isna(timestamp):
                timestamp = pd.to_datetime(row.get('Value date'), errors='coerce')
            if pd.isna(timestamp):
                timestamp = pd.to_datetime(row.get('Last update'), errors='coerce')
            if pd.isna(timestamp):
                continue

            currency = _clean_currency(row.get('Currency'))
            total_amount = abs(quantity * open_price)
            total_amount_gbp = _to_float(row.get('Original value (GBP)'))
            ticker = _clean_ticker(row.get('Symbol'), row.get('Instrument'))

            transactions.append(
                BrokerTransaction(
                    timestamp=timestamp.to_pydatetime() if hasattr(timestamp, 'to_pydatetime') else timestamp,
                    broker=mapped_broker,
                    account_type=mapped_account_type,
                    action='BUY',  # type: ignore[arg-type]
                    ticker=ticker,
                    isin=isin,
                    quantity=quantity,
                    total_amount=total_amount,
                    currency=currency,
                    total_amount_gbp=total_amount_gbp,
                )
            )

    return transactions