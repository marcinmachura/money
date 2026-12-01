from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pandas as pd
import yaml

from src.data_pipeline.etl import PortfolioETL
from src.data_pipeline.models import BrokerTransaction


GBP_PENNY = Decimal("0.01")
DEFAULT_FX_RATES = {
    "USD": Decimal("0.75"),
    "EUR": Decimal("0.85"),
}


def money(value: Decimal) -> str:
    return f"GBP {value.quantize(GBP_PENNY, rounding=ROUND_HALF_UP):,.2f}"


@dataclass(slots=True)
class TaxTrade:
    timestamp: datetime
    broker: str
    account_type: str
    ticker: str
    isin: str
    currency: str
    action: str
    quantity: Decimal
    total_gbp: Decimal
    matched_quantity: Decimal = Decimal("0")

    @property
    def unit_cost_gbp(self) -> Decimal:
        if self.quantity == 0:
            return Decimal("0")
        return self.total_gbp / self.quantity

    @property
    def remaining_quantity(self) -> Decimal:
        return self.quantity - self.matched_quantity


@dataclass(slots=True)
class DisposalResult:
    timestamp: datetime
    broker: str
    ticker: str
    isin: str
    quantity: Decimal
    proceeds_gbp: Decimal
    cost_basis_gbp: Decimal
    gain_gbp: Decimal
    same_day_quantity: Decimal
    bed_breakfast_quantity: Decimal


@dataclass(slots=True)
class Section104Pool:
    quantity: Decimal = Decimal("0")
    cost_gbp: Decimal = Decimal("0")


@dataclass(slots=True)
class SplitEvent:
    effective_timestamp: datetime
    asset_key: str
    ratio: Decimal
    source: str = "broker"
    note: str | None = None


@dataclass(slots=True)
class DisposalCrossValidation:
    timestamp: datetime
    broker: str
    ticker: str
    quantity: Decimal
    broker_result_gbp: Decimal
    calculated_gain_gbp: Decimal


@dataclass(slots=True)
class BedAndBreakfastLeg:
    buy_timestamp: datetime
    buy_broker: str
    quantity: Decimal
    cost_gbp: Decimal


@dataclass(slots=True)
class BedAndBreakfastCase:
    sell_timestamp: datetime
    sell_broker: str
    ticker: str
    quantity: Decimal
    matched_quantity: Decimal
    matched_cost_gbp: Decimal
    section104_reference_cost_gbp: Decimal
    gain_impact_gbp: Decimal
    legs: list[BedAndBreakfastLeg]


class HistoricalFxConverter:
    def __init__(self, cache_path: str | None = None) -> None:
        self.cache_path = cache_path
        self._rate_cache = self._load_rate_cache()

    def to_gbp(self, amount: float | Decimal, currency: str, trade_time: datetime) -> Decimal:
        decimal_amount = Decimal(str(amount))
        currency_code = currency.upper()

        if currency_code == "GBP":
            return decimal_amount
        if currency_code == "GBX":
            return decimal_amount / Decimal("100")

        rate = self._get_rate(currency_code, trade_time)
        return decimal_amount * rate

    def _get_rate(self, currency: str, trade_time: datetime) -> Decimal:
        cache_key = self._build_cache_key(currency, trade_time)
        if cache_key in self._rate_cache:
            return Decimal(str(self._rate_cache[cache_key]))

        fallback_rate = DEFAULT_FX_RATES.get(currency, Decimal("1"))
        self._rate_cache[cache_key] = float(fallback_rate)
        return fallback_rate

    def save_cache(self) -> None:
        if not self.cache_path:
            return

        try:
            with open(self.cache_path, "w", encoding="utf-8") as handle:
                json.dump(self._rate_cache, handle, indent=2, sort_keys=True)
        except Exception:
            pass

    def _build_cache_key(self, currency: str, trade_time: datetime) -> str:
        timestamp = pd.Timestamp(trade_time)
        if timestamp.tzinfo is None:
            timestamp = timestamp.tz_localize("UTC")
        else:
            timestamp = timestamp.tz_convert("UTC")
        return f"fx:{currency}:{timestamp.date().isoformat()}"

    def _load_rate_cache(self) -> dict[str, float]:
        if not self.cache_path or not os.path.exists(self.cache_path):
            return {}

        try:
            with open(self.cache_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            return {}

        if not isinstance(payload, dict):
            return {}

        rate_cache: dict[str, float] = {}
        for key, value in payload.items():
            if isinstance(key, str) and key.startswith("fx:"):
                try:
                    rate_cache[key] = float(value)
                except (TypeError, ValueError):
                    continue
        return rate_cache


class CapitalGainsCalculator:
    def __init__(self, data_dir: str, tax_year_start_year: int, cache_path: str | None = None) -> None:
        self.data_dir = data_dir
        self.project_root = Path(__file__).resolve().parent
        self.tax_year_start = datetime(tax_year_start_year, 4, 6, tzinfo=timezone.utc)
        self.tax_year_end = datetime(tax_year_start_year + 1, 4, 5, 23, 59, 59, tzinfo=timezone.utc)
        self.fx = HistoricalFxConverter(cache_path=cache_path)
        self.snapshot_only_cfd_brokers = self._find_snapshot_only_cfd_brokers()
        self.split_events = self._load_split_events()
        self.bed_and_breakfast_cases: list[BedAndBreakfastCase] = []

    def run(self) -> tuple[list[DisposalResult], list[str], list[DisposalCrossValidation]]:
        self.bed_and_breakfast_cases = []
        raw_transactions = self._deduplicate_transactions(PortfolioETL(self.data_dir).load_transactions())
        raw_transactions = self._canonicalize_transaction_assets(raw_transactions)
        trades, warnings = self._build_tax_trades(raw_transactions)
        disposals = self._calculate_disposals(trades, warnings)
        validations = self._build_cross_validations(disposals, raw_transactions, warnings)
        self.fx.save_cache()
        return disposals, warnings, validations

    def _deduplicate_transactions(self, transactions: list[BrokerTransaction]) -> list[BrokerTransaction]:
        unique_transactions: list[BrokerTransaction] = []
        seen: set[tuple[object, ...]] = set()

        for transaction in transactions:
            external_id = getattr(transaction, "external_id", None)
            if transaction.broker.lower() in {"212", "trading212"} and external_id:
                signature = (
                    transaction.broker,
                    transaction.account_type,
                    external_id,
                )
            else:
                signature = (
                    self._normalize_timestamp(transaction.timestamp),
                    transaction.broker,
                    transaction.account_type,
                    transaction.action,
                    transaction.ticker,
                    transaction.isin,
                    round(float(transaction.quantity), 12),
                    round(float(transaction.total_amount), 8),
                    transaction.currency,
                    None if transaction.total_amount_gbp is None else round(float(transaction.total_amount_gbp), 8),
                )
            if signature in seen:
                continue
            seen.add(signature)
            unique_transactions.append(transaction)

        return unique_transactions

    def _canonicalize_transaction_assets(self, transactions: list[BrokerTransaction]) -> list[BrokerTransaction]:
        ticker_to_isin: dict[str, str] = {}
        conflicting_tickers: set[str] = set()

        for transaction in transactions:
            ticker = str(transaction.ticker).strip().upper()
            isin = str(transaction.isin).strip().upper()
            if not ticker or not self._looks_like_isin(isin):
                continue
            known_isin = ticker_to_isin.get(ticker)
            if known_isin is None:
                ticker_to_isin[ticker] = isin
            elif known_isin != isin:
                conflicting_tickers.add(ticker)

        for ticker in conflicting_tickers:
            ticker_to_isin.pop(ticker, None)

        canonicalized: list[BrokerTransaction] = []
        for transaction in transactions:
            ticker = str(transaction.ticker).strip().upper()
            isin = str(transaction.isin).strip().upper()
            if not self._looks_like_isin(isin) and ticker in ticker_to_isin:
                canonicalized.append(transaction.model_copy(update={"isin": ticker_to_isin[ticker]}))
            else:
                canonicalized.append(transaction)

        return canonicalized

    def _looks_like_isin(self, value: str) -> bool:
        return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", value))

    def _find_snapshot_only_cfd_brokers(self) -> set[str]:
        snapshot_brokers: set[str] = set()
        if not os.path.isdir(self.data_dir):
            return snapshot_brokers

        for entry in os.scandir(self.data_dir):
            if not entry.is_dir() or "_" not in entry.name:
                continue

            broker_name, account_type = entry.name.split("_", 1)
            if account_type.strip().upper() != "CFD":
                continue

            files = [child.name for child in os.scandir(entry.path) if child.is_file()]
            if files and all(name.lower().endswith(".dat") for name in files):
                snapshot_brokers.add(broker_name.strip())

        return snapshot_brokers

    def _build_tax_trades(self, transactions: list[BrokerTransaction]) -> tuple[list[TaxTrade], list[str]]:
        warnings: list[str] = []
        trades: list[TaxTrade] = []

        for transaction in transactions:
            if transaction.account_type.upper() not in {"GIA", "CFD"}:
                continue
            if transaction.action not in {"BUY", "SELL"}:
                continue
            if transaction.account_type.upper() == "CFD" and transaction.broker in self.snapshot_only_cfd_brokers:
                continue
            if pd.isna(transaction.timestamp):
                warnings.append(
                    f"Pominięto transakcję {transaction.broker} {transaction.action} {transaction.ticker}: brak poprawnej daty transakcji."
                )
                continue

            normalized_timestamp = self._normalize_timestamp(transaction.timestamp)
            total_gbp = self._resolve_total_gbp(transaction)
            ticker = transaction.ticker.strip().upper()
            isin = transaction.isin.strip().upper()
            trades.append(
                TaxTrade(
                    timestamp=normalized_timestamp,
                    broker=transaction.broker,
                    account_type=transaction.account_type.upper(),
                    ticker=ticker,
                    isin=isin,
                    currency=transaction.currency.upper(),
                    action=transaction.action,
                    quantity=self._normalize_quantity_for_splits(
                        quantity=Decimal(str(abs(transaction.quantity))),
                        isin=isin,
                        ticker=ticker,
                        timestamp=normalized_timestamp,
                    ),
                    total_gbp=total_gbp,
                )
            )

        if self.snapshot_only_cfd_brokers:
            broker_list = ", ".join(sorted(self.snapshot_only_cfd_brokers))
            warnings.append(
                f"Pominięto brokerów CFD z danymi snapshot-only (.dat), bo nie zawierają historii realizacji: {broker_list}."
            )

        trades.sort(key=lambda trade: trade.timestamp)
        return trades, warnings

    def _resolve_total_gbp(self, transaction: BrokerTransaction) -> Decimal:
        if transaction.total_amount_gbp is not None:
            return Decimal(str(abs(transaction.total_amount_gbp)))

        return self.fx.to_gbp(transaction.total_amount, transaction.currency, transaction.timestamp)

    def _normalize_timestamp(self, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None:
            return timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc)

    def _asset_key(self, trade: TaxTrade) -> str:
        if trade.isin and trade.isin != "NAN":
            return trade.isin
        return trade.ticker

    def _normalize_quantity_for_splits(
        self,
        quantity: Decimal,
        isin: str,
        ticker: str,
        timestamp: datetime,
    ) -> Decimal:
        asset_candidates = []
        if isin and isin != "NAN":
            asset_candidates.append(isin)
        asset_candidates.append(ticker)

        multiplier = Decimal("1")
        for event in self.split_events:
            if event.asset_key not in asset_candidates:
                continue
            if timestamp < event.effective_timestamp:
                multiplier *= event.ratio

        return quantity * multiplier

    def _load_split_events(self) -> list[SplitEvent]:
        events: list[SplitEvent] = []
        seen: set[tuple[str, str, str]] = set()

        for event in self._load_manual_split_events():
            signature = (
                event.asset_key,
                event.effective_timestamp.date().isoformat(),
                f"{float(event.ratio):.12f}",
            )
            if signature in seen:
                continue
            seen.add(signature)
            events.append(event)

        if not os.path.isdir(self.data_dir):
            return events

        for entry in os.scandir(self.data_dir):
            if not entry.is_dir() or "_" not in entry.name:
                continue

            broker_name, _ = entry.name.split("_", 1)
            if broker_name.strip().lower() not in {"212", "trading212"}:
                continue

            for child in os.scandir(entry.path):
                if not child.is_file() or not child.name.lower().endswith(".csv"):
                    continue
                for event in self._load_split_events_from_csv(child.path):
                    signature = (
                        event.asset_key,
                        event.effective_timestamp.date().isoformat(),
                        f"{float(event.ratio):.12f}",
                    )
                    if signature in seen:
                        continue
                    seen.add(signature)
                    events.append(event)

        events.sort(key=lambda event: event.effective_timestamp)
        return events

    def _load_manual_split_events(self) -> list[SplitEvent]:
        config_path = self.project_root / "config" / "corporate_actions.yml"
        if not config_path.exists():
            return []

        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                payload = yaml.safe_load(handle) or {}
        except Exception:
            return []

        manual_splits = payload.get("manual_splits", {})
        if not isinstance(manual_splits, dict):
            return []

        events: list[SplitEvent] = []
        for asset_key, entries in manual_splits.items():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                effective_date = entry.get("effective_date")
                ratio = entry.get("ratio")
                if not effective_date or ratio in (None, 0):
                    continue
                try:
                    timestamp = pd.to_datetime(effective_date, utc=True).to_pydatetime()
                    ratio_decimal = Decimal(str(ratio))
                except Exception:
                    continue
                events.append(
                    SplitEvent(
                        effective_timestamp=timestamp,
                        asset_key=str(asset_key).strip().upper(),
                        ratio=ratio_decimal,
                        source="manual",
                        note=None if entry.get("note") is None else str(entry.get("note")),
                    )
                )
        return events

    def _load_split_events_from_csv(self, file_path: str) -> list[SplitEvent]:
        try:
            df = pd.read_csv(file_path)
        except Exception:
            return []

        df.columns = [str(column).replace("\ufeff", "").replace("\u200b", "").strip() for column in df.columns]
        if "Action" not in df.columns or "Time" not in df.columns:
            return []

        split_rows = df[df["Action"].astype(str).str.lower().isin({"stock split open", "stock split close"})]
        if split_rows.empty:
            return []

        grouped: dict[tuple[str, str, str], dict[str, Decimal]] = {}
        for _, row in split_rows.iterrows():
            timestamp = pd.to_datetime(row.get("Time"), errors="coerce")
            if pd.isna(timestamp):
                continue
            normalized_timestamp = self._normalize_timestamp(timestamp.to_pydatetime())
            isin = str(row.get("ISIN", "")).strip().upper()
            ticker = str(row.get("Ticker", "")).strip().upper()
            key = (normalized_timestamp.isoformat(), isin, ticker)
            if key not in grouped:
                grouped[key] = {"open": Decimal("0"), "close": Decimal("0")}

            quantity_raw = row.get("No. of shares", 0)
            try:
                quantity = Decimal(str(abs(float(quantity_raw))))
            except (TypeError, ValueError):
                continue

            action = str(row.get("Action", "")).strip().lower()
            if action == "stock split open":
                grouped[key]["open"] += quantity
            elif action == "stock split close":
                grouped[key]["close"] += quantity

        events: list[SplitEvent] = []
        for (timestamp_str, isin, ticker), quantities in grouped.items():
            open_qty = quantities["open"]
            close_qty = quantities["close"]
            if open_qty <= 0 or close_qty <= 0:
                continue
            ratio = open_qty / close_qty
            asset_key = isin if isin and isin != "NAN" else ticker
            events.append(
                SplitEvent(
                    effective_timestamp=datetime.fromisoformat(timestamp_str),
                    asset_key=asset_key,
                    ratio=ratio,
                    source="broker",
                )
            )

        return events

    def _calculate_disposals(self, trades: list[TaxTrade], warnings: list[str]) -> list[DisposalResult]:
        grouped: dict[str, dict[str, list[TaxTrade]]] = defaultdict(lambda: {"BUY": [], "SELL": []})
        for trade in trades:
            grouped[self._asset_key(trade)][trade.action].append(trade)

        results: list[DisposalResult] = []

        for asset_trades in grouped.values():
            buys = sorted(asset_trades["BUY"], key=lambda trade: trade.timestamp)
            sells = sorted(asset_trades["SELL"], key=lambda trade: trade.timestamp)
            pool = Section104Pool()
            pool_index = 0

            for sell in sells:
                while pool_index < len(buys) and buys[pool_index].timestamp < sell.timestamp:
                    buy_for_pool = buys[pool_index]
                    if buy_for_pool.remaining_quantity > 0:
                        pool.quantity += buy_for_pool.remaining_quantity
                        pool.cost_gbp += buy_for_pool.remaining_quantity * buy_for_pool.unit_cost_gbp
                        buy_for_pool.matched_quantity = buy_for_pool.quantity
                    pool_index += 1

                same_day_quantity, same_day_cost = self._match_same_day(sell, buys, pool)
                bed_breakfast_quantity, bed_breakfast_cost, bed_breakfast_legs, section104_reference_cost = self._match_bed_and_breakfast(sell, buys, pool)

                if bed_breakfast_quantity > 0:
                    self.bed_and_breakfast_cases.append(
                        BedAndBreakfastCase(
                            sell_timestamp=sell.timestamp,
                            sell_broker=sell.broker,
                            ticker=sell.ticker,
                            quantity=sell.quantity,
                            matched_quantity=bed_breakfast_quantity,
                            matched_cost_gbp=bed_breakfast_cost,
                            section104_reference_cost_gbp=section104_reference_cost,
                            gain_impact_gbp=bed_breakfast_cost - section104_reference_cost,
                            legs=bed_breakfast_legs,
                        )
                    )

                remaining_quantity = sell.remaining_quantity
                section_104_cost = Decimal("0")
                if remaining_quantity > 0:
                    if pool.quantity <= 0:
                        warnings.append(
                            f"Pominięto SELL {sell.ticker} z {sell.timestamp:%Y-%m-%d} [{sell.broker} {sell.account_type}]: brak wystarczającej puli Section 104. To zwykle oznacza brak historii wejścia albo split/corporate action poza danymi brokera."
                        )
                        continue
                    average_cost = pool.cost_gbp / pool.quantity
                    section_104_cost = remaining_quantity * average_cost
                    pool.quantity -= remaining_quantity
                    pool.cost_gbp -= section_104_cost
                    sell.matched_quantity += remaining_quantity

                if self.tax_year_start <= sell.timestamp <= self.tax_year_end:
                    total_cost = same_day_cost + bed_breakfast_cost + section_104_cost
                    results.append(
                        DisposalResult(
                            timestamp=sell.timestamp,
                            broker=sell.broker,
                            ticker=sell.ticker,
                            isin=sell.isin,
                            quantity=sell.quantity,
                            proceeds_gbp=sell.total_gbp,
                            cost_basis_gbp=total_cost,
                            gain_gbp=sell.total_gbp - total_cost,
                            same_day_quantity=same_day_quantity,
                            bed_breakfast_quantity=bed_breakfast_quantity,
                        )
                    )

        results.sort(key=lambda result: result.timestamp)
        return results

    def _build_cross_validations(
        self,
        disposals: list[DisposalResult],
        raw_transactions: list[BrokerTransaction],
        warnings: list[str],
    ) -> list[DisposalCrossValidation]:
        validations: list[DisposalCrossValidation] = []
        disposal_map: dict[tuple[str, str, str, str], DisposalResult] = {}

        for disposal in disposals:
            signature = (
                disposal.broker.lower(),
                disposal.ticker,
                disposal.timestamp.isoformat(),
                f"{float(disposal.quantity):.10f}",
            )
            disposal_map[signature] = disposal

        for transaction in raw_transactions:
            if transaction.broker.lower() not in {"212", "trading212"}:
                continue
            if transaction.action != "SELL" or transaction.realized_pnl is None:
                continue
            if transaction.account_type.upper() not in {"GIA", "CFD"}:
                continue
            if pd.isna(transaction.timestamp):
                continue

            timestamp = self._normalize_timestamp(transaction.timestamp)
            signature = (
                transaction.broker.lower(),
                str(transaction.ticker).strip().upper(),
                timestamp.isoformat(),
                f"{abs(float(transaction.quantity)):.10f}",
            )
            disposal = disposal_map.get(signature)
            if disposal is None:
                continue

            broker_result_gbp = self.fx.to_gbp(transaction.realized_pnl, transaction.currency, transaction.timestamp)
            validations.append(
                DisposalCrossValidation(
                    timestamp=disposal.timestamp,
                    broker=disposal.broker,
                    ticker=disposal.ticker,
                    quantity=disposal.quantity,
                    broker_result_gbp=broker_result_gbp,
                    calculated_gain_gbp=disposal.gain_gbp,
                )
            )

            diff = abs(disposal.gain_gbp - broker_result_gbp)
            threshold = max(Decimal("50"), abs(broker_result_gbp) * Decimal("0.15"))
            if diff > threshold:
                warnings.append(
                    f"Cross-validation mismatch dla {disposal.ticker} {disposal.timestamp:%Y-%m-%d} [{disposal.broker}]: CGT={money(disposal.gain_gbp)} vs 212 Result={money(broker_result_gbp)}. Sprawdź split lub dane wejścia."
                )

        return validations

    def _match_same_day(
        self,
        sell: TaxTrade,
        buys: list[TaxTrade],
        pool: Section104Pool,
    ) -> tuple[Decimal, Decimal]:
        matched_quantity = Decimal("0")
        matched_cost = Decimal("0")

        for buy in buys:
            if buy.timestamp.date() != sell.timestamp.date():
                continue
            if buy.remaining_quantity <= 0 or sell.remaining_quantity <= 0:
                continue

            quantity = min(buy.remaining_quantity, sell.remaining_quantity)
            if quantity <= 0:
                continue

            matched_quantity += quantity
            matched_cost += quantity * buy.unit_cost_gbp
            buy.matched_quantity += quantity
            sell.matched_quantity += quantity

            if buy.timestamp < sell.timestamp:
                pool.quantity -= quantity
                pool.cost_gbp -= quantity * buy.unit_cost_gbp

        return matched_quantity, matched_cost

    def _match_bed_and_breakfast(
        self,
        sell: TaxTrade,
        buys: list[TaxTrade],
        pool: Section104Pool,
    ) -> tuple[Decimal, Decimal, list[BedAndBreakfastLeg], Decimal]:
        matched_quantity = Decimal("0")
        matched_cost = Decimal("0")
        matched_legs: list[BedAndBreakfastLeg] = []
        window_end = sell.timestamp + timedelta(days=30)
        section104_reference_cost = Decimal("0")

        if pool.quantity > 0:
            avg_cost = pool.cost_gbp / pool.quantity
        else:
            avg_cost = Decimal("0")

        for buy in buys:
            if not (sell.timestamp.date() < buy.timestamp.date() <= window_end.date()):
                continue
            if buy.remaining_quantity <= 0 or sell.remaining_quantity <= 0:
                continue

            quantity = min(buy.remaining_quantity, sell.remaining_quantity)
            if quantity <= 0:
                continue

            matched_quantity += quantity
            leg_cost = quantity * buy.unit_cost_gbp
            matched_cost += leg_cost
            section104_reference_cost += quantity * avg_cost
            buy.matched_quantity += quantity
            sell.matched_quantity += quantity
            matched_legs.append(
                BedAndBreakfastLeg(
                    buy_timestamp=buy.timestamp,
                    buy_broker=buy.broker,
                    quantity=quantity,
                    cost_gbp=leg_cost,
                )
            )

        return matched_quantity, matched_cost, matched_legs, section104_reference_cost


def print_report(
    start_year: int,
    disposals: list[DisposalResult],
    warnings: list[str],
    validations: list[DisposalCrossValidation],
    split_events: list[SplitEvent],
    bed_and_breakfast_cases: list[BedAndBreakfastCase],
) -> None:
    print(f"UK Capital Gains for tax year {start_year}/{str(start_year + 1)[-2:]}")
    print(f"Period: {start_year}-04-06 to {start_year + 1}-04-05")

    for warning in warnings:
        print(f"WARNING: {warning}")

    if not disposals:
        print("Brak transakcji SELL w kontach GIA/CFD dla wskazanego roku podatkowego.")
        return

    total_net = sum((item.gain_gbp for item in disposals), Decimal("0"))
    by_broker: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for item in disposals:
        by_broker[item.broker] += item.gain_gbp

    print()
    print(f"Net total: {money(total_net)}")
    print()
    print("Net by broker:")
    for broker, value in sorted(by_broker.items(), key=lambda entry: entry[1], reverse=True):
        print(f"  {broker:15s} {money(value)}")

    winners = sorted(disposals, key=lambda item: item.gain_gbp, reverse=True)[:5]
    losers = sorted(disposals, key=lambda item: item.gain_gbp)[:5]

    print()
    print("Top 5 winners:")
    for index, item in enumerate(winners, 1):
        print(
            f"  {index}. {item.timestamp:%Y-%m-%d}  {item.ticker:12s} {item.broker:15s} {money(item.gain_gbp)}"
        )

    print()
    print("Top 5 losers:")
    for index, item in enumerate(losers, 1):
        print(
            f"  {index}. {item.timestamp:%Y-%m-%d}  {item.ticker:12s} {item.broker:15s} {money(item.gain_gbp)}"
        )

    mismatches = sorted(
        validations,
        key=lambda item: abs(item.calculated_gain_gbp - item.broker_result_gbp),
        reverse=True,
    )
    if mismatches:
        print()
        print("212 cross-validation (largest mismatches):")
        for item in mismatches[:5]:
            diff = item.calculated_gain_gbp - item.broker_result_gbp
            print(
                f"  {item.timestamp:%Y-%m-%d}  {item.ticker:12s} {item.broker:15s} "
                f"CGT={money(item.calculated_gain_gbp)}  212 Result={money(item.broker_result_gbp)}  Diff={money(diff)}"
            )

    if bed_and_breakfast_cases:
        print()
        print("Bed & Breakfast triggers:")
        for index, case in enumerate(sorted(bed_and_breakfast_cases, key=lambda item: item.sell_timestamp), 1):
            print(
                f"  {index}. SELL {case.sell_timestamp:%Y-%m-%d} {case.ticker:12s} {case.sell_broker:15s} "
                f"matched {case.matched_quantity} / {case.quantity} | B&B cost={money(case.matched_cost_gbp)} "
                f"| S104 ref={money(case.section104_reference_cost_gbp)} | impact={money(case.gain_impact_gbp)}"
            )
            for leg in case.legs:
                print(
                    f"     rebuy {leg.buy_timestamp:%Y-%m-%d} {leg.buy_broker:15s} qty={leg.quantity} cost={money(leg.cost_gbp)}"
                )

    manual_events = [event for event in split_events if event.source == "manual"]
    if manual_events:
        print()
        print("Manual corporate actions:")
        for event in sorted(manual_events, key=lambda item: (item.effective_timestamp, item.asset_key)):
            note = f" | {event.note}" if event.note else ""
            print(
                f"  {event.effective_timestamp:%Y-%m-%d}  {event.asset_key:15s} ratio {event.ratio}{note}"
            )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Wylicza UK capital gains z regułą same-day, Bed & Breakfast i Section 104 dla kont GIA/CFD."
    )
    parser.add_argument("tax_year_start", type=int, help="Rok rozpoczęcia roku podatkowego UK, np. 2025")
    parser.add_argument("--data-dir", default="portfolio", help="Katalog z danymi portfela")
    parser.add_argument("--cache", default=None, help="Plik JSON do cache historycznych kursów FX")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    calculator = CapitalGainsCalculator(
        data_dir=args.data_dir,
        tax_year_start_year=args.tax_year_start,
        cache_path=args.cache,
    )
    disposals, warnings, validations = calculator.run()
    print_report(
        args.tax_year_start,
        disposals,
        warnings,
        validations,
        calculator.split_events,
        calculator.bed_and_breakfast_cases,
    )


if __name__ == "__main__":
    main()