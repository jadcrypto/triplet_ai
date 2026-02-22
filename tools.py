from mt5_interface import MT5Interface
from database_manager import DatabaseManager
import MetaTrader5 as mt5

_mt5 = MT5Interface()
_db = DatabaseManager()

import numpy as np
import pandas as pd
import json

MAGIC_NUMBER = 777888

# Symbol mapping: Binance -> MT5
SYMBOL_MAP = {
    "BTCUSDT": "BTCUSD",
    "btcusdt": "BTCUSD",
    "BTC/USDT": "BTCUSD",
    "ETHUSDT": "ETHUSD",
    "ethusdt": "ETHUSD",
    "ETH/USDT": "ETHUSD",
}

def normalize_symbol(symbol):
    """Convert any symbol format to MT5 format"""
    if symbol in SYMBOL_MAP:
        return SYMBOL_MAP[symbol]
    normalized = symbol.replace("/", "").upper()
    if normalized.endswith("USDT"):
        normalized = normalized[:-4] + "USD"
    return normalized

def binance_symbol(symbol):
    """Convert to Binance format"""
    return symbol.replace("/", "").replace("USD", "usdt").lower()

def calculate_rsi(data, period=14):
    delta = data["close"].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def calculate_atr(data, period=14):
    high_low = data["high"] - data["low"]
    high_close = np.abs(data["high"] - data["close"].shift())
    low_close = np.abs(data["low"] - data["close"].shift())
    ranges = pd.concat([high_low, high_close, low_close], axis=1)
    true_range = np.max(ranges, axis=1)
    return true_range.rolling(period).mean()

def calculate_macd(data, fast=12, slow=26, signal=9):
    ema_fast = data["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = data["close"].ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return macd_line, signal_line

def get_market_digested(symbol):
    mt5_symbol = normalize_symbol(symbol)
    if not _mt5.connected:
        _mt5.connect()
    timeframes = ["M1", "M5", "M15", "H1", "H4"]
    digest = {}
    for tf in timeframes:
        df = _mt5.get_market_data(mt5_symbol, timeframe=tf, count=50)
        if df is not None:
            rsi = calculate_rsi(df).iloc[-1]
            atr = calculate_atr(df).iloc[-1]
            ma20 = df["close"].rolling(20).mean().iloc[-1]
            price = df["close"].iloc[-1]
            std20 = df["close"].rolling(20).std().iloc[-1]
            bb_up = ma20 + (std20 * 2)
            bb_low = ma20 - (std20 * 2)
            last_10 = df["close"].tail(10).tolist()
            velocity = (last_10[-1] - last_10[0]) / last_10[0] * 100
            is_shaking = "FLAT"
            if velocity < -0.2: is_shaking = "FREE_FALL"
            elif velocity > 0.2: is_shaking = "VERTICAL_ROCKET"
            trend = "UP" if price > ma20 else "DOWN"
            volatile = "HIGH" if atr > (df["close"].diff().abs().rolling(20).mean().iloc[-1] * 1.5) else "LOW"
            tick = mt5.symbol_info_tick(mt5_symbol)
            s_info = mt5.symbol_info(mt5_symbol)
            spread = (tick.ask - tick.bid) / s_info.point if s_info and tick else 0
            # MACD signal
            if len(df) >= 26:
                macd_line, signal_line = calculate_macd(df)
                macd_val   = macd_line.iloc[-1]
                sig_val    = signal_line.iloc[-1]
                macd_prev  = macd_line.iloc[-2]
                sig_prev   = signal_line.iloc[-2]
                if macd_prev < sig_prev and macd_val >= sig_val:
                    macd_signal = "BULLISH_CROSS"
                elif macd_prev > sig_prev and macd_val <= sig_val:
                    macd_signal = "BEARISH_CROSS"
                elif macd_val > sig_val:
                    macd_signal = "BULLISH"
                elif macd_val < sig_val:
                    macd_signal = "BEARISH"
                else:
                    macd_signal = "FLAT"
            else:
                macd_signal = "FLAT"
            digest[tf] = {
                "price": round(price, 2),
                "rsi": round(rsi, 2),
                "atr": round(atr, 4),
                "trend": trend,
                "volatility": volatile,
                "spread": round(spread, 1),
                "bb_pos": "TOP" if price > bb_up else "BOTTOM" if price < bb_low else "MID",
                "physical_sanity": is_shaking,
                "macd_signal": macd_signal,
                "price_series": [round(p, 2) for p in last_10] if tf in ["M1", "M5"] else None
            }
        else:
            digest[tf] = "Offline"
    return json.dumps(digest)

def get_account_status():
    if not _mt5.connected:
        _mt5.connect()
    info = _mt5.get_account_info()
    
    if info is None or not isinstance(info, dict):
        return {
            "balance": 0.0,
            "equity": 0.0,
            "margin": 0.0,
            "margin_level": 0.0,
            "profit": 0.0,
            "connected": False
        }
    
    return {
        "balance": info.get("balance", 0.0),
        "equity": info.get("equity", 0.0),
        "margin": info.get("margin", 0.0),
        "margin_level": info.get("margin_level", 0.0) if info.get("margin", 0) > 0 else 9999.0,
        "profit": info.get("profit", 0.0),
        "connected": True
    }

def execute_trade(symbol, order_type, lots, chain_id, magic_number=777888):
    """
    Execute trade WITHOUT Stop Loss (for dynamic hedge system)
    Exit is managed by trailing stop logic, not SL orders
    """
    mt5_symbol = normalize_symbol(symbol)
    lots = max(0.01, round(lots, 2))
    
    if not _mt5.connected:
        _mt5.connect()
    
    mQL_type = mt5.ORDER_TYPE_BUY if order_type.upper() == "BUY" else mt5.ORDER_TYPE_SELL
    tick = mt5.symbol_info_tick(mt5_symbol)
    symbol_info = mt5.symbol_info(mt5_symbol)
    
    if tick is None:
        return {"status": "FAILED", "error": f"Symbol {mt5_symbol} tick not available"}
    
    price = tick.ask if mQL_type == mt5.ORDER_TYPE_BUY else tick.bid
    
    # Get filling mode
    filling_mode = _mt5.get_filling_mode(mt5_symbol)
    
    # NO Stop Loss - Exit managed by trailing system
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": mt5_symbol,
        "volume": lots,
        "type": mQL_type,
        "price": price,
        "magic": magic_number,
        "comment": chain_id,
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": filling_mode,
    }
    
    result = mt5.order_send(request)
    
    if result and result.retcode == mt5.TRADE_RETCODE_DONE:
        _db.add_ticket(result.order, chain_id, order_type, result.price, lots)
        print(f"[+] Executed: {order_type} {lots} lots @ {price:.2f}")
        return {"status": "SUCCESS", "ticket": result.order, "price": result.price}
    else:
        error_msg = getattr(result, "comment", "Unknown error") if result else "Order failed"
        print(f"[-] Failed: {error_msg}")
        return {"status": "FAILED", "error": error_msg}

def close_hedge_chain(chain_id, symbol, magic_number=777888):
    mt5_symbol = normalize_symbol(symbol)
    if not _mt5.connected:
        _mt5.connect()
    results = _mt5.close_all_for_chain(chain_id, mt5_symbol, magic=magic_number)
    _db.update_state("chain_status_" + chain_id, "CLOSED")
    return {"status": "SUCCESS", "closed_count": len(results)}

def query_active_chains():
    chains = _db.get_active_chains()
    return chains.to_dict(orient="records") if not chains.empty else []

def get_chain_pnl(chain_id, symbol, magic_number=777888):
    mt5_symbol = normalize_symbol(symbol)
    if not _mt5.connected:
        _mt5.connect()
    positions = _mt5.get_open_positions(mt5_symbol)
    total_pnl = 0.0
    for pos in positions:
        if pos["magic"] == magic_number and pos["comment"] == chain_id:
            total_pnl += pos["profit"]
    return total_pnl

def close_chain_on_target(chain_id, symbol, target_usd, magic_number=777888):
    current_pnl = get_chain_pnl(chain_id, symbol, magic_number)
    if current_pnl >= target_usd:
        print(f"Target ${target_usd} reached for {chain_id}. Closing...")
        return close_hedge_chain(chain_id, symbol, magic_number)
    return None

def get_all_positions_pnl(symbol="BTCUSD", magic_number=777888):
    """Get total PnL for all positions"""
    mt5_symbol = normalize_symbol(symbol)
    positions = mt5.positions_get(symbol=mt5_symbol)
    if not positions:
        return 0.0
    return sum(pos.profit for pos in positions if pos.magic == magic_number)

def get_compressed_market_snapshot(symbol="BTC/USDT", ws_snap=None):
    """Get compressed market snapshot"""
    mt5_symbol = normalize_symbol(symbol)
    
    if ws_snap:
        price = ws_snap.get("price", 0)
        change_1m = ws_snap.get("change_1m", 0)
        vol_spike = ws_snap.get("vol_spike", False)
        spread = ws_snap.get("spread", 0)
    else:
        tick = mt5.symbol_info_tick(mt5_symbol)
        price = tick.ask if tick else 0
        change_1m = 0.0
        vol_spike = False
        spread = 0
    
    snapshot = {
        "symbol": mt5_symbol,
        "p": round(price, 2),
        "c_1m": str(round(change_1m, 2)) + "%",
        "spike": "Y" if vol_spike else "n",
        "int": "H" if abs(change_1m) > 0.1 else "L",
        "s": int(spread * 100) if spread else 0
    }
    return json.dumps(snapshot)
