import asyncio
import json
import signal
import sys
import time
from datetime import datetime

import MetaTrader5 as mql

from ws_streamer import WSStreamer
from database_manager import DatabaseManager
from settings_manager import load_settings

from agents.eyad import Eyad
from agents.tamim import Tamim
from agents.adnan import Adnan
from tools import (
    get_account_status, execute_trade, query_active_chains,
    get_compressed_market_snapshot, normalize_symbol, get_market_digested
)


# ═══════════════════════════════════════════════════════════════
#   Hybrid Logic Cache — الطبقة السريعة
#   يحتفظ بآخر رؤية إياد لمدة EYAD_CACHE_TTL ثانية
#   تنفيذ الصفقات يعتمد على الـ cache — لا ينتظر الـ API
# ═══════════════════════════════════════════════════════════════
class DirectionCache:
    """ذاكرة مؤقتة للاتجاه العام — تُحدَّث كل EYAD_CACHE_TTL ثانية فقط."""

    EYAD_CACHE_TTL = 900   # 15 دقيقة بين كل استدعاء LLM لإياد

    def __init__(self):
        self._report:      dict  = {}
        self._last_update: float = 0.0
        self._call_count:  int   = 0
        self._skip_count:  int   = 0

    @property
    def is_stale(self) -> bool:
        return (time.time() - self._last_update) >= self.EYAD_CACHE_TTL

    @property
    def age_seconds(self) -> float:
        return time.time() - self._last_update

    def store(self, report: dict):
        self._report      = report
        self._last_update = time.time()
        self._call_count += 1

    def get(self) -> dict:
        return self._report

    def mark_skip(self):
        self._skip_count += 1

    @property
    def stats(self) -> dict:
        return {
            "llm_calls":   self._call_count,
            "cache_hits":  self._skip_count,
            "age_sec":     round(self.age_seconds, 1),
            "ttl_sec":     self.EYAD_CACHE_TTL,
            "last_dir":    self._report.get("direction", "N/A"),
            "last_conf":   self._report.get("prediction_confidence", 0.0),
        }


class TradingCrew:
    def __init__(self):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{now_str}] Initiating The Triplet v10.1 - Smart Hedge System...")

        self.settings   = load_settings()
        self.symbol     = "BTC/USDT"
        self.mt5_symbol = "BTCUSD"

        self.peak_pnl        = 0.0
        self.trailing_active = False

        # ── Session Tracking ──────────────────────────────────
        # يُعاد من الصفر عند كل تشغيل جديد
        self._session_start_time: datetime = datetime.now()
        # PnL المُحقق فعلياً من الصفقات المُغلقة في هذه الجلسة
        self._session_realized_pnl: float  = 0.0
        # رصيد بداية الجلسة (لحساب realized pnl)
        self._session_start_balance: float = 0.0

        # ── Cooldown & Guard ──────────────────────────────────
        self._last_trade_time:    float = 0.0
        self._last_hedge_time:    float = 0.0
        self._entry_cooldown_sec: int   = 120   # دقيقتان بين كل دخول
        self._hedge_cooldown_sec: int   = 60    # دقيقة بين كل هيدج (رُفعت من 45s)
        self._max_total_positions: int  = self.settings.get("tamim", {}).get("max_total_positions", 8)

        # ── MT5 ───────────────────────────────────────────────
        if not mql.initialize():
            print(f"[-] MT5 Initialize Failed: {mql.last_error()}")
            sys.exit(1)

        mt5_config = self.settings.get("mt5", {})
        if mt5_config:
            login    = mt5_config.get("login")
            password = mt5_config.get("password")
            server   = mt5_config.get("server")
            if login and password and server:
                print(f"[*] Logging into {server}...")
                if not mql.login(login, password, server):
                    print(f"[-] MT5 Login Failed: {mql.last_error()}")
                    sys.exit(1)
                print("[+] MT5 Login Successful!")

        account_info = mql.account_info()
        if account_info:
            self._session_start_balance = float(account_info.balance)
            print(f"[+] MT5 Connected: {account_info.login} | Balance: {account_info.balance} {account_info.currency}")

        self.eyad  = Eyad(model_alias=self.settings["eyad"]["model"])
        self.tamim = Tamim(model_alias=self.settings["tamim"]["model"])
        self.adnan = Adnan(model_alias=self.settings["adnan"]["model"])

        self.ws             = WSStreamer(symbol=self.symbol)
        self.db_manager     = DatabaseManager()
        self.direction_cache = DirectionCache()   # Hybrid Logic Layer

        signal.signal(signal.SIGINT, self.emergency_shutdown)

        print(f"[+] Session started at {self._session_start_time.strftime('%H:%M:%S')} | Balance: ${self._session_start_balance:,.2f}")

    def emergency_shutdown(self, sig, frame):
        print("\n[!] Emergency Shutdown...")
        mql.shutdown()
        sys.exit(0)

    # ═════════════════════════════════════════════════════════
    #   جمع ملخص كل المراكز المفتوحة
    # ═════════════════════════════════════════════════════════
    def get_all_positions_summary(self) -> dict:
        positions = mql.positions_get(symbol=self.mt5_symbol)
        if not positions:
            return {
                "count": 0, "buy_count": 0, "sell_count": 0,
                "total_pnl": 0.0, "total_lots": 0.0,
                "buy_lots": 0.0, "sell_lots": 0.0, "net_lots": 0.0,
            }

        buy_pos   = [p for p in positions if p.type == 0]
        sell_pos  = [p for p in positions if p.type == 1]
        buy_lots  = sum(p.volume for p in buy_pos)
        sell_lots = sum(p.volume for p in sell_pos)
        total_pnl = sum(p.profit for p in positions)

        return {
            "count":      len(positions),
            "buy_count":  len(buy_pos),
            "sell_count": len(sell_pos),
            "total_pnl":  round(total_pnl, 2),
            "total_lots": round(buy_lots + sell_lots, 2),
            "buy_lots":   round(buy_lots, 2),
            "sell_lots":  round(sell_lots, 2),
            "net_lots":   round(buy_lots - sell_lots, 2),
        }

    # ═════════════════════════════════════════════════════════
    #   Trailing Exit
    # ═════════════════════════════════════════════════════════
    def check_trailing_exit(self, pos_summary: dict) -> bool:
        activation_threshold = self.settings["global"].get("trailing_activation_usd", 15.0)
        retracement_pct      = self.settings["global"].get("trailing_retracement_pct", 30.0) / 100.0
        current_pnl          = pos_summary["total_pnl"]

        if current_pnl > self.peak_pnl:
            self.peak_pnl = current_pnl
            print(f"[*] 📈 New Peak PnL: ${self.peak_pnl:.2f}")

        if current_pnl >= activation_threshold and not self.trailing_active:
            self.trailing_active = True
            print(f"[*] 🎯 Trailing Stop ACTIVATED at ${current_pnl:.2f}")

        if self.trailing_active and self.peak_pnl > 0:
            allowed_drop = self.peak_pnl * retracement_pct
            if (self.peak_pnl - current_pnl) >= allowed_drop:
                print(f"[!] 🚨 TRAILING EXIT! Peak: ${self.peak_pnl:.2f} → Now: ${current_pnl:.2f}")
                return True

        return False

    def execute_trailing_close(self):
        positions = mql.positions_get(symbol=self.mt5_symbol)
        if not positions:
            return
        print(f"[+] 🔒 Closing ALL positions (trailing exit)...")
        for pos in positions:
            self._close_position(pos, "TRAILING_EXIT")
        self.peak_pnl        = 0.0
        self.trailing_active = False

    # ═════════════════════════════════════════════════════════
    #   إغلاق صفقة واحدة
    # ═════════════════════════════════════════════════════════
    def _close_position(self, position, reason="CLOSE") -> bool:
        tick = mql.symbol_info_tick(self.mt5_symbol)
        if not tick:
            return False

        close_type = mql.ORDER_TYPE_SELL if position.type == 0 else mql.ORDER_TYPE_BUY
        price      = tick.bid if position.type == 0 else tick.ask

        request = {
            "action":       mql.TRADE_ACTION_DEAL,
            "symbol":       self.mt5_symbol,
            "volume":       position.volume,
            "type":         close_type,
            "position":     position.ticket,
            "price":        price,
            "magic":        position.magic,
            "comment":      reason,
            "type_time":    mql.ORDER_TIME_GTC,
            "type_filling": mql.ORDER_FILLING_IOC,
        }

        result = mql.order_send(request)
        if result and result.retcode == mql.TRADE_RETCODE_DONE:
            realized = position.profit
            self._session_realized_pnl += realized
            print(f"[+] ✅ Closed #{position.ticket} @ {price:.2f} | P&L: ${realized:.2f} | Session Realized: ${self._session_realized_pnl:.2f}")
            return True
        return False

    # ═════════════════════════════════════════════════════════
    #   إغلاق زوج (Hedge close) - أفضل pair رابح
    # ═════════════════════════════════════════════════════════
    def close_pair(self, mode="PROFIT_LOCK"):
        positions = mql.positions_get(symbol=self.mt5_symbol)
        if not positions:
            return

        buy_pos  = sorted([p for p in positions if p.type == 0], key=lambda x: x.profit, reverse=True)
        sell_pos = sorted([p for p in positions if p.type == 1], key=lambda x: x.profit, reverse=True)

        if mode == "PAIR" and buy_pos and sell_pos:
            combined = [(b, s) for b in buy_pos for s in sell_pos if b.profit + s.profit > 0]
            if combined:
                b, s = combined[0]
                print(f"[*] CLOSE_PAIR: BUY#{b.ticket}(${b.profit:.2f}) + SELL#{s.ticket}(${s.profit:.2f})")
                self._close_position(b, "PAIR_PROFIT")
                self._close_position(s, "PAIR_PROFIT")
                return

        min_count = min(len(buy_pos), len(sell_pos))
        if min_count > 0:
            print(f"[*] CLOSE_PAIR (fallback): closing {min_count} pair(s)...")
            for i in range(min_count):
                combined_pnl = buy_pos[i].profit + sell_pos[i].profit
                if combined_pnl > 0 or mode == "PROFIT_LOCK":
                    self._close_position(buy_pos[i],  "PAIR_CLOSE")
                    self._close_position(sell_pos[i], "PAIR_CLOSE")
        elif buy_pos and not sell_pos:
            for p in buy_pos:
                if p.profit > 5.0:
                    self._close_position(p, "PROFIT_LOCK")
        elif sell_pos and not buy_pos:
            for p in sell_pos:
                if p.profit > 5.0:
                    self._close_position(p, "PROFIT_LOCK")

        self.peak_pnl        = 0.0
        self.trailing_active = False

    def close_all_positions(self):
        positions = mql.positions_get(symbol=self.mt5_symbol)
        if not positions:
            return
        for pos in positions:
            self._close_position(pos, "CLOSE_ALL")
        self.peak_pnl        = 0.0
        self.trailing_active = False

    # ═════════════════════════════════════════════════════════
    #   حساب ATR الحقيقي من السوق
    # ═════════════════════════════════════════════════════════
    def get_real_atr(self, eyad_report: dict) -> float:
        atr = float(eyad_report.get("avg_atr", 0.0)) if eyad_report else 0.0
        if atr > 0:
            return atr
        try:
            raw = get_market_digested(self.symbol)
            d   = json.loads(raw)
            for tf in ["M5", "M15", "H1"]:
                tf_data = d.get(tf, {})
                if isinstance(tf_data, dict):
                    v = float(tf_data.get("atr", 0.0))
                    if v > 0:
                        return v
        except Exception:
            pass
        return 100.0

    # ═════════════════════════════════════════════════════════
    #   حساب مقاييس الجلسة (يبدأ من الصفر عند كل تشغيل)
    # ═════════════════════════════════════════════════════════
    def calculate_session_metrics(self, account_status: dict) -> dict:
        """
        الجلسة تبدأ من لحظة تشغيل البرنامج (_session_start_time).
        لا تعتمد على قاعدة البيانات لتجنب الـ 32h elapsed.
        """
        now          = datetime.now()
        elapsed_sec  = (now - self._session_start_time).total_seconds()
        elapsed_hrs  = elapsed_sec / 3600.0
        # 24 ساعة كهدف للجلسة
        session_duration_hrs = 24.0
        rem_hrs      = max(0.1, session_duration_hrs - elapsed_hrs)

        balance    = float(account_status.get("balance", 0)) if isinstance(account_status, dict) else 0.0
        target_pct = float(self.settings["global"].get("daily_target_pct", 2.0))
        target_usd = balance * (target_pct / 100.0)

        # حساب الـ session realized pnl
        # session_realized_pnl = فرق الرصيد منذ بداية الجلسة
        if self._session_start_balance > 0:
            session_realized = balance - self._session_start_balance
        else:
            session_realized = self._session_realized_pnl

        return {
            "elapsed_hours":        round(elapsed_hrs, 3),
            "remaining_hours":      round(rem_hrs, 3),
            "daily_target_usd":     round(target_usd, 2),
            "session_realized_pnl": round(session_realized, 2),
        }

    # ═════════════════════════════════════════════════════════
    #   Cooldown Guard
    # ═════════════════════════════════════════════════════════
    def _check_cooldown(self, is_hedge: bool) -> bool:
        now = time.time()
        if is_hedge:
            elapsed = now - self._last_hedge_time
            if elapsed < self._hedge_cooldown_sec:
                print(f"[!] ⏱️ HEDGE cooldown: {self._hedge_cooldown_sec - elapsed:.0f}s remaining")
                return False
        else:
            elapsed = now - self._last_trade_time
            if elapsed < self._entry_cooldown_sec:
                print(f"[!] ⏱️ ENTRY cooldown: {self._entry_cooldown_sec - elapsed:.0f}s remaining")
                return False
        return True

    def _record_trade(self, is_hedge: bool):
        now = time.time()
        if is_hedge:
            self._last_hedge_time = now
        else:
            self._last_trade_time = now

    # ═════════════════════════════════════════════════════════
    #   تنفيذ القرار
    # ═════════════════════════════════════════════════════════
    def process_execution(self, decision: dict, account_status: dict, ws_snapshot: dict):
        params   = decision.get("params", {})
        magic    = self.settings["global"].get("magic_number", 777888)
        max_net  = float(self.settings["tamim"].get("max_net_lots", 0.5))
        net_lots = float(account_status.get("positions", {}).get("net_lots", 0))

        order_type = params.get("order_type", "BUY").upper()
        lot_size   = max(0.01, float(params.get("lot_size", 0.01)))
        is_hedge   = bool(params.get("is_hedge", False)) or (
            (net_lots < -0.001 and order_type == "BUY") or
            (net_lots > 0.001  and order_type == "SELL")
        )

        # ── Max Total Positions Guard ──────────────────────────
        # يُطبق على الدخولات الجديدة فقط، الهيدج مستثنى
        pos_summary = self.get_all_positions_summary()
        if pos_summary["count"] >= self._max_total_positions and not is_hedge:
            print(f"[!] 🚫 MAX POSITIONS ({pos_summary['count']}/{self._max_total_positions}) - new entry blocked")
            return

        # الهيدج له سقف مختلف: max_total_positions + 4
        hedge_max = self._max_total_positions + 4
        if is_hedge and pos_summary["count"] >= hedge_max:
            print(f"[!] 🚫 MAX HEDGE POSITIONS ({pos_summary['count']}/{hedge_max}) - hedge also blocked")
            return

        # ── Cooldown Guard ────────────────────────────────────
        if not self._check_cooldown(is_hedge):
            return

        # ── Exposure Guard (للدخولات فقط) ────────────────────
        if not is_hedge:
            if net_lots >= max_net and order_type == "BUY":
                print(f"[!] 🚫 BLOCKED: Max LONG ({net_lots:.2f})")
                return
            if net_lots <= -max_net and order_type == "SELL":
                print(f"[!] 🚫 BLOCKED: Max SHORT ({net_lots:.2f})")
                return

        print(f"[*] ✅ Executing: {order_type} {lot_size:.2f} lots {'[HEDGE]' if is_hedge else '[ENTRY]'}")

        exec_result = execute_trade(
            symbol=self.mt5_symbol,
            order_type=order_type,
            lots=lot_size,
            chain_id="MASTER_CHAIN",
            magic_number=magic,
        )

        status = exec_result.get("status")
        ticket = exec_result.get("ticket", "N/A")
        print(f"[+] Executed: {order_type} {lot_size} lots @ {exec_result.get('price', 0):.2f}")
        print(f"[+] Result: {status} | Ticket: {ticket}")

        if status == "SUCCESS":
            self._record_trade(is_hedge)

    # ═════════════════════════════════════════════════════════
    #   Heartbeat الرئيسي — Hybrid Logic
    #   الطبقة السريعة: تنفيذ فوري من الـ cache
    #   الطبقة الذكية: إياد يُستدعى كل 15 دقيقة فقط
    # ═════════════════════════════════════════════════════════
    async def run_heartbeat(self):
        self.settings = load_settings()

        if not self.settings["global"].get("is_running", False):
            return

        if not mql.initialize():
            return

        try:
            pos_summary = self.get_all_positions_summary()

            # ── Trailing Exit ──────────────────────────────────
            if pos_summary["count"] > 0 and self.check_trailing_exit(pos_summary):
                self.execute_trailing_close()
                return

            # ── Price Data ────────────────────────────────────
            ws_snapshot = self.ws.get_snapshot()
            if not ws_snapshot or ws_snapshot.get("price", 0) == 0:
                print("[-] Waiting for price data...")
                return

            current_price   = ws_snapshot.get("price", 0.0)
            price_change_1m = ws_snapshot.get("change_1m", 0.0)

            compressed_snapshot = get_compressed_market_snapshot(symbol=self.symbol, ws_snap=ws_snapshot)

            # ══════════════════════════════════════════════════
            #   HYBRID LAYER A — الطبقة الذكية (LLM)
            #   يُستدعى فقط عند انتهاء الـ cache TTL (15 دقيقة)
            # ══════════════════════════════════════════════════
            cache = self.direction_cache
            if cache.is_stale:
                eyad_mem = self.db_manager.get_recent_memory("EYAD").to_string()
                market_report = self.eyad.analyze(
                    self.mt5_symbol, compressed_snapshot,
                    config_params=self.settings["eyad"],
                    memory_context=eyad_mem,
                )
                cache.store(market_report)

                if market_report.get("direction") != "NEUTRAL":
                    self.db_manager.add_prediction(
                        self.mt5_symbol,
                        market_report["direction"],
                        current_price,
                        market_report.get("forecast_probability", 0.5),
                    )
                age_str = "FRESH"
            else:
                # الطبقة السريعة: استخدام الـ cache مباشرة — صفر استدعاء LLM
                cache.mark_skip()
                market_report = cache.get()
                age_str = f"CACHED {cache.age_seconds:.0f}s/{cache.EYAD_CACHE_TTL}s"

            # ══════════════════════════════════════════════════
            #   HYBRID LAYER B — الطبقة السريعة (Pure Logic)
            #   تميم وعدنان يعملان فوراً بناءً على الـ cache
            # ══════════════════════════════════════════════════

            # ── Session Metrics ───────────────────────────────
            account_status = get_account_status()
            account_status["positions"] = pos_summary
            session_metrics = self.calculate_session_metrics(account_status)

            self.settings["tamim"]["session_metrics"]     = session_metrics
            self.settings["tamim"]["max_total_positions"] = self._max_total_positions
            self.settings["tamim"]["max_dd_pct"]          = float(self.settings["global"].get("max_dd_pct", 8.0))

            # ── ATR حقيقي ─────────────────────────────────────
            real_atr = self.get_real_atr(market_report)

            # ── TAMIM: القرار (فوري من الـ cache) ────────────
            active_chains = query_active_chains()
            tamim_mem     = self.db_manager.get_recent_memory("TAMIM").to_string()

            decision = self.tamim.decide(
                market_snapshot=compressed_snapshot,
                account_state=account_status,
                active_chains=active_chains,
                config_params=self.settings["tamim"],
                memory_context=tamim_mem,
                market_direction=market_report.get("direction", "NEUTRAL"),
                confidence=market_report.get("prediction_confidence", 0.5),
                atr_value=real_atr,
                price_change_1m=price_change_1m,
                eyad_report=market_report,
            )

            # ── طباعة ملخص ─────────────────────────────────────
            time_str   = datetime.now().strftime("%H:%M:%S")
            net_status = "LONG" if pos_summary["net_lots"] > 0 else "SHORT" if pos_summary["net_lots"] < 0 else "NEUTRAL"
            price_dir  = "↑" if price_change_1m > 0 else "↓" if price_change_1m < 0 else "→"
            active_tf  = market_report.get("active_timeframe", "M5")
            alignment  = market_report.get("alignment", "UNKNOWN")
            cooldown_entry = max(0, self._entry_cooldown_sec - int(time.time() - self._last_trade_time))
            cooldown_hedge = max(0, self._hedge_cooldown_sec - int(time.time() - self._last_hedge_time))

            tf_reports = market_report.get("tf_reports", {})
            tf_lines = []
            for tf in ["H4", "H1", "M15", "M5", "M1"]:
                rep = tf_reports.get(tf, {})
                if not rep:
                    continue
                direction = rep.get("final_direction", rep.get("direction", "?"))
                conf      = rep.get("final_confidence", rep.get("confidence", 0.0))
                role      = rep.get("role", "?")
                key_sig   = rep.get("key_signal", "")
                aligned   = "✓" if direction == market_report.get("direction") else ("✗" if direction not in ("NEUTRAL", "OFFLINE") else "~")
                tf_lines.append(f"[{time_str}]   {tf:<3} [{role:<13}]: {direction:<8} {conf:.0%} {aligned}" +
                                (f" | {key_sig}" if key_sig else ""))

            print(f"\n{'─'*65}")
            print(f"[{time_str}] 📊 OPEN: {pos_summary['count']} | BUY: {pos_summary['buy_count']} | SELL: {pos_summary['sell_count']}")
            print(f"[{time_str}] 📈 NET: {pos_summary['net_lots']:+.2f} ({net_status}) | PnL: ${pos_summary['total_pnl']:+.2f}")
            print(f"[{time_str}] 💹 Price: {price_dir} {abs(price_change_1m)*100:.3f}% | ATR: {real_atr:.2f}")
            print(f"[{time_str}] 🧠 EYAD [{age_str}]: {market_report.get('direction')} "
                  f"({market_report.get('prediction_confidence', 0):.0%}) "
                  f"| 🔁 LLM calls: {cache.stats['llm_calls']} | hits: {cache.stats['cache_hits']}")
            print(f"[{time_str}] 📐 Alignment: {alignment} | ActiveTF: {active_tf}")
            if tf_lines:
                for line in tf_lines:
                    print(line)
            print(f"[{time_str}] 🤖 TAMIM: {decision.get('action')} | {decision.get('logic_reasoning', '?')}")
            print(f"[{time_str}] ⏱️ Cooldown - Entry: {cooldown_entry}s | Hedge: {cooldown_hedge}s")
            print(f"[{time_str}] 🎯 Session: {session_metrics['elapsed_hours']:.1f}h elapsed | "
                  f"Target: ${session_metrics['daily_target_usd']:,.2f} | "
                  f"Realized: ${session_metrics['session_realized_pnl']:+.2f}")
            print(f"{'─'*65}\n")

            # ── تنفيذ القرار ──────────────────────────────────
            action = decision.get("action")
            if action == "CLOSE_ALL":
                self.close_all_positions()
            elif action == "CLOSE_PAIR":
                close_mode = decision.get("params", {}).get("close_type", "PROFIT_LOCK")
                self.close_pair(mode=close_mode)
            elif action == "OPEN_CHAIN":
                self.process_execution(decision, account_status, ws_snapshot)
            # WAIT → لا شيء

        except Exception as e:
            import traceback
            print(f"[!] Heartbeat Error: {e}")
            traceback.print_exc()

    # ═════════════════════════════════════════════════════════
    #   الحلقة الرئيسية
    # ═════════════════════════════════════════════════════════
    async def loop(self):
        print("\n" + "=" * 65)
        print("🚀 The Triplet v10.1 - SMART HEDGE SYSTEM")
        print("=" * 65 + "\n")

        asyncio.create_task(self.ws.watch_ticker())
        await asyncio.sleep(5)

        while True:
            try:
                await self.run_heartbeat()
            except Exception as e:
                print(f"[!] Loop Error: {e}")

            await asyncio.sleep(20)


if __name__ == "__main__":
    crew = TradingCrew()
    try:
        asyncio.run(crew.loop())
    except (KeyboardInterrupt, SystemExit):
        pass
