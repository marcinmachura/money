from functools import lru_cache
from pathlib import Path

import yaml


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TICKER_MAPPING_PATH = _PROJECT_ROOT / "config" / "ticker_mapping.yml"


def _normalise_key(value) -> str:
    return str(value).strip().upper()


def _normalise_broker(value) -> str:
    return str(value or "").strip().lower()


def _as_candidate_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


@lru_cache(maxsize=1)
def load_ticker_mapping() -> dict:
    if not _TICKER_MAPPING_PATH.exists():
        return {"global": {}, "brokers": {}, "manual_prices": {"global": {}, "brokers": {}}}

    with open(_TICKER_MAPPING_PATH, "r", encoding="utf-8") as handle:
        raw_mapping = yaml.safe_load(handle) or {}

    global_mapping = {
        _normalise_key(ticker): _as_candidate_list(candidates)
        for ticker, candidates in (raw_mapping.get("global") or {}).items()
    }
    broker_mapping = {
        _normalise_broker(broker): {
            _normalise_key(ticker): _as_candidate_list(candidates)
            for ticker, candidates in (ticker_map or {}).items()
        }
        for broker, ticker_map in (raw_mapping.get("brokers") or {}).items()
    }

    manual_prices_raw = raw_mapping.get("manual_prices") or {}
    manual_global = {
        _normalise_key(ticker): details
        for ticker, details in (manual_prices_raw.get("global") or {}).items()
    }
    manual_brokers = {
        _normalise_broker(broker): {
            _normalise_key(ticker): details
            for ticker, details in (ticker_map or {}).items()
        }
        for broker, ticker_map in (manual_prices_raw.get("brokers") or {}).items()
    }

    return {
        "global": global_mapping,
        "brokers": broker_mapping,
        "manual_prices": {
            "global": manual_global,
            "brokers": manual_brokers,
        },
    }


def resolve_configured_yf_candidates(ticker: str, broker: str | None = None) -> list[str]:
    raw_ticker = ticker.rstrip('.')
    normalised_ticker = _normalise_key(raw_ticker)
    mapping = load_ticker_mapping()

    broker_candidates = mapping["brokers"].get(_normalise_broker(broker), {}).get(normalised_ticker, [])
    if broker_candidates:
        return broker_candidates

    return mapping["global"].get(normalised_ticker, [])


def resolve_manual_price_override(ticker: str, broker: str | None = None) -> dict | None:
    normalised_ticker = _normalise_key(ticker.rstrip('.'))
    mapping = load_ticker_mapping()
    manual_prices = mapping["manual_prices"]

    broker_override = manual_prices["brokers"].get(_normalise_broker(broker), {}).get(normalised_ticker)
    if broker_override:
        return broker_override

    return manual_prices["global"].get(normalised_ticker)