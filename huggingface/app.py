"""
app.py — Gradio Interface for The Triplet V10 (Hugging Face Space)
يعرض تقرير إياد الحي + حالة الـ cache + إحصائيات الاستدعاءات
"""
import json
import time
import gradio as gr
from fastapi import FastAPI
from direction_cache import DirectionCache
from eyad_cloud import analyze

# ── حالة عالمية ─────────────────────────────────────────────
_cache  = DirectionCache()
_symbol = "BTC/USDT"

# 1. إضافة تطبيق FastAPI لخدمة جهاز الكمبيوتر (بدون المساس بالمنطق أدناه)
app = FastAPI()

def run_analysis(force_refresh: bool = False) -> tuple[str, str, str]:
    """
    يُشغّل التحليل إذا كان الـ cache قديماً (أو force_refresh).
    يُرجع: (تقرير JSON منسق, إحصائيات الـ cache, حالة اللوادينغ)
    """
    if _cache.is_stale or force_refresh:
        status = "🔄 Running LLM analysis..."
        report = analyze(_symbol)
        _cache.store(report)
    else:
        status = f"⚡ From cache (age: {time.time() - _cache._last_update:.0f}s / {_cache.EYAD_CACHE_TTL}s)"
        report = _cache.get()

    tf_lines = []
    for tf in ["H4", "H1", "M15", "M5", "M1"]:
        rep = report.get("tf_reports", {}).get(tf, {})
        if not rep:
            continue
        d    = rep.get("direction", rep.get("math_direction", "?"))
        c    = rep.get("confidence", rep.get("math_confidence", 0.0))
        role = rep.get("role", "?")
        rsi  = rep.get("rsi", 0.0)
        atr  = rep.get("atr", 0.0)
        sym  = "✅" if d == report.get("direction") else ("❌" if d not in ("NEUTRAL","OFFLINE") else "〰️")
        tf_lines.append(f"  {sym} **{tf}** `[{role}]`: **{d}** {c:.0%} | RSI={rsi:.1f} | ATR={atr:.1f}")

    main_dir  = report.get("direction", "N/A")
    conf      = report.get("prediction_confidence", 0.0)
    fp        = report.get("forecast_probability", 0.0)
    align     = report.get("alignment", "N/A")
    active_tf = report.get("active_timeframe", "N/A")
    thought   = report.get("thought_process", "")
    avg_atr   = report.get("avg_atr", 0.0)

    color = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "⚪"}.get(main_dir, "❓")

    report_md = f"""## {color} Overall Direction: **{main_dir}**

| Metric | Value |
|--------|-------|
| Confidence | `{conf:.1%}` |
| Forecast Prob | `{fp:.1%}` |
| Alignment | `{align}` |
| Active TF | `{active_tf}` |
| Avg ATR | `{avg_atr:.2f}` |
| Thought | *{thought}* |

### Timeframe Breakdown
{'  '.join(tf_lines) if tf_lines else 'No data'}
"""

    stats = _cache.stats
    stats_md = f"""### Cache Statistics
| Key | Value |
|-----|-------|
| LLM Calls | `{stats['llm_calls']}` |
| Cache Hits | `{stats['cache_hits']}` |
| Cache Age | `{stats['age_sec']}s / {stats['ttl_sec']}s` |
| Direction | `{stats['direction']}` |
| Confidence | `{stats['confidence']:.1%}` |
"""

    return report_md, stats_md, status


def auto_refresh():
    return run_analysis(force_refresh=False)


def force_run():
    return run_analysis(force_refresh=True)

# 2. بوابة الـ API لجهازك (تستخدم نفس الدوال الأصلية أعلاه)
@app.get("/get_signal")
def get_signal():
    """هذا الرابط يطلبه جهازك لسحب الإشارة بناءً على منطق الـ cache الأصلي"""
    if _cache.is_stale:
        report = analyze(_symbol)
        _cache.store(report)
    else:
        report = _cache.get()
    
    return {
        "direction": report.get("direction", "NEUTRAL"),
        "confidence": report.get("prediction_confidence", 0.0),
        "timestamp": _cache._last_update
    }

# ── Gradio UI ────────────────────────────────────────────────
# ملاحظة: تم نقل الـ theme إلى دالة launch بناءً على تحديث Gradio 6.0
with gr.Blocks(title="The Triplet V10 — Oracle") as demo:
    gr.Markdown("# 📈 The Triplet V10 — Hybrid AI Oracle\n"
                "> Local GGUF model + CCXT Binance data. Distributed Architecture.")

    with gr.Row():
        with gr.Column(scale=2):
            report_out = gr.Markdown("*Click Refresh to start...*")
        with gr.Column(scale=1):
            stats_out  = gr.Markdown("*Stats will appear here.*")
            status_out = gr.Textbox(label="Status", interactive=False)

    with gr.Row():
        refresh_btn = gr.Button("⚡ Auto (use cache)", variant="secondary")
        force_btn   = gr.Button("🔄 Force LLM Call",  variant="primary")

    refresh_btn.click(auto_refresh, outputs=[report_out, stats_out, status_out])
    force_btn.click(force_run,      outputs=[report_out, stats_out, status_out])

# ── التشغيل النهائي (التوافق مع Gradio 6.0 + FastAPI) ──────────
if __name__ == "__main__":
    import uvicorn
    
    # الطريقة الجديدة لدمج Gradio مع FastAPI:
    # نقوم بتركيب (Mount) واجهة Gradio داخل تطبيق FastAPI الأصلي
    app = gr.mount_gradio_app(app, demo, path="/")
    
    # تشغيل الخادم باستخدام uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7860)