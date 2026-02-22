"""
╔═══════════════════════════════════════════════════════════════════════════╗
║              EYAD - ORACLE ENGINE v10.1 (CLOUD BRIDGE)                     ║
║              تحليل OHLCV متعدد الأطر + تقرير منفصل لكل فريم              ║
╚═══════════════════════════════════════════════════════════════════════════╝
"""
import json
import math
import requests
from datetime import datetime
from llm_interface import get_llm

try:
    from tools import get_market_digested
    HAS_MARKET_DATA = True
except ImportError:
    HAS_MARKET_DATA = False

# ═══ أوزان الأطر الزمنية ═══
TF_WEIGHTS = {
    "M1":  {"weight": 0.10, "label": "1-Minute",  "role": "entry_timing"},
    "M5":  {"weight": 0.15, "label": "5-Minute",  "role": "entry_timing"},
    "M15": {"weight": 0.20, "label": "15-Minute", "role": "short_trend"},
    "H1":  {"weight": 0.25, "label": "1-Hour",    "role": "primary_trend"},
    "H4":  {"weight": 0.30, "label": "4-Hour",    "role": "macro_trend"},
}

TIMEFRAMES = ["M1", "M5", "M15", "H1", "H4"]

class Eyad:
    """
    Oracle Engine v10.1 - تقرير منفصل لكل فريم + حكم إجمالي (مربوط بالسحاب)
    """

    def __init__(self, model_alias="oracle-model"):
        self.llm = get_llm(model_alias)
        self._last_digest_time = 0.0
        self._cached_digest    = None
        self._cache_ttl        = 60   

    # ════════════════════════════════════════════════════════════
    #   تحليل فريم واحد → إشارة + ثقة رياضية
    # ════════════════════════════════════════════════════════════
    def _analyze_single_tf(self, tf: str, tf_data: dict, weight: float) -> dict:
        rsi   = tf_data.get("rsi", 50.0)
        trend = tf_data.get("trend", "FLAT")
        bb    = tf_data.get("bb_pos", "MID")
        vol   = tf_data.get("volatility", "LOW")
        phys  = tf_data.get("physical_sanity", "FLAT")
        atr   = float(tf_data.get("atr", 0.0))
        price = float(tf_data.get("price", 0.0))
        macd  = tf_data.get("macd_signal", "FLAT")   
        series = tf_data.get("price_series", [])

        bull = 0.0
        bear = 0.0

        if rsi < 25:    bull += 0.40
        elif rsi < 35:  bull += 0.25
        elif rsi < 45:  bull += 0.10
        elif rsi > 75:  bear += 0.40
        elif rsi > 65:  bear += 0.25
        elif rsi > 55:  bear += 0.10

        if trend == "UP":       bull += 0.30
        elif trend == "DOWN":   bear += 0.30
        elif trend == "FLAT":   pass  

        if bb == "BOTTOM":      bull += 0.20
        elif bb == "TOP":       bear += 0.20
        elif bb == "LOWER_MID": bull += 0.08
        elif bb == "UPPER_MID": bear += 0.08

        if phys == "VERTICAL_ROCKET":  bull += 0.15
        elif phys == "FREE_FALL":      bear += 0.15
        elif phys == "STRONG_UP":      bull += 0.08
        elif phys == "STRONG_DOWN":    bear += 0.08

        if macd == "BULLISH_CROSS":    bull += 0.12
        elif macd == "BEARISH_CROSS":  bear += 0.12
        elif macd == "BULLISH":        bull += 0.06
        elif macd == "BEARISH":        bear += 0.06

        if vol == "HIGH":
            bull *= 1.12
            bear *= 1.12
        elif vol == "EXTREME":
            bull *= 1.20
            bear *= 1.20

        velocity_pct = 0.0
        if series and len(series) >= 2 and series[0] > 0:
            velocity_pct = (series[-1] - series[0]) / series[0] * 100

        if velocity_pct > 0.5:   bull += 0.10
        elif velocity_pct < -0.5: bear += 0.10

        net = bull - bear
        if net > 0.08:
            direction = "BULLISH"
            confidence = round(min(0.93, 0.50 + net * 1.15), 3)
        elif net < -0.08:
            direction = "BEARISH"
            confidence = round(min(0.93, 0.50 + abs(net) * 1.15), 3)
        else:
            direction = "NEUTRAL"
            confidence = round(0.40 + abs(net) * 0.5, 3)

        atr_pct = round((atr / price * 100) if price > 0 else 0.0, 4)

        return {
            "timeframe":    tf,
            "role":         TF_WEIGHTS[tf]["role"],
            "direction":    direction,
            "confidence":   confidence,
            "bull_score":   round(bull, 3),
            "bear_score":   round(bear, 3),
            "net_score":    round(net, 4),
            "rsi":          round(rsi, 1),
            "trend":        trend,
            "bb_pos":       bb,
            "volatility":   vol,
            "atr":          round(atr, 4),
            "atr_pct":      atr_pct,
            "velocity_pct": round(velocity_pct, 4),
            "weight":       weight,
        }

    # ════════════════════════════════════════════════════════════
    #   تحليل جميع الأطر → تقارير منفصلة + درجة إجمالية
    # ════════════════════════════════════════════════════════════
    def _analyze_all_timeframes(self, digest: dict) -> dict:
        tf_reports   = {}
        bull_total   = 0.0
        bear_total   = 0.0
        weight_total = 0.0
        atr_values   = []

        for tf, meta in TF_WEIGHTS.items():
            tf_data = digest.get(tf)
            if not tf_data or tf_data == "Offline" or not isinstance(tf_data, dict):
                tf_reports[tf] = {
                    "timeframe":  tf,
                    "direction":  "OFFLINE",
                    "confidence": 0.0,
                    "role":       meta["role"],
                    "weight":     meta["weight"],
                }
                continue

            report = self._analyze_single_tf(tf, tf_data, meta["weight"])
            tf_reports[tf] = report

            if report["direction"] != "NEUTRAL":
                w = meta["weight"]
                if report["direction"] == "BULLISH":
                    bull_total += report["bull_score"] * w
                else:
                    bear_total += report["bear_score"] * w
            weight_total += meta["weight"]

            if report["atr"] > 0:
                atr_values.append(report["atr"])

        if weight_total > 0:
            bull_total /= weight_total
            bear_total /= weight_total

        net_score = bull_total - bear_total
        avg_atr   = sum(atr_values) / len(atr_values) if atr_values else 0.0

        if net_score > 0.08:
            pre_direction  = "BULLISH"
            pre_confidence = round(min(0.95, 0.50 + net_score * 1.2), 3)
        elif net_score < -0.08:
            pre_direction  = "BEARISH"
            pre_confidence = round(min(0.95, 0.50 + abs(net_score) * 1.2), 3)
        else:
            pre_direction  = "NEUTRAL"
            pre_confidence = round(0.40 + abs(net_score) * 0.5, 3)

        directions = [r["direction"] for r in tf_reports.values() if r["direction"] not in ("NEUTRAL", "OFFLINE")]
        alignment  = "ALIGNED" if len(set(directions)) <= 1 else "MIXED"

        best_tf    = "M5"
        best_score = -1.0
        for tf, rep in tf_reports.items():
            if rep.get("direction") == "OFFLINE":
                continue
            activity = rep.get("atr_pct", 0.0) * 0.6 + abs(rep.get("velocity_pct", 0.0)) * 0.4
            if activity > best_score:
                best_score = activity
                best_tf    = tf

        return {
            "tf_reports":     tf_reports,
            "pre_direction":  pre_direction,
            "pre_confidence": pre_confidence,
            "bull_score":     round(bull_total, 4),
            "bear_score":     round(bear_total, 4),
            "net_score":      round(net_score, 4),
            "avg_atr":        round(avg_atr, 4),
            "active_tf":      best_tf,
            "alignment":      alignment,
        }

    # ════════════════════════════════════════════════════════════
    #   الدالة الرئيسية للتحليل (تم ربطها بالجسر السحابي)
    # ════════════════════════════════════════════════════════════
    def analyze(self, symbol, compressed_snapshot_json, config_params=None, memory_context=""):
        """
        تحليل السوق:
        1. استدعاء السحاب (Hugging Face) لجلب القرار النهائي للذكاء الاصطناعي.
        2. في حال فشل السحاب، يتم تفعيل التحليل الرياضي المحلي كخطة طوارئ.
        """
        import time

        # ── 1. محاولة عبور الجسر السحابي ─────────────────────────────────
        try:
            cloud_url = "https://jad5-the-triplet-v10.hf.space/get_signal"
            # تمرير الرمز في حال كان السيرفر يدعم تحليل رموز متعددة
            response = requests.get(f"{cloud_url}?symbol={symbol.replace('/', '_')}", timeout=15)
            
            if response.status_code == 200:
                cloud_data = response.json()
                if "direction" in cloud_data:
                    return cloud_data
        except Exception as e:
            print(f"[!] Cloud Bridge Failed: {e} - Using Local Math Fallback")

        # ── 2. خطة الطوارئ المحلية (التحليل الرياضي) ─────────────────────
        digest_dict = None
        now = time.time()
        
        if HAS_MARKET_DATA:
            if self._cached_digest is None or (now - self._last_digest_time) > self._cache_ttl:
                try:
                    raw_digest             = get_market_digested(symbol)
                    digest_dict            = json.loads(raw_digest)
                    self._cached_digest    = digest_dict
                    self._last_digest_time = now
                except Exception as e:
                    print(f"[!] Eyad Local: get_market_digested failed: {e}")
                    digest_dict = self._cached_digest
            else:
                digest_dict = self._cached_digest

        analysis    = None
        tf_reports  = {}
        active_tf   = "M5"
        avg_atr     = 0.0
        alignment   = "UNKNOWN"

        if digest_dict:
            analysis   = self._analyze_all_timeframes(digest_dict)
            tf_reports = analysis["tf_reports"]
            active_tf  = analysis["active_tf"]
            avg_atr    = analysis["avg_atr"]
            alignment  = analysis["alignment"]

        return self._build_fallback(analysis, active_tf, avg_atr, tf_reports, alignment)

    # ════════════════════════════════════════════════════════════
    #   دمج التقارير الرياضية مع تقييم LLM
    # ════════════════════════════════════════════════════════════
    def _merge_tf_reports(self, math_reports: dict, llm_assessment: dict) -> dict:
        merged = {}
        for tf in TIMEFRAMES:
            math_rep  = math_reports.get(tf, {})
            llm_rep   = llm_assessment.get(tf, {})

            merged[tf] = {
                "timeframe":     tf,
                "role":          TF_WEIGHTS[tf]["role"],
                "weight":        TF_WEIGHTS[tf]["weight"],
                "math_direction": math_rep.get("direction", "NEUTRAL"),
                "math_confidence": math_rep.get("confidence", 0.0),
                "net_score":     math_rep.get("net_score", 0.0),
                "rsi":           math_rep.get("rsi", 50.0),
                "trend":         math_rep.get("trend", "FLAT"),
                "bb_pos":        math_rep.get("bb_pos", "MID"),
                "volatility":    math_rep.get("volatility", "LOW"),
                "atr":           math_rep.get("atr", 0.0),
                "atr_pct":       math_rep.get("atr_pct", 0.0),
                "velocity_pct":  math_rep.get("velocity_pct", 0.0),
                "llm_verdict":   llm_rep.get("verdict", math_rep.get("direction", "NEUTRAL")),
                "llm_confidence": float(llm_rep.get("confidence", math_rep.get("confidence", 0.0))),
                "key_signal":    llm_rep.get("key_signal", ""),
                "final_direction": llm_rep.get("verdict", math_rep.get("direction", "NEUTRAL")),
                "final_confidence": round(
                    (float(llm_rep.get("confidence", 0)) * 0.6 +
                     math_rep.get("confidence", 0) * 0.4), 3
                ) if llm_rep.get("confidence") else math_rep.get("confidence", 0.0),
            }
        return merged

    # ════════════════════════════════════════════════════════════
    #   Fallback: نتيجة من التحليل الرياضي فقط
    # ════════════════════════════════════════════════════════════
    def _build_fallback(self, analysis, active_tf, avg_atr, tf_reports, alignment) -> dict:
        if analysis:
            merged = self._merge_tf_reports(tf_reports, {})
            return {
                "direction":             analysis["pre_direction"],
                "prediction_confidence": analysis["pre_confidence"],
                "forecast_probability":  round(analysis["pre_confidence"] * 0.85, 3),
                "active_timeframe":      active_tf,
                "avg_atr":               avg_atr,
                "alignment":             alignment,
                "tf_reports":            merged,
                "tf_weights":            {tf: TF_WEIGHTS[tf]["weight"] for tf in TIMEFRAMES},
                "pattern_detected":      "Mathematical pre-analysis",
                "thought_process":       f"Score {analysis['net_score']:+.3f}",
                "reasoning":             "Pre-computed multi-TF signals",
                "learning_insight":      "Cloud LLM unavailable - math fallback",
            }
        return {
            "direction":             "NEUTRAL",
            "prediction_confidence": 0.0,
            "forecast_probability":  0.0,
            "active_timeframe":      active_tf,
            "avg_atr":               avg_atr,
            "alignment":             "UNKNOWN",
            "tf_reports":            {},
            "tf_weights":            {tf: TF_WEIGHTS[tf]["weight"] for tf in TIMEFRAMES},
            "thought_process":       "No data",
            "reasoning":             "Fallback neutral",
        }