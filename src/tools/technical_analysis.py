"""
Technical analysis tools for Peter Sullivan.
Uses yfinance for historical OHLCV data and pandas-ta for indicators.
All results are normalised to human-readable signals.
"""
import yfinance as yf
import pandas as pd
import warnings
from src.data_pipeline.ticker_mapping import resolve_configured_yf_candidates

warnings.filterwarnings("ignore")  # suppress pandas-ta verbose warnings

# Import lazily to avoid hard crash if not installed
try:
    import pandas_ta as ta  # noqa: F401
    _TA_AVAILABLE = True
except ImportError:
    _TA_AVAILABLE = False


def _resolve_yf_ticker(ticker: str, currency: str = "GBP", broker: str | None = None) -> str:
    """Mirror the logic in enrichment.py to find the correct Yahoo Finance symbol."""
    raw = ticker.rstrip(".")
    configured_candidates = resolve_configured_yf_candidates(ticker, broker)
    if configured_candidates:
        return configured_candidates[0]
    if raw.endswith("m") and not raw.isupper():
        return f"{raw[:-1].upper()}.MI"
    if raw.endswith("d") and not raw.isupper():
        return f"{raw[:-1].upper()}.DE"
    if raw.endswith("p") and not raw.isupper():
        return f"{raw[:-1].upper()}.PA"
    if raw.endswith("a") and not raw.isupper():
        return f"{raw[:-1].upper()}.AS"
    raw = raw.upper()
    if currency in ("GBP", "GBX"):
        return f"{raw}.L"
    return raw


def get_ta_summary(ticker: str, currency: str = "GBP", broker: str | None = None) -> dict:
    """
    Returns a concise technical analysis summary for a given ticker.
    Covers: RSI (momentum), MACD (trend), Bollinger Bands (volatility),
    SMA 50 vs SMA 200 (trend direction), 52-week range position.

    Returns a plain dict suitable for JSON serialisation into LLM context.
    """
    if not _TA_AVAILABLE:
        return {"ticker": ticker, "error": "pandas-ta not installed"}

    yf_symbol = _resolve_yf_ticker(ticker, currency, broker)

    try:
        df = yf.Ticker(yf_symbol).history(period="1y", interval="1d")
    except Exception as e:
        return {"ticker": ticker, "yf_symbol": yf_symbol, "error": str(e)}

    if df.empty or len(df) < 30:
        return {"ticker": ticker, "yf_symbol": yf_symbol, "error": "insufficient history"}

    # Calculate indicators
    df.ta.rsi(length=14, append=True)
    df.ta.macd(fast=12, slow=26, signal=9, append=True)
    df.ta.bbands(length=20, std=2, append=True)
    df.ta.sma(length=50, append=True)
    df.ta.sma(length=200, append=True)

    last = df.iloc[-1]
    close = float(last["Close"])

    rsi = last.get("RSI_14")
    macd_hist = last.get("MACDh_12_26_9")
    bb_upper = last.get("BBU_20_2.0")
    bb_lower = last.get("BBL_20_2.0")
    sma50 = last.get("SMA_50")
    sma200 = last.get("SMA_200")

    # Human-readable signals
    rsi_signal = (
        "oversold (<30)" if rsi and rsi < 30
        else "overbought (>70)" if rsi and rsi > 70
        else "neutral"
    )
    macd_signal = "bullish momentum" if macd_hist and macd_hist > 0 else "bearish momentum"
    bb_signal = (
        "above upper band (overbought/breakout)" if bb_upper and close > bb_upper
        else "below lower band (oversold/breakdown)" if bb_lower and close < bb_lower
        else "within bands (normal range)"
    )
    trend = (
        "strong uptrend (price > SMA50 > SMA200)" if sma50 and sma200 and close > sma50 > sma200
        else "uptrend (SMA50 > SMA200)" if sma50 and sma200 and sma50 > sma200
        else "downtrend (SMA50 < SMA200)" if sma50 and sma200 and sma50 < sma200
        else "unclear"
    )

    week52_high = float(df["High"].max())
    week52_low = float(df["Low"].min())
    pct_from_high = round((close - week52_high) / week52_high * 100, 1)

    return {
        "ticker": ticker,
        "yf_symbol": yf_symbol,
        "close": round(close, 2),
        "rsi_14": round(rsi, 1) if rsi else None,
        "rsi_signal": rsi_signal,
        "macd_signal": macd_signal,
        "bollinger_signal": bb_signal,
        "trend": trend,
        "sma_50": round(sma50, 2) if sma50 else None,
        "sma_200": round(sma200, 2) if sma200 else None,
        "52w_high": round(week52_high, 2),
        "52w_low": round(week52_low, 2),
        "pct_from_52w_high": pct_from_high,
    }
