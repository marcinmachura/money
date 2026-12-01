from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from src.data_pipeline.enrichment import fetch_current_prices
from src.data_pipeline.etl import PortfolioETL


def _models_to_frame(items: list[object]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for item in items:
        if hasattr(item, "model_dump"):
            rows.append(item.model_dump())
        else:
            rows.append(dict(item))
    return pd.DataFrame(rows)


def export_tables(
    data_dir: str,
    transactions_out: str,
    snapshot_out: str,
    cache_file: str | None,
    enrich_snapshot: bool,
) -> tuple[Path, Path, int, int]:
    etl = PortfolioETL(data_dir)
    result = etl.load()

    positions = result.positions
    if enrich_snapshot:
        positions = fetch_current_prices(positions, cache_file=cache_file)

    transactions_df = _models_to_frame(result.transactions)
    snapshot_df = _models_to_frame(positions)

    transactions_path = Path(transactions_out)
    snapshot_path = Path(snapshot_out)
    transactions_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)

    transactions_df.to_parquet(transactions_path, index=False)
    snapshot_df.to_parquet(snapshot_path, index=False)

    return transactions_path, snapshot_path, len(transactions_df), len(snapshot_df)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Eksportuje wszystkie transakcje i finalny snapshot portfela do tabel Parquet."
    )
    parser.add_argument("--data", default="portfolio", help="Katalog z danymi wejściowymi portfela")
    parser.add_argument(
        "--transactions-out",
        default="private/output/all_transactions.parquet",
        help="Ścieżka wyjściowa dla tabeli wszystkich transakcji",
    )
    parser.add_argument(
        "--snapshot-out",
        default="private/output/final_portfolio_snapshot.parquet",
        help="Ścieżka wyjściowa dla finalnego snapshotu portfela",
    )
    parser.add_argument(
        "--cache",
        default="cache.json",
        help="Plik cache używany przy opcjonalnym wzbogaceniu snapshotu o bieżące ceny",
    )
    parser.add_argument(
        "--no-enrich",
        action="store_true",
        help="Nie pobieraj bieżących cen; eksportuj wyłącznie snapshot z ETL",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    transactions_path, snapshot_path, transaction_count, snapshot_count = export_tables(
        data_dir=args.data,
        transactions_out=args.transactions_out,
        snapshot_out=args.snapshot_out,
        cache_file=args.cache,
        enrich_snapshot=not args.no_enrich,
    )

    print(f"Saved {transaction_count} transactions to {transactions_path}")
    print(f"Saved {snapshot_count} portfolio positions to {snapshot_path}")


if __name__ == "__main__":
    main()