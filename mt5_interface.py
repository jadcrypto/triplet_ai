import MetaTrader5 as mt5
import pandas as pd

class MT5Interface:
    def __init__(self, login=None, password=None, server=None):
        self.login = login
        self.password = password
        self.server = server
        self.connected = False

    def connect(self):
        if not mt5.initialize():
            print("initialize() failed, error code = " + str(mt5.last_error()))
            return False
        
        if self.login:
            authorized = mt5.login(self.login, password=self.password, server=self.server)
            if not authorized:
                print("failed to connect to trade account " + str(self.login) + ", error code = " + str(mt5.last_error()))
                return False
        
        self.connected = True
        return True

    def disconnect(self):
        mt5.shutdown()
        self.connected = False

    TIMEFRAME_MAP = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4
    }

    def get_market_data(self, symbol, timeframe="M1", count=100):
        tf = self.TIMEFRAME_MAP.get(timeframe, mt5.TIMEFRAME_M1)
        rates = mt5.copy_rates_from_pos(symbol, tf, 0, count)
        if rates is None:
            return None
        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s")
        return df

    def get_account_info(self):
        account_info = mt5.account_info()
        if account_info is None:
            return None
        return account_info._asdict()

    def get_filling_mode(self, symbol):
        symbol_info = mt5.symbol_info(symbol)
        if symbol_info is None:
            return mt5.ORDER_FILLING_IOC
        
        try:
            filling_mode = getattr(symbol_info, "filling_mode", None)
            if filling_mode is not None:
                if hasattr(mt5, "SYMBOL_FILLING_FOK") and (filling_mode & mt5.SYMBOL_FILLING_FOK):
                    return mt5.ORDER_FILLING_FOK
                if hasattr(mt5, "SYMBOL_FILLING_IOC") and (filling_mode & mt5.SYMBOL_FILLING_IOC):
                    return mt5.ORDER_FILLING_IOC
        except Exception:
            pass
        
        return mt5.ORDER_FILLING_IOC

    def send_order(self, symbol, order_type, lots, price=None, tp=None, sl=None, comment="", magic=123456):
        if not self.connected:
            return None

        symbol_info = mt5.symbol_info(symbol)
        if symbol_info is None:
            return None

        filling_mode = self.get_filling_mode(symbol)

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(lots),
            "type": order_type,
            "magic": magic,
            "comment": comment,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": filling_mode,
        }

        if price:
            request["price"] = price
        if tp:
            request["tp"] = tp
        if sl:
            request["sl"] = sl

        result = mt5.order_send(request)
        return result

    def close_order(self, ticket, lots, symbol, position_type, magic=123456):
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            return None
        
        if position_type == 0:
            close_type = mt5.ORDER_TYPE_SELL
            price = tick.bid
        else:
            close_type = mt5.ORDER_TYPE_BUY
            price = tick.ask
        
        filling_mode = self.get_filling_mode(symbol)
        
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(lots),
            "type": close_type,
            "position": ticket,
            "price": price,
            "magic": magic,
            "comment": "Close position",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": filling_mode,
        }
        
        result = mt5.order_send(request)
        return result

    def close_all_for_chain(self, chain_id, symbol, magic=123456):
        positions = self.get_open_positions(symbol)
        results = []
        for pos in positions:
            if pos["magic"] == magic and pos["comment"] == chain_id:
                res = self.close_order(pos["ticket"], pos["volume"], symbol, pos["type"], magic=magic)
                results.append(res)
        return results

    def get_open_positions(self, symbol=None):
        if symbol:
            positions = mt5.positions_get(symbol=symbol)
        else:
            positions = mt5.positions_get()
        
        if positions is None or len(positions) == 0:
            return []
        
        return [p._asdict() for p in positions]
