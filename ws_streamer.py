import asyncio
import json
import time
import websockets

class WSStreamer:
    def __init__(self, symbol="BTC/USDT"):
        self.binance_symbol = symbol.replace("/", "").lower()
        self.uri = "wss://stream.binance.com:9443/ws/" + self.binance_symbol + "@ticker"
        
        self.snapshot = {
            "price": 0.0,
            "change_1m": 0.0,
            "vol_spike": False,
            "last_update": 0.0,
            "spread": 0.0
        }
        self.history = []
        self._is_running = False

    async def watch_ticker(self):
        print("[*] WS: Establishing Raw Connection for " + self.binance_symbol + "...")
        self._is_running = True
        
        while self._is_running:
            try:
                async with websockets.connect(self.uri) as websocket:
                    print("[+] WS: Connected to Binance Direct Stream.")
                    while self._is_running:
                        message = await websocket.recv()
                        data = json.loads(message)
                        
                        current_price = float(data["c"])
                        self.snapshot["price"] = current_price
                        self.snapshot["spread"] = float(data["a"]) - float(data["b"])
                        self.snapshot["last_update"] = time.time()
                        
                        self.history.append((time.time(), current_price))
                        self.history = [h for h in self.history if time.time() - h[0] <= 60]
                        
                        if len(self.history) > 1:
                            first_p = self.history[0][1]
                            change = ((current_price - first_p) / first_p) * 100
                            self.snapshot["change_1m"] = round(change, 4)
                            self.snapshot["vol_spike"] = abs(change) > 0.05

            except Exception as e:
                print("[!] Raw WS Error: " + str(e) + ". Attempting Reconnection in 5s...")
                await asyncio.sleep(5)

    def get_snapshot(self):
        return self.snapshot

    async def stop(self):
        self._is_running = False
