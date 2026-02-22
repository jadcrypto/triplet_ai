"""
market_data.py — جلب بيانات OHLCV من Kraken (بديل Binance المحظور)
تم تحديثه ليعمل بسلاسة داخل Hugging Face Spaces
"""
import ccxt
import pandas as pd
import numpy as np
import time

# استخدام Kraken كبديل استراتيجي لـ Binance
_exchange = ccxt.kraken({
    "enableRateLimit": True,
    "options": {
        "adjustForTimeDifference": True,
    }
})

TF_MAP = {
    "M1":  "1m",
    "M5":  "5m",
    "M15": "15m",
    "H1":  "1h",
    "H4":  "4h",
}

def fetch_ohlcv(symbol: str = "BTC/USDT", tf: str = "M5", count: int = 100) -> pd.DataFrame | None:
    try:
        # Kraken أحياناً يفضل مسمى BTC/USD بدلاً من BTC/USDT
        # سنحاول أولاً بالمسمى الأصلي، وإذا فشل سنحول لـ USD
        market_symbol = symbol
        
        try:
            raw = _exchange.fetch_ohlcv(market_symbol, TF_MAP.get(tf, "5m"), limit=count)
        except:
            market_symbol = symbol.replace("USDT", "USD")
            raw = _exchange.fetch_ohlcv(market_symbol, TF_MAP.get(tf, "5m"), limit=count)
            
        df  = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        return df
    except Exception as e:
        print(f"[!] Kraken Fetch Error ({symbol}): {e}")
        return None

def calculate_rsi(df: pd.DataFrame, period: int = 14) -> float:
    delta = df["close"].diff()
    gain  = delta.where(delta > 0, 0).rolling(period).mean()
    loss  = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs    = gain / loss
    rsi   = 100 - (100 / (1 + rs))
    return float(rsi.iloc[-1])

def calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
    hl  = df["high"] - df["low"]
    hc  = (df["high"] - df["close"].shift()).abs()
    lc  = (df["low"]  - df["close"].shift()).abs()
    tr  = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    return float(tr.rolling(period).mean().iloc[-1])

def calculate_macd(df: pd.DataFrame, fast=12, slow=26, signal=9) -> str:
    if len(df) < slow:
        return "FLAT"
    ema_f   = df["close"].ewm(span=fast,   adjust=False).mean()
    ema_s   = df["close"].ewm(span=slow,   adjust=False).mean()
    macd    = ema_f - ema_s
    sig     = macd.ewm(span=signal, adjust=False).mean()
    if macd.iloc[-2] < sig.iloc[-2] and macd.iloc[-1] >= sig.iloc[-1]:
        return "BULLISH_CROSS"
    if macd.iloc[-2] > sig.iloc[-2] and macd.iloc[-1] <= sig.iloc[-1]:
        return "BEARISH_CROSS"
    return "BULLISH" if macd.iloc[-1] > sig.iloc[-1] else "BEARISH"

def get_market_digest(symbol: str = "BTC/USDT") -> dict:
    digest = {}
    for tf in ["M1", "M5", "M15", "H1", "H4"]:
        df = fetch_ohlcv(symbol, tf, count=100)
        if df is None or len(df) < 30:
            digest[tf] = "Offline"
            continue
            
        price  = float(df["close"].iloc[-1])
        ma20   = float(df["close"].rolling(20).mean().iloc[-1])
        std20  = float(df["close"].rolling(20).std().iloc[-1])
        bb_up  = ma20 + std20 * 2
        bb_low = ma20 - std20 * 2
        rsi    = calculate_rsi(df)
        atr    = calculate_atr(df)
        macd   = calculate_macd(df)
        last10  = df["close"].tail(10).tolist()
        
        vel     = (last10[-1] - last10[0]) / last10[0] * 100 if last10[0] > 0 else 0.0
        phys    = "FREE_FALL" if vel < -0.2 else "VERTICAL_ROCKET" if vel > 0.2 else "FLAT"
        trend   = "UP" if price > ma20 else "DOWN"
        
        atr_ma  = float(df["close"].diff().abs().rolling(20).mean().iloc[-1])
        vol     = "HIGH" if atr > atr_ma * 1.5 else "LOW"
        
        digest[tf] = {
            "price":           round(price, 2),
            "rsi":             round(rsi, 2),
            "atr":             round(atr, 4),
            "trend":           trend,
            "volatility":      vol,
            "spread":          0.0,
            "bb_pos":          "TOP" if price > bb_up else "BOTTOM" if price < bb_low else "MID",
            "physical_sanity": phys,
            "macd_signal":     macd,
            "price_series":    [round(p, 2) for p in last10] if tf in ["M1", "M5"] else None,
        }
    return digest