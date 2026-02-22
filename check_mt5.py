import MetaTrader5 as mt5
import json

if not mt5.initialize():
    print("MT5 Not Running")
else:
    symbol = "BTCUSD" # User's symbol
    symbol_info = mt5.symbol_info(symbol)
    if symbol_info:
        print("SYMBOL INFO ATTRIBUTES:")
        print(json.dumps(symbol_info._asdict(), indent=2))
    else:
        print(f"Symbol {symbol} not found")
    mt5.shutdown()
