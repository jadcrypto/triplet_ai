"""
╔═══════════════════════════════════════════════════════════════════════════╗
║              TAMIM - DYNAMIC HEDGE STRATEGIST v10.2                        ║
║              معادلة رياضية معقدة للوت + هيدج ذكي + تحليل 5 فريمات       ║
╚═══════════════════════════════════════════════════════════════════════════╝

المنطق:
1. يستقبل tf_reports كاملة من إياد (H4, H1, M15, M5, M1) - كل فريم بتقريره
2. يحسب تأثير كل فريم على معادلة اللوت:
   - H4 + H1 = اتجاه الاتجاه الرئيسي (60% وزن)
   - M15 + M5 + M1 = توقيت الدخول (40% وزن)
3. signal_strength = متوسط مرجح لثقة كل فريم حسب دوره
4. tf_alignment bonus: إذا تتوافق H4+H1 → +15% ثقة
5. tf_conflict penalty: إذا تعارضت H4 و H1 → -20% ثقة
6. الهيدج يُفتح فقط بشروط صارمة مزدوجة
7. Urgency بناءً على تقدم الجلسة الحقيقي
"""
import json
import math
from datetime import datetime, timedelta
from llm_interface import get_llm


class Tamim:
    """
    محرك استراتيجي v10.1 - هيدج ذكي صارم + معادلة لوت دقيقة
    """

    # ═══ ثوابت الفريم ═══
    TF_WEIGHT = {
        "M1":  {"speed": 1.0,  "reliability": 0.55, "lot_weight": 0.10, "hold_candles": 5},
        "M5":  {"speed": 0.85, "reliability": 0.65, "lot_weight": 0.15, "hold_candles": 4},
        "M15": {"speed": 0.70, "reliability": 0.72, "lot_weight": 0.20, "hold_candles": 3},
        "H1":  {"speed": 0.50, "reliability": 0.82, "lot_weight": 0.25, "hold_candles": 2},
        "H4":  {"speed": 0.30, "reliability": 0.90, "lot_weight": 0.30, "hold_candles": 1},
    }

    # ═══ عتبات الهيدج ═══
    # يُفتح الهيدج فقط إذا تحققت شرطان في آن واحد:
    HEDGE_MIN_LOSS_PCT    = 2.0    # خسارة > 2% من الرصيد (مثال: > $200 على $10k)
    HEDGE_MIN_PRICE_MOVE  = 0.003  # حركة سعرية > 0.3% في آخر قراءة (change_1m)
    HEDGE_HEAVY_LOSS_PCT  = 4.0    # خسارة > 4% → هيدج إجباري بغض النظر عن الحركة

    def __init__(self, model_alias="strategist-model"):
        self.llm = get_llm(model_alias)
        self.CONTRACT_SIZE = 10.0
        self.PIP_VALUE     = 1.0

        # تتبع حالة الجلسة
        self.pnl_history            = []
        self.last_pnl               = 0.0
        self.loss_velocity_score    = 0.0
        self.consecutive_losses     = 0
        self._loss_velocity_cache   = "LOW"
        self._velocity_update_count = 0

    # ════════════════════════════════════════════════════════════
    #   حساب قوة الإشارة من تقارير كل الفريمات
    # ════════════════════════════════════════════════════════════
    def _compute_signal_from_tf_reports(
        self,
        tf_reports: dict,
        eyad_direction: str,
        eyad_confidence: float,
        eyad_forecast_prob: float,
        active_timeframe: str,
    ) -> dict:
        """
        يحسب قوة الإشارة المركبة من تقارير جميع الفريمات.

        الوزن حسب الدور:
          H4  (macro_trend):   0.30
          H1  (primary_trend): 0.25
          M15 (short_trend):   0.20
          M5  (entry_timing):  0.15
          M1  (entry_timing):  0.10

        المخرجات:
          composite_confidence: قوة إجمالية مرجحة
          tf_alignment_bonus:   +0.15 إذا H4 و H1 متوافقان
          tf_conflict_penalty:  -0.20 إذا H4 و H1 متعارضان
          trend_strength:       قوة الاتجاه (H4+H1 فقط)
          timing_strength:      قوة توقيت الدخول (M15+M5+M1)
          active_tf_boost:      +0.05 إذا كان الفريم النشط في صالح الاتجاه
        """
        if not tf_reports:
            tf_params = self.TF_WEIGHT.get(active_timeframe, self.TF_WEIGHT["M5"])
            base_signal = eyad_confidence * eyad_forecast_prob * tf_params["reliability"]
            return {
                "composite_confidence": max(0.01, min(1.0, base_signal)),
                "trend_strength":       eyad_confidence,
                "timing_strength":      eyad_forecast_prob,
                "tf_alignment_bonus":   0.0,
                "tf_conflict_penalty":  0.0,
                "active_tf_boost":      0.0,
                "tf_breakdown":         {},
            }

        composite = 0.0
        weight_sum = 0.0
        tf_breakdown = {}

        for tf, params in self.TF_WEIGHT.items():
            rep = tf_reports.get(tf, {})
            if not rep or rep.get("final_direction") in ("OFFLINE", None):
                continue

            tf_dir  = rep.get("final_direction", "NEUTRAL")
            tf_conf = float(rep.get("final_confidence", 0.0))
            w       = params["lot_weight"]
            reli    = params["reliability"]

            # مساهمة الفريم: ثقة × موثوقية × توافق مع الاتجاه الإجمالي
            if tf_dir == eyad_direction:
                contribution = tf_conf * reli * w
            elif tf_dir == "NEUTRAL":
                contribution = tf_conf * reli * w * 0.5
            else:
                # عكس الاتجاه → يُقلل من الثقة
                contribution = -tf_conf * reli * w * 0.3

            composite  += contribution
            weight_sum += w

            tf_breakdown[tf] = {
                "direction":    tf_dir,
                "confidence":   round(tf_conf, 3),
                "contribution": round(contribution, 4),
                "weight":       w,
                "aligned":      tf_dir == eyad_direction,
            }

        if weight_sum > 0:
            composite /= weight_sum

        # ── Trend Strength (H4 + H1 فقط) ─────────────────────
        h4_rep = tf_reports.get("H4", {})
        h1_rep = tf_reports.get("H1", {})
        h4_dir = h4_rep.get("final_direction", "NEUTRAL")
        h1_dir = h1_rep.get("final_direction", "NEUTRAL")
        h4_conf = float(h4_rep.get("final_confidence", 0.0))
        h1_conf = float(h1_rep.get("final_confidence", 0.0))
        trend_strength = (h4_conf * 0.55 + h1_conf * 0.45)

        # ── Timing Strength (M15 + M5 + M1) ──────────────────
        m15_conf = float(tf_reports.get("M15", {}).get("final_confidence", 0.0))
        m5_conf  = float(tf_reports.get("M5",  {}).get("final_confidence", 0.0))
        m1_conf  = float(tf_reports.get("M1",  {}).get("final_confidence", 0.0))
        timing_strength = (m15_conf * 0.45 + m5_conf * 0.35 + m1_conf * 0.20)

        # ── Alignment Bonus / Conflict Penalty ────────────────
        alignment_bonus   = 0.0
        conflict_penalty  = 0.0

        if h4_dir not in ("NEUTRAL", "OFFLINE") and h1_dir not in ("NEUTRAL", "OFFLINE"):
            if h4_dir == h1_dir == eyad_direction:
                alignment_bonus = 0.15   # H4 و H1 متوافقان مع الاتجاه
            elif h4_dir != h1_dir:
                conflict_penalty = 0.20  # H4 و H1 متعارضان

        # ── Active TF Boost ───────────────────────────────────
        active_rep = tf_reports.get(active_timeframe, {})
        active_tf_boost = 0.05 if active_rep.get("final_direction") == eyad_direction else 0.0

        # ── Final Composite ───────────────────────────────────
        final = max(0.01, min(1.0, composite + alignment_bonus - conflict_penalty + active_tf_boost))

        return {
            "composite_confidence": round(final, 3),
            "trend_strength":       round(trend_strength, 3),
            "timing_strength":      round(timing_strength, 3),
            "tf_alignment_bonus":   round(alignment_bonus, 3),
            "tf_conflict_penalty":  round(conflict_penalty, 3),
            "active_tf_boost":      round(active_tf_boost, 3),
            "tf_breakdown":         tf_breakdown,
        }

    # ════════════════════════════════════════════════════════════
    #   بناء نص ملخص الفريمات للـ prompt
    # ════════════════════════════════════════════════════════════
    def _build_tf_summary_text(self, tf_reports: dict, eyad_direction: str) -> str:
        """يبني نص موجز لكل فريم للإدراج في الـ LLM prompt."""
        if not tf_reports:
            return "  [No timeframe data available]"
        lines = []
        for tf in ["H4", "H1", "M15", "M5", "M1"]:
            rep = tf_reports.get(tf, {})
            if not rep:
                lines.append(f"  {tf}: N/A")
                continue
            direction  = rep.get("final_direction", "?")
            confidence = rep.get("final_confidence", 0.0)
            role       = rep.get("role", "?")
            rsi        = rep.get("rsi", 0.0)
            trend      = rep.get("trend", "?")
            atr        = rep.get("atr", 0.0)
            key_signal = rep.get("key_signal", "")
            aligned    = "✓" if direction == eyad_direction else ("✗" if direction not in ("NEUTRAL", "OFFLINE") else "~")
            lines.append(
                f"  {tf} [{role}]: {direction} {confidence:.0%} {aligned} | "
                f"RSI={rsi:.0f} Trend={trend} ATR={atr:.1f}"
                + (f" | {key_signal}" if key_signal else "")
            )
        return "\n".join(lines)

    # ════════════════════════════════════════════════════════════
    #   المعادلة الرياضية المعقدة لحساب حجم اللوت
    # ════════════════════════════════════════════════════════════
    def compute_lot_size(
        self,
        balance: float,
        equity: float,
        daily_target_usd: float,
        elapsed_hours: float,
        remaining_hours: float,
        eyad_direction: str,
        eyad_confidence: float,
        eyad_forecast_prob: float,
        active_timeframe: str,
        net_lots: float,
        total_open_lots: float,
        is_hedge_active: bool,
        is_hedge_order: bool,
        current_pnl: float,
        current_session_pnl: float = 0.0,
        tf_signal: dict = None,
    ) -> float:
        """
        معادلة متعددة المتغيرات لحساب اللوت:

        1) VELOCITY_NEEDED  = max(0, target - session_pnl) / remaining_hours

        2) SIGNAL_STRENGTH  = composite_confidence من tf_reports (جميع الفريمات)
           - H4+H1 aligned bonus: +15%
           - H4/H1 conflict penalty: -20%
           - إذا لا tf_reports → يستخدم: confidence × forecast_prob × tf_reliability

        3) KELLY_FRACTION   = Half-Kelly محدود بين [0.025, 0.15]

        4) URGENCY_MULTIPLIER = min(1.5, max(0.7, sqrt(velocity_ratio))

        5) TREND_MULTIPLIER: قوة H4+H1 تُعدّل الحجم (0.8 → 1.2)

        6) HEDGE_DISCOUNT   = 0.5 إذا الهيدج مفعل

        7) EXPOSURE_BRAKE   = max(0.3, 1 - (total_open_lots / max_allowed_lots))

        8) DRAWDOWN_BRAKE   = max(0.2, 1 - (drawdown_pct / 8))

        FINAL:
        lot = BASE_LOT × kelly × urgency × trend_mult × hedge_disc × exposure_brake × dd_brake
        """
        elapsed_hours   = max(0.05, elapsed_hours)
        remaining_hours = max(0.05, remaining_hours)
        balance         = max(1.0, balance)
        equity          = max(0.01, equity)

        # ── المعاملات الأساسية ──────────────────────────────────
        tf_params        = self.TF_WEIGHT.get(active_timeframe, self.TF_WEIGHT["M5"])
        tf_reli          = tf_params["reliability"]
        max_allowed_lots = 1.5

        # ── 1) Velocity Needed ─────────────────────────────────
        progress_pnl       = max(0.0, current_session_pnl)
        remaining_target   = max(0.0, daily_target_usd - progress_pnl)
        velocity_needed    = remaining_target / remaining_hours
        hourly_base_target = daily_target_usd / 24.0

        # ── 2) Signal Strength (من tf_reports أو fallback) ─────
        dir_mult = 1.0 if eyad_direction in ("BULLISH", "BEARISH") else 0.4

        if tf_signal and tf_signal.get("composite_confidence", 0) > 0:
            # استخدام القوة المركبة من جميع الفريمات
            signal_strength = tf_signal["composite_confidence"] * dir_mult
        else:
            # fallback: الطريقة القديمة
            signal_strength = eyad_confidence * eyad_forecast_prob * tf_reli * dir_mult

        signal_strength = max(0.01, min(1.0, signal_strength))

        # ── 3) Kelly Fraction ──────────────────────────────────
        reward_risk    = 1.8
        kelly_raw      = signal_strength - ((1.0 - signal_strength) / reward_risk)
        kelly_fraction = max(0.025, min(0.15, kelly_raw)) * 0.5   # Half-Kelly محافظ

        # ── 4) Urgency Multiplier (نطاق ضيق: 0.7 → 1.5) ───────
        if hourly_base_target > 0 and hourly_base_target < velocity_needed:
            urgency_ratio = velocity_needed / hourly_base_target
        else:
            urgency_ratio = 1.0   # لا urgency إضافية إذا كنا على المسار
        urgency_mult = min(1.5, max(0.7, math.sqrt(max(1.0, urgency_ratio))))

        # ── 5) Hedge Discount ──────────────────────────────────
        if is_hedge_order:
            # حجم الهيدج = نسبة من التعرض الصافي فقط
            # لا يتجاوز abs(net_lots) × 1.2 لتغطية التعرض
            exposure = abs(net_lots)
            if exposure < 0.001:
                return 0.01   # لا مركز → لا هيدج
            hedge_ratio = min(1.2, 0.5 + (abs(current_pnl) / max(balance * 0.02, 1.0)) * 0.1)
            # lot_hedge = exposure × ratio (لا يتجاوز exposure × 1.2)
            hedge_lot   = round(min(exposure * 1.2, max(0.01, exposure * hedge_ratio)), 2)
            return hedge_lot   # نُرجع مباشرة لأن المنطق مختلف
        else:
            hedge_disc = 0.50 if is_hedge_active else 1.0

        # ── 6) Exposure Brake ──────────────────────────────────
        exposure_brake = max(0.30, 1.0 - (total_open_lots / max_allowed_lots))

        # ── 7) Drawdown Brake ──────────────────────────────────
        drawdown_pct = max(0.0, (balance - equity) / balance * 100.0)
        dd_brake     = max(0.20, 1.0 - (drawdown_pct / 8.0))

        # ── BASE LOT (1% من الرصيد لكل $100) ─────────────────
        base_lot = balance * 0.01 / 100.0   # ~ 0.01 لكل $100
        base_lot = max(0.01, base_lot)

        # ── FINAL COMPUTATION ──────────────────────────────────
        lot = base_lot * kelly_fraction * urgency_mult * hedge_disc * exposure_brake * dd_brake

        # Clamp
        min_lot = 0.01
        max_lot = min(0.20, balance * 0.002 / 10.0)   # لا يتجاوز 0.2% من الرصيد
        max_lot = max(min_lot, max_lot)
        lot     = round(max(min_lot, min(max_lot, lot)), 2)

        return lot

    # ════════════════════════════════════════════════════════════
    #   حساب سرعة الخسارة (مُحسَّن - أقل حساسية)
    # ════════════════════════════════════════════════════════════
    def _update_loss_velocity(self, current_pnl: float) -> str:
        """
        يحسب سرعة الخسارة فقط بناءً على تراكم حقيقي،
        لا يُعيد HIGH/CRITICAL من تغييرات صغيرة ($1-$5).
        """
        self.pnl_history.append(current_pnl)
        if len(self.pnl_history) > 20:
            self.pnl_history.pop(0)

        if len(self.pnl_history) < 3:
            self.last_pnl = current_pnl
            return "LOW"

        delta = current_pnl - self.last_pnl

        # فقط اعتبار التغييرات الجوهرية (> $2)
        if delta < -2.0:
            self.loss_velocity_score += abs(delta)
            self.consecutive_losses  += 1
        elif delta > 2.0:
            # تعافٍ: تقليل velocity بشكل أسرع
            self.loss_velocity_score  = max(0.0, self.loss_velocity_score - abs(delta) * 0.6)
            self.consecutive_losses   = max(0, self.consecutive_losses - 1)
        # التغييرات < $2 تُهمل (noise)

        self.last_pnl = current_pnl

        # نافذة الـ 10 قراءات الأخيرة
        recent    = self.pnl_history[-10:]
        avg_change = (recent[-1] - recent[0]) / max(len(recent) - 1, 1)

        # عتبات أكثر تحفظاً
        if avg_change < -15.0 or self.loss_velocity_score > 120 or self.consecutive_losses >= 8:
            return "CRITICAL"
        elif avg_change < -8.0 or self.loss_velocity_score > 60  or self.consecutive_losses >= 5:
            return "HIGH"
        elif avg_change < -3.0 or self.loss_velocity_score > 25  or self.consecutive_losses >= 3:
            return "MEDIUM"
        return "LOW"

    # ════════════════════════════════════════════════════════════
    #   تحليل اتجاه السعر مقابل المركز
    # ════════════════════════════════════════════════════════════
    def _price_vs_position(self, net_lots: float, price_change_1m: float, current_pnl: float) -> dict:
        pos_type = "SHORT" if net_lots < -0.001 else "LONG" if net_lots > 0.001 else "NEUTRAL"

        if pos_type == "NEUTRAL":
            return {"is_against": False, "severity": "NONE", "counter": None, "pos_type": pos_type,
                    "price_dir": "FLAT", "magnitude": 0.0}

        # عتبة أعلى: > 0.3% حركة حقيقية
        price_dir = "UP" if price_change_1m > 0.003 else "DOWN" if price_change_1m < -0.003 else "FLAT"
        magnitude = abs(price_change_1m) * 100.0

        is_against = (pos_type == "SHORT" and price_dir == "UP") or \
                     (pos_type == "LONG"  and price_dir == "DOWN")

        severity = "NONE"
        if is_against:
            if magnitude > 0.50:    severity = "CRITICAL"   # > 0.5% حركة
            elif magnitude > 0.25:  severity = "HIGH"       # > 0.25%
            elif magnitude > 0.10:  severity = "MEDIUM"     # > 0.1%
            else:                   severity = "LOW"

        counter = "BUY" if pos_type == "SHORT" else "SELL" if pos_type == "LONG" else None

        return {
            "is_against": is_against,
            "severity":   severity,
            "counter":    counter,
            "pos_type":   pos_type,
            "price_dir":  price_dir,
            "magnitude":  round(magnitude, 4),
        }

    # ════════════════════════════════════════════════════════════
    #   هل يجب فتح هيدج؟ (شروط صارمة مزدوجة)
    # ════════════════════════════════════════════════════════════
    def _needs_hedge(
        self,
        net_lots: float,
        current_pnl: float,
        loss_velocity: str,
        price_analysis: dict,
        balance: float,
        total_positions: int,
        max_total_positions: int,
    ) -> tuple:
        """
        Returns (should_hedge: bool, urgency: str, reasons: list)

        الشروط الصارمة للهيدج (يجب توافر الشرط الأول + أحد الباقية):

        شرط أساسي إلزامي:
          • يوجد مركز صافي (net_lots ≠ 0)

        شرط إضافي (أحدها يكفي):
          أ) خسارة > HEDGE_HEAVY_LOSS_PCT% من الرصيد (هيدج إجباري)
          ب) (خسارة > HEDGE_MIN_LOSS_PCT% من الرصيد) AND (حركة سعرية > HEDGE_MIN_PRICE_MOVE ضد المركز)

        ما لا يُفعّل الهيدج وحده:
          - Loss velocity فقط
          - Urgency CRITICAL فقط
          - severity LOW/MEDIUM بدون خسارة
        """
        reasons  = []
        urgency  = "NONE"

        # شرط أساسي: يجب أن يكون هناك مركز صافي
        if abs(net_lots) < 0.001:
            return False, "NONE", []

        severity   = price_analysis.get("severity", "NONE")
        is_against = price_analysis.get("is_against", False)
        magnitude  = price_analysis.get("magnitude", 0.0)   # % حركة

        loss_pct = abs(current_pnl) / max(balance, 1.0) * 100.0 if current_pnl < 0 else 0.0

        # ── الشرط الإجباري: خسارة ثقيلة جداً ──────────────────
        if loss_pct >= self.HEDGE_HEAVY_LOSS_PCT:
            reasons.append(f"HEAVY LOSS {loss_pct:.1f}%  (>= {self.HEDGE_HEAVY_LOSS_PCT}%)")
            urgency = "CRITICAL"

        # ── الشرط المزدوج: خسارة + حركة سعرية حقيقية ──────────
        elif (loss_pct >= self.HEDGE_MIN_LOSS_PCT and
              is_against and magnitude >= self.HEDGE_MIN_PRICE_MOVE * 100):
            reasons.append(f"Loss {loss_pct:.1f}% + Price {magnitude:.2f}% against {price_analysis['pos_type']}")
            if severity == "CRITICAL":
                urgency = "CRITICAL"
            elif severity in ("HIGH", "MEDIUM"):
                urgency = "HIGH"
            else:
                urgency = "MEDIUM"

        # ── إضافي: خسارة ثقيلة مع loss velocity CRITICAL ───────
        elif (loss_pct >= self.HEDGE_MIN_LOSS_PCT * 1.5 and
              loss_velocity == "CRITICAL"):
            reasons.append(f"Loss {loss_pct:.1f}% + Velocity CRITICAL")
            urgency = "HIGH"

        should_hedge = len(reasons) > 0
        return should_hedge, urgency, reasons

    # ════════════════════════════════════════════════════════════
    #   منطق إغلاق الصفقات العكسية الذكي
    # ════════════════════════════════════════════════════════════
    def _should_close_hedge(
        self,
        buy_lots: float,
        sell_lots: float,
        buy_count: int,
        sell_count: int,
        total_pnl: float,
        current_price: float,
        is_hedge_active: bool,
        balance: float,
        daily_target_usd: float,
    ) -> dict:
        """
        إغلاق الهيدج مع الصفقات الأصلية عند:
        1. PnL إيجابي كافٍ (> profit_threshold)
        2. السعر عاد لصالح المركز الأصلي
        """
        if not is_hedge_active:
            return {"should_close": False, "reason": "No hedge active"}

        has_both = buy_lots > 0.005 and sell_lots > 0.005
        if not has_both:
            return {"should_close": False, "reason": "Single direction only"}

        # عتبة الربح: الأكبر من $10 أو 0.5% من الرصيد
        profit_threshold = max(10.0, balance * 0.005)

        if total_pnl >= profit_threshold:
            return {
                "should_close": True,
                "close_type":   "PAIR",
                "reason":       f"Hedge profit locked: ${total_pnl:.2f} (>= ${profit_threshold:.2f})",
            }

        return {"should_close": False, "reason": "Monitoring hedge"}

    # ════════════════════════════════════════════════════════════
    #   الدالة الرئيسية للقرار
    # ════════════════════════════════════════════════════════════
    def decide(
        self,
        market_snapshot,
        account_state,
        active_chains,
        config_params=None,
        memory_context="",
        market_direction="NEUTRAL",
        confidence=0.5,
        atr_value=100,
        price_change_1m=0.0,
        eyad_report: dict = None,
    ):
        """
        الدالة الرئيسية للقرار v10.1
        eyad_report: dict كامل من Eyad
        """
        cp = config_params or {}

        # ── استخراج البيانات ────────────────────────────────────
        balance  = float(account_state.get("balance", 1000)) if isinstance(account_state, dict) else 1000.0
        equity   = float(account_state.get("equity", balance)) if isinstance(account_state, dict) else balance
        positions = account_state.get("positions", {}) if isinstance(account_state, dict) else {}

        buy_count    = positions.get("buy_count", 0)
        sell_count   = positions.get("sell_count", 0)
        total_pnl    = float(positions.get("total_pnl", 0))
        net_lots     = float(positions.get("net_lots", 0))
        buy_lots     = float(positions.get("buy_lots", 0))
        sell_lots    = float(positions.get("sell_lots", 0))
        total_count  = positions.get("count", buy_count + sell_count)
        total_open_lots = buy_lots + sell_lots

        # ── إياد ────────────────────────────────────────────────
        if eyad_report and isinstance(eyad_report, dict):
            eyad_direction  = eyad_report.get("direction", market_direction)
            eyad_confidence = float(eyad_report.get("prediction_confidence", confidence))
            eyad_forecast_p = float(eyad_report.get("forecast_probability", confidence))
            active_tf       = eyad_report.get("active_timeframe", "M5")
            tf_reports      = eyad_report.get("tf_reports", {})
        else:
            eyad_direction  = market_direction
            eyad_confidence = float(confidence)
            eyad_forecast_p = float(confidence)
            active_tf       = cp.get("active_timeframe", "M5")
            tf_reports      = {}

        # ── حساب قوة الإشارة المركبة من كل الفريمات ────────────
        tf_signal = self._compute_signal_from_tf_reports(
            tf_reports=tf_reports,
            eyad_direction=eyad_direction,
            eyad_confidence=eyad_confidence,
            eyad_forecast_prob=eyad_forecast_p,
            active_timeframe=active_tf,
        )

        # ── معاملات الضبط ────────────────────────────────────────
        max_net        = float(cp.get("max_net_lots", 0.5))
        max_total_pos  = int(cp.get("max_total_positions", 8))
        min_conf       = float(cp.get("min_confidence_for_action", 0.55))

        # ── جلسة ─────────────────────────────────────────────────
        session_metrics  = cp.get("session_metrics", {})
        elapsed_hours    = float(session_metrics.get("elapsed_hours", 0.1))
        remaining_hours  = float(session_metrics.get("remaining_hours", 23.9))
        daily_target     = float(session_metrics.get("daily_target_usd", balance * 0.02))
        # PnL الجلسة الحالية (منفصل عن total_pnl للصفقات المفتوحة)
        session_pnl      = float(session_metrics.get("session_realized_pnl", 0.0))

        # ── سرعة الخسارة (مُخففة) ────────────────────────────────
        loss_velocity = self._update_loss_velocity(total_pnl)

        # ── تحليل السعر مقابل المركز ─────────────────────────────
        price_analysis = self._price_vs_position(net_lots, price_change_1m, total_pnl)

        # ── هل الهيدج مفعل؟ ──────────────────────────────────────
        is_hedge_active = buy_lots > 0.005 and sell_lots > 0.005

        # ── هل يجب إغلاق الهيدج؟ ────────────────────────────────
        hedge_close = self._should_close_hedge(
            buy_lots, sell_lots, buy_count, sell_count,
            total_pnl, 0.0, is_hedge_active, balance, daily_target
        )
        if hedge_close["should_close"]:
            return {
                "action": "CLOSE_PAIR",
                "params": {"close_type": hedge_close.get("close_type", "PAIR")},
                "logic_reasoning": f"🔒 {hedge_close['reason']}",
            }

        # ── هل يجب فتح هيدج؟ (شروط صارمة) ─────────────────────
        need_hedge, hedge_urgency, hedge_reasons = self._needs_hedge(
            net_lots, total_pnl, loss_velocity, price_analysis,
            balance, total_count, max_total_pos
        )

        # ── حساب حجم اللوت الهيدج ───────────────────────────────
        if need_hedge:
            hedge_lot = self.compute_lot_size(
                balance=balance,
                equity=equity,
                daily_target_usd=daily_target,
                elapsed_hours=elapsed_hours,
                remaining_hours=remaining_hours,
                eyad_direction=eyad_direction,
                eyad_confidence=eyad_confidence,
                eyad_forecast_prob=eyad_forecast_p,
                active_timeframe=active_tf,
                net_lots=net_lots,
                total_open_lots=total_open_lots,
                is_hedge_active=is_hedge_active,
                is_hedge_order=True,
                current_pnl=total_pnl,
                current_session_pnl=session_pnl,
                tf_signal=tf_signal,
            )
        else:
            hedge_lot = 0.01

        # ── حساب حجم اللوت الدخول ───────────────────────────────
        entry_lot = self.compute_lot_size(
            balance=balance,
            equity=equity,
            daily_target_usd=daily_target,
            elapsed_hours=elapsed_hours,
            remaining_hours=remaining_hours,
            eyad_direction=eyad_direction,
            eyad_confidence=eyad_confidence,
            eyad_forecast_prob=eyad_forecast_p,
            active_timeframe=active_tf,
            net_lots=net_lots,
            total_open_lots=total_open_lots,
            is_hedge_active=is_hedge_active,
            is_hedge_order=False,
            current_pnl=total_pnl,
            current_session_pnl=session_pnl,
            tf_signal=tf_signal,
        )

        # ── Drawdown ──────────────────────────────────────────────
        drawdown_pct = max(0.0, (balance - equity) / max(balance, 1.0) * 100.0)
        risk_level   = (
            "CRITICAL" if drawdown_pct > 5  or total_pnl < -balance * 0.05
            else "HIGH"   if drawdown_pct > 2  or total_pnl < -balance * 0.02
            else "MEDIUM" if drawdown_pct > 1  or total_pnl < -balance * 0.01
            else "LOW"
        )

        # ── Session velocity ──────────────────────────────────────
        # velocity بناءً على ما تحقق في الجلسة فعلاً
        velocity_per_hr = session_pnl / max(elapsed_hours, 0.1)
        required_per_hr = daily_target / max(remaining_hours, 0.1)
        progress_pct    = (session_pnl / daily_target * 100) if daily_target > 0 else 0

        # urgency يعتمد على نسبة velocity الفعلية / المطلوبة (لا remaining فقط)
        if remaining_hours < 1.0:
            urgency_label = "CRITICAL"
        elif session_pnl >= daily_target:
            urgency_label = "LOW"       # وصلنا الهدف
        elif velocity_per_hr >= required_per_hr * 0.8:
            urgency_label = "LOW"       # على المسار
        elif velocity_per_hr >= required_per_hr * 0.4:
            urgency_label = "MEDIUM"
        elif elapsed_hours > 0.5:       # مرت نصف ساعة بدون تقدم
            urgency_label = "HIGH"
        else:
            urgency_label = "MEDIUM"    # بداية الجلسة

        # ── طباعة التقرير ────────────────────────────────────────
        tf_summary = self._build_tf_summary_text(tf_reports, eyad_direction)
        composite_conf = tf_signal.get("composite_confidence", eyad_confidence)
        trend_str      = tf_signal.get("trend_strength", 0.0)
        timing_str     = tf_signal.get("timing_strength", 0.0)
        align_bonus    = tf_signal.get("tf_alignment_bonus", 0.0)
        conflict_pen   = tf_signal.get("tf_conflict_penalty", 0.0)

        print(f"""
╔═══════════════════════════════════════════════════════════════════════════╗
║                    TAMIM MATHEMATICAL ANALYSIS v10.2                       ║
╠═══════════════════════════════════════════════════════════════════════════╣
║  💰 Balance: ${balance:>10,.2f}  |  Equity: ${equity:>10,.2f}             ║
║  📊 NET: {net_lots:>+.2f} lots  |  BUY: {buy_lots:.2f}  |  SELL: {sell_lots:.2f}   ║
║  💸 PnL: ${total_pnl:>+9,.2f}  |  Risk: {risk_level:<8}                  ║
║  🎯 Target: ${daily_target:>8,.2f}/day  |  Elapsed: {elapsed_hours:.1f}h / {remaining_hours:.1f}h rem ║
║  ⚡ Velocity: ${velocity_per_hr:>+7.2f}/h  |  Required: ${required_per_hr:>7.2f}/h          ║
║  📈 Progress: {progress_pct:>5.1f}%  |  Urgency: {urgency_label:<8}               ║
║  🧠 EYAD: {eyad_direction:<8} conf={eyad_confidence:.2f}  fp={eyad_forecast_p:.2f}  tf={active_tf}    ║
║  🔗 Composite: {composite_conf:.2f}  Trend: {trend_str:.2f}  Timing: {timing_str:.2f}  Align: {align_bonus:+.2f}  Conflict: {conflict_pen:+.2f} ║
║  🔢 Computed LOT (entry): {entry_lot:.2f}  |  LOT (hedge): {hedge_lot:.2f}          ║
║  🛡️ Hedge Active: {str(is_hedge_active):<5}  |  Loss Velocity: {loss_velocity:<8}        ║
║  📉 Price vs Pos: {price_analysis['severity']:<8}  |  Counter: {str(price_analysis['counter']):<4}   ║
╠═══════════════════════════════════════════════════════════════════════════╣
║  📐 TIMEFRAME BREAKDOWN (EYAD → TAMIM):                                    ║
{tf_summary}
╚═══════════════════════════════════════════════════════════════════════════╝""")

        # ════════════════════════════════════════════════════════
        #   شجرة القرار
        # ════════════════════════════════════════════════════════

        # P0: إغلاق إجباري عند خسارة كارثية
        # فقط عند تجاوز max_dd_pct (من settings) أو 8% كحد أقصى صارم
        max_dd = float(cp.get("max_dd_pct", 8.0))
        if total_pnl < -balance * (max_dd / 100.0) or drawdown_pct > max_dd:
            return {
                "action": "CLOSE_ALL",
                "params": {},
                "logic_reasoning": f"🚨 EMERGENCY CLOSE: PnL=${total_pnl:.2f} | DD={drawdown_pct:.2f}%",
            }

        # P1: هيدج عاجل - فقط بشروط صارمة
        if need_hedge and price_analysis["counter"]:
            counter_dir = price_analysis["counter"]
            print(f"[+] 🛡️ HEDGE TRIGGER [{hedge_urgency}]: {counter_dir} {hedge_lot:.2f} lots | " + " | ".join(hedge_reasons))
            return {
                "action": "OPEN_CHAIN",
                "params": {
                    "order_type": counter_dir,
                    "lot_size":   hedge_lot,
                    "chain_id":   "MASTER_CHAIN",
                    "is_hedge":   True,
                },
                "logic_reasoning": f"🛡️ HEDGE [{hedge_urgency}] {counter_dir} {hedge_lot:.2f} | " + " | ".join(hedge_reasons[:2]),
            }

        # P1b: هيدج عاجل بدون حركة سعرية - فقط بخسارة ثقيلة
        if need_hedge and not price_analysis["counter"]:
            # حدد الاتجاه العكسي من المركز الصافي
            if net_lots > 0.001:
                counter = "SELL"
            elif net_lots < -0.001:
                counter = "BUY"
            else:
                counter = None
            if counter:
                print(f"[+] 🛡️ HEDGE TRIGGER [{hedge_urgency}]: {counter} {hedge_lot:.2f} lots | " + " | ".join(hedge_reasons))
                return {
                    "action": "OPEN_CHAIN",
                    "params": {
                        "order_type": counter,
                        "lot_size":   hedge_lot,
                        "chain_id":   "MASTER_CHAIN",
                        "is_hedge":   True,
                    },
                    "logic_reasoning": f"🛡️ HEDGE [{hedge_urgency}] {counter} {hedge_lot:.2f} | " + " | ".join(hedge_reasons[:2]),
                }

        # P2: إغلاق زوج ربح
        profit_lock_threshold = max(15.0, daily_target * 0.15)
        if total_pnl > profit_lock_threshold and total_count > 0:
            return {
                "action": "CLOSE_PAIR",
                "params": {"close_type": "PROFIT_LOCK"},
                "logic_reasoning": f"💰 PROFIT LOCK: ${total_pnl:.2f} | {progress_pct:.1f}% of target",
            }

        # P3: حد الصفقات المفتوحة (فقط للدخولات الجديدة، ليس الهيدج)
        if total_count >= max_total_pos:
            return {
                "action": "WAIT",
                "params": {},
                "logic_reasoning": f"🚫 MAX POSITIONS ({total_count}/{max_total_pos}) - monitoring...",
            }

        # P4: دخول مبدئي (لا يوجد أي مركز)
        if abs(net_lots) < 0.001 and total_count == 0:
            if eyad_direction in ("BULLISH", "BEARISH") and eyad_confidence >= min_conf:
                order_type = "BUY" if eyad_direction == "BULLISH" else "SELL"
                return {
                    "action": "OPEN_CHAIN",
                    "params": {"order_type": order_type, "lot_size": entry_lot, "chain_id": "MASTER_CHAIN"},
                    "logic_reasoning": f"📍 INITIAL {order_type} {entry_lot:.2f} | {eyad_direction} {eyad_confidence:.0%} | {active_tf}",
                }
            return {
                "action": "WAIT",
                "params": {},
                "logic_reasoning": f"⏳ Awaiting strong signal | conf={eyad_confidence:.2f} < min={min_conf:.2f}",
            }

        # P5: إضافة للمركز الرابح (Pyramid) - فقط عند ربح حقيقي وبدون هيدج
        if total_pnl > 20.0 and not is_hedge_active and eyad_confidence >= min_conf:
            if eyad_direction == "BULLISH" and net_lots > 0 and net_lots < max_net * 0.7:
                add_lot = round(entry_lot * 0.5, 2)
                return {
                    "action": "OPEN_CHAIN",
                    "params": {"order_type": "BUY", "lot_size": max(0.01, add_lot), "chain_id": "MASTER_CHAIN"},
                    "logic_reasoning": f"📈 PYRAMID BUY {add_lot:.2f} | PnL=${total_pnl:.2f} | {eyad_direction}",
                }
            elif eyad_direction == "BEARISH" and net_lots < 0 and net_lots > -max_net * 0.7:
                add_lot = round(entry_lot * 0.5, 2)
                return {
                    "action": "OPEN_CHAIN",
                    "params": {"order_type": "SELL", "lot_size": max(0.01, add_lot), "chain_id": "MASTER_CHAIN"},
                    "logic_reasoning": f"📉 PYRAMID SELL {add_lot:.2f} | PnL=${total_pnl:.2f} | {eyad_direction}",
                }

        # P6: LLM للحالات الغامضة (فقط عند وجود مركز ولا قرار واضح)
        if total_count > 0:
            return self._ask_llm(
                net_lots, total_pnl, eyad_direction, eyad_confidence, eyad_forecast_p,
                active_tf, entry_lot, hedge_lot, is_hedge_active, loss_velocity,
                price_analysis, need_hedge, urgency_label, balance, daily_target,
                tf_reports=tf_reports, tf_signal=tf_signal,
            )

        # انتظار
        return {
            "action": "WAIT",
            "params": {},
            "logic_reasoning": f"⏳ No clear setup | EYAD={eyad_direction} {eyad_confidence:.2f}",
        }

    # ════════════════════════════════════════════════════════════
    #   استشارة LLM للحالات المعقدة
    # ════════════════════════════════════════════════════════════
    def _ask_llm(
        self, net_lots, total_pnl, eyad_direction, eyad_confidence, eyad_forecast_p,
        active_tf, entry_lot, hedge_lot, is_hedge_active, loss_velocity,
        price_analysis, need_hedge, urgency, balance, daily_target,
        tf_reports: dict = None, tf_signal: dict = None,
    ) -> dict:

        pos_type   = "SHORT" if net_lots < -0.001 else "LONG" if net_lots > 0.001 else "NEUTRAL"
        tf_summary = self._build_tf_summary_text(tf_reports or {}, eyad_direction)

        composite_conf = tf_signal.get("composite_confidence", eyad_confidence) if tf_signal else eyad_confidence
        trend_str      = tf_signal.get("trend_strength", 0.0)    if tf_signal else 0.0
        timing_str     = tf_signal.get("timing_strength", 0.0)   if tf_signal else 0.0
        align_bonus    = tf_signal.get("tf_alignment_bonus", 0.0) if tf_signal else 0.0
        conflict_pen   = tf_signal.get("tf_conflict_penalty", 0.0) if tf_signal else 0.0

        prompt = f"""
STATE:
- Position: {pos_type} {abs(net_lots):.2f} lots | PnL: ${total_pnl:+.2f}
- Hedge Active: {is_hedge_active} | Need Hedge: {need_hedge}
- Loss Velocity: {loss_velocity} | Urgency: {urgency}
- Price vs Position: {price_analysis['severity']} ({price_analysis.get('price_dir','N/A')})
- Balance: ${balance:,.2f} | Daily Target: ${daily_target:,.2f}

EYAD MULTI-TIMEFRAME ANALYSIS:
- Overall: {eyad_direction} conf={eyad_confidence:.2f} fp={eyad_forecast_p:.2f} | Active TF: {active_tf}
- Composite Signal: {composite_conf:.2f} | Trend(H4+H1): {trend_str:.2f} | Timing(M15+M5+M1): {timing_str:.2f}
- Alignment Bonus: {align_bonus:+.2f} | Conflict Penalty: {conflict_pen:+.2f}

TIMEFRAME BREAKDOWN:
{tf_summary}

LOT SIZES (pre-computed):
- Entry LOT: {entry_lot:.2f} | Hedge LOT: {hedge_lot:.2f}

RULES:
1. No SL - hedge system only
2. Hedge = open counter trade ONLY when real loss > 2% of balance AND real price movement > 0.3%
3. Close hedge WITH equivalent original positions at profit
4. If hedge is active and both sides exist → prefer WAIT until profit threshold
5. Do NOT add more positions when hedge is active (unless closing pair)
6. H4+H1 aligned → stronger trend signal; H4/H1 conflict → be cautious

RESPOND JSON ONLY:
{{"action": "OPEN_CHAIN|CLOSE_PAIR|WAIT", "params": {{"order_type": "BUY|SELL", "lot_size": 0.01, "chain_id": "MASTER_CHAIN"}}, "logic_reasoning": "brief"}}
"""
        system_instructions = """You are TAMIM v10.2 - Smart Hedge Strategist with multi-timeframe awareness.
Rules: No SL. Hedge ONLY on real loss > 2% + real price move. Use all 5 timeframes for context. Output SINGLE JSON only."""

        response = self.llm.query(prompt, system_instructions)

        if not response or not response.strip():
            return {"action": "WAIT", "params": {}, "logic_reasoning": "LLM empty - monitoring"}

        try:
            if "{" in response and "}" in response:
                json_part = response[response.find("{"):response.rfind("}") + 1]
                result    = json.loads(json_part)
                if "params" not in result:
                    result["params"] = {}
                result["params"]["chain_id"] = "MASTER_CHAIN"

                # منع الهيدج من LLM إذا لم تتحقق الشروط
                action = result.get("action", "WAIT")
                if action == "OPEN_CHAIN":
                    params = result.get("params", {})
                    is_llm_hedge = (
                        (net_lots < 0 and params.get("order_type") == "BUY") or
                        (net_lots > 0 and params.get("order_type") == "SELL")
                    )
                    if is_llm_hedge and not need_hedge:
                        return {"action": "WAIT", "params": {}, "logic_reasoning": "LLM hedge blocked - conditions not met"}

                return result
        except Exception as e:
            print(f"[!] Tamim LLM parse error: {e}")

        return {"action": "WAIT", "params": {}, "logic_reasoning": "Parse error - monitoring"}
