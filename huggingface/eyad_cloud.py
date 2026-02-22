"""
eyad_cloud.py — Oracle Engine للسحاب
يستخدم النموذج المحلي GGUF بدلاً من API خارجي
يُحلّل 5 فريمات ويُرجع direction + confidence + tf_reports
"""
import json
import math
import time
from market_data import get_market_digest
from model_loader import query_local

TF_WEIGHTS = {
    "M1":  {"weight": 0.10, "label": "1-Minute",  "role": "entry_timing"},
    "M5":  {"weight": 0.15, "label": "5-Minute",  "role": "entry_timing"},
    "M15": {"weight": 0.20, "label": "15-Minute", "role": "short_trend"},
    "H1":  {"weight": 0.25, "label": "1-Hour",    "role": "primary_trend"},
    "H4":  {"weight": 0.30, "label": "4-Hour",    "role": "macro_trend"},
}
TIMEFRAMES = ["M1", "M5", "M15", "H1", "H4"]


def _analyze_tf(tf: str, tf_data: dict, weight: float) -> dict:
    rsi   = tf_data.get("rsi", 50.0)
    trend = tf_data.get("trend", "FLAT")
    bb    = tf_data.get("bb_pos", "MID")
    macd  = tf_data.get("macd_signal", "FLAT")
    atr   = float(tf_data.get("atr", 0.0))
    price = float(tf_data.get("price", 0.0))
    series = tf_data.get("price_series") or []

    bull = bear = 0.0
    if rsi < 25:    bull += 0.40
    elif rsi < 35:  bull += 0.25
    elif rsi > 75:  bear += 0.40
    elif rsi > 65:  bear += 0.25
    if trend == "UP":    bull += 0.30
    elif trend == "DOWN": bear += 0.30
    if bb == "BOTTOM":   bull += 0.20
    elif bb == "TOP":    bear += 0.20
    if macd == "BULLISH_CROSS":   bull += 0.12
    elif macd == "BEARISH_CROSS": bear += 0.12
    elif macd == "BULLISH":       bull += 0.06
    elif macd == "BEARISH":       bear += 0.06

    vel = 0.0
    if series and len(series) >= 2 and series[0] > 0:
        vel = (series[-1] - series[0]) / series[0] * 100
    if vel > 0.5:    bull += 0.10
    elif vel < -0.5: bear += 0.10

    net = bull - bear
    if net > 0.08:
        direction, confidence = "BULLISH", round(min(0.93, 0.50 + net * 1.15), 3)
    elif net < -0.08:
        direction, confidence = "BEARISH", round(min(0.93, 0.50 + abs(net) * 1.15), 3)
    else:
        direction, confidence = "NEUTRAL", round(0.40 + abs(net) * 0.5, 3)

    return {
        "timeframe": tf, "role": TF_WEIGHTS[tf]["role"], "weight": weight,
        "direction": direction, "confidence": confidence,
        "bull_score": round(bull, 3), "bear_score": round(bear, 3),
        "net_score": round(net, 4), "rsi": round(rsi, 1),
        "trend": trend, "bb_pos": bb, "atr": round(atr, 4),
        "atr_pct": round((atr / price * 100) if price > 0 else 0, 4),
    }


def analyze(symbol: str = "BTC/USDT") -> dict:
    """
    التحليل الكامل:
    1. جلب بيانات Binance
    2. تحليل رياضي لكل فريم
    3. إرسال ملخص للنموذج المحلي
    4. دمج النتائج وإرجاع dict كامل
    """
    digest = get_market_digest(symbol)

    tf_reports  = {}
    bull_total  = bear_total = weight_total = 0.0
    atr_values  = []

    for tf, meta in TF_WEIGHTS.items():
        tf_data = digest.get(tf)
        if not tf_data or tf_data == "Offline" or not isinstance(tf_data, dict):
            tf_reports[tf] = {"timeframe": tf, "direction": "OFFLINE",
                              "confidence": 0.0, "role": meta["role"], "weight": meta["weight"]}
            continue
        rep = _analyze_tf(tf, tf_data, meta["weight"])
        tf_reports[tf] = rep
        w = meta["weight"]
        if rep["direction"] == "BULLISH":  bull_total += rep["bull_score"] * w
        elif rep["direction"] == "BEARISH": bear_total += rep["bear_score"] * w
        weight_total += w
        if rep["atr"] > 0:
            atr_values.append(rep["atr"])

    if weight_total > 0:
        bull_total /= weight_total
        bear_total /= weight_total

    net = bull_total - bear_total
    avg_atr = sum(atr_values) / len(atr_values) if atr_values else 0.0

    if net > 0.08:
        pre_dir  = "BULLISH"
        pre_conf = round(min(0.95, 0.50 + net * 1.2), 3)
    elif net < -0.08:
        pre_dir  = "BEARISH"
        pre_conf = round(min(0.95, 0.50 + abs(net) * 1.2), 3)
    else:
        pre_dir, pre_conf = "NEUTRAL", round(0.40 + abs(net) * 0.5, 3)

    dirs = [r["direction"] for r in tf_reports.values() if r["direction"] not in ("NEUTRAL", "OFFLINE")]
    alignment = "ALIGNED" if len(set(dirs)) <= 1 else "MIXED"

    # ── LLM summary (محلي — بدون API) ─────────────────────
    tf_text = "\n".join(
        f"  {tf} [{tf_reports[tf].get('role','?')}]: "
        f"{tf_reports[tf].get('direction','?')} "
        f"conf={tf_reports[tf].get('confidence',0):.2f} "
        f"RSI={tf_reports[tf].get('rsi',0):.1f} "
        f"ATR={tf_reports[tf].get('atr',0):.1f}"
        for tf in TIMEFRAMES
    )

    prompt = f"""Multi-timeframe analysis for {symbol}:
Pre-computed: {pre_dir} ({pre_conf:.2f}) | Net={net:+.4f} | Alignment={alignment}

{tf_text}

Respond with JSON only:
{{"direction":"BULLISH|BEARISH|NEUTRAL","prediction_confidence":0.0,"forecast_probability":0.0,"alignment":"ALIGNED|MIXED","active_timeframe":"H1","thought_process":"<10 words"}}"""

    system = (
        "You are a trading oracle. Analyze multi-timeframe data. "
        "Output SINGLE valid JSON only. No markdown. No explanation."
    )

    llm_raw = query_local(prompt, system, max_tokens=200)

    try:
        if "{" in llm_raw and "}" in llm_raw:
            result = json.loads(llm_raw[llm_raw.find("{"):llm_raw.rfind("}") + 1])
        else:
            raise ValueError("No JSON found")
    except Exception:
        result = {
            "direction": pre_dir,
            "prediction_confidence": pre_conf,
            "forecast_probability":  round(pre_conf * 0.9, 3),
            "alignment":             alignment,
            "active_timeframe":      "H1",
            "thought_process":       "Math fallback",
        }

    result["avg_atr"]    = avg_atr
    result["tf_reports"] = tf_reports
    result["tf_weights"] = {tf: TF_WEIGHTS[tf]["weight"] for tf in TIMEFRAMES}
    result.setdefault("direction",             pre_dir)
    result.setdefault("prediction_confidence", pre_conf)
    result.setdefault("forecast_probability",  round(pre_conf * 0.9, 3))
    result.setdefault("alignment",             alignment)
    result.setdefault("active_timeframe",      "H1")

    return result
