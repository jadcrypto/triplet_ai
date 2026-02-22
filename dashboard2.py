"""
╔══════════════════════════════════════════════════════════════════════╗
║          THE TRIPLET v10.1 — ADVANCED COMMAND CENTER                  ║
║          واجهة التحكم المتقدمة الشاملة                               ║
╚══════════════════════════════════════════════════════════════════════╝
"""
import streamlit as st
import pandas as pd
import numpy as np
import json
import time
from datetime import datetime, timedelta
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots

from database_manager import DatabaseManager
from mt5_interface import MT5Interface
from settings_manager import load_settings, save_settings
from llm_interface import get_available_models, FREE_OPENROUTER_MODELS

# ── Page config ──────────────────────────────────────────────────────
st.set_page_config(
    page_title="The Triplet — Command Center",
    page_icon="⚔️",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={"About": "The Triplet AI Trading System v10.1"}
)

# ── Global CSS ───────────────────────────────────────────────────────
st.markdown("""
<style>
/* ── Base ── */
[data-testid="stAppViewContainer"] {
    background: #0a0e17;
}
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0d1117 0%, #161b27 100%);
    border-right: 1px solid #1e2d45;
}

/* ── Cards ── */
.triplet-card {
    background: linear-gradient(135deg, #0d1520 0%, #111927 100%);
    border: 1px solid #1a2740;
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 12px;
    box-shadow: 0 4px 20px rgba(0,0,0,0.4);
}
.triplet-card:hover {
    border-color: #2563eb;
    box-shadow: 0 4px 24px rgba(37,99,235,0.15);
    transition: all 0.25s ease;
}

/* ── Metric boxes ── */
.metric-box {
    background: linear-gradient(135deg, #0f1f35 0%, #0d1a2d 100%);
    border: 1px solid #1e3a5f;
    border-radius: 10px;
    padding: 14px 16px;
    text-align: center;
    min-height: 90px;
}
.metric-label {
    font-size: 11px;
    color: #6b7fa3;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin-bottom: 6px;
}
.metric-value {
    font-size: 22px;
    font-weight: 700;
    color: #e2e8f0;
    line-height: 1.2;
}
.metric-delta-pos { color: #22c55e; font-size: 13px; }
.metric-delta-neg { color: #ef4444; font-size: 13px; }
.metric-delta-neu { color: #94a3b8; font-size: 13px; }

/* ── Status badges ── */
.badge-running  { background:#14532d; color:#4ade80; border:1px solid #16a34a; border-radius:20px; padding:3px 12px; font-size:12px; font-weight:600; }
.badge-stopped  { background:#3b1515; color:#f87171; border:1px solid #dc2626; border-radius:20px; padding:3px 12px; font-size:12px; font-weight:600; }
.badge-warning  { background:#3b2a00; color:#fbbf24; border:1px solid #d97706; border-radius:20px; padding:3px 12px; font-size:12px; font-weight:600; }
.badge-bull     { background:#052e16; color:#4ade80; border:1px solid #16a34a; border-radius:6px; padding:2px 10px; font-size:12px; font-weight:700; }
.badge-bear     { background:#3b0f0f; color:#f87171; border:1px solid #dc2626; border-radius:6px; padding:2px 10px; font-size:12px; font-weight:700; }
.badge-neutral  { background:#1e293b; color:#94a3b8; border:1px solid #334155; border-radius:6px; padding:2px 10px; font-size:12px; font-weight:700; }

/* ── TF alignment grid ── */
.tf-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 12px;
    border-bottom: 1px solid #1a2035;
    font-size: 13px;
}
.tf-row:last-child { border-bottom: none; }

/* ── Section headers ── */
.section-header {
    font-size: 13px;
    font-weight: 600;
    color: #7c93b8;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    margin: 16px 0 8px 0;
    padding-bottom: 6px;
    border-bottom: 1px solid #1a2740;
}

/* ── Kill switch button ── */
.kill-btn button {
    background: linear-gradient(135deg, #7f1d1d, #991b1b) !important;
    border: 1px solid #ef4444 !important;
    color: #fecaca !important;
    font-weight: 700 !important;
    letter-spacing: 0.05em;
}
.kill-btn button:hover {
    background: linear-gradient(135deg, #991b1b, #b91c1c) !important;
    box-shadow: 0 0 20px rgba(239,68,68,0.4) !important;
}

/* ── Sidebar nav ── */
div[data-testid="stRadio"] label {
    cursor: pointer;
    padding: 6px 10px;
    border-radius: 8px;
    font-size: 14px;
}

/* ── Tables ── */
.stDataFrame { border-radius: 8px; overflow: hidden; }

/* ── Expander ── */
.streamlit-expanderHeader { font-size: 14px; }

/* ── Agent tabs ── */
.stTabs [data-baseweb="tab"] {
    font-size: 14px;
    font-weight: 600;
    padding: 10px 20px;
}
.stTabs [aria-selected="true"] {
    color: #60a5fa !important;
    border-bottom-color: #2563eb !important;
}

/* ── Progress bars ── */
.stProgress > div > div > div { background-color: #2563eb; border-radius: 4px; }

/* ── Alerts ── */
.alert-box {
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 13px;
    margin: 6px 0;
}
.alert-danger  { background:#3b0f0f; border-left:3px solid #ef4444; color:#fca5a5; }
.alert-success { background:#052e16; border-left:3px solid #22c55e; color:#86efac; }
.alert-info    { background:#0c1d38; border-left:3px solid #3b82f6; color:#93c5fd; }
.alert-warn    { background:#291400; border-left:3px solid #f59e0b; color:#fcd34d; }
</style>
""", unsafe_allow_html=True)

# ── Init ─────────────────────────────────────────────────────────────
db  = DatabaseManager()
mt5 = MT5Interface()


# ══════════════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════════════

def load_s():
    return load_settings()

def save_s(s):
    save_settings(s)

def get_model_options():
    available = get_available_models()
    s = load_s()
    for agent in ["eyad", "tamim", "adnan"]:
        m = s.get(agent, {}).get("model", "")
        if m and m not in available:
            available.append(m)
    free_names = {m["id"]: m["name"] for m in FREE_OPENROUTER_MODELS}
    def label(alias):
        return free_names.get(alias, alias)
    labels = [label(m) for m in available]
    l2a = {label(m): m for m in available}
    return labels, l2a, available

def get_model_idx(labels, l2a, alias):
    for lbl, a in l2a.items():
        if a == alias:
            try:
                return labels.index(lbl)
            except ValueError:
                return 0
    return 0

def direction_badge(direction):
    d = (direction or "NEUTRAL").upper()
    if d == "BULLISH":
        return '<span class="badge-bull">▲ BULLISH</span>'
    elif d == "BEARISH":
        return '<span class="badge-bear">▼ BEARISH</span>'
    else:
        return '<span class="badge-neutral">─ NEUTRAL</span>'

def format_pnl(v):
    try:
        fv = float(v)
        color = "#22c55e" if fv >= 0 else "#ef4444"
        sign  = "+" if fv >= 0 else ""
        return f'<span style="color:{color};font-weight:700;">{sign}{fv:,.2f}</span>'
    except Exception:
        return str(v)

def pct_color(v):
    try:
        fv = float(v)
        return "#22c55e" if fv >= 0 else "#ef4444"
    except Exception:
        return "#94a3b8"


# ══════════════════════════════════════════════════════════════════════
#  PAGE 1: LIVE MONITOR
# ══════════════════════════════════════════════════════════════════════

@st.fragment(run_every="5s")
def render_live_monitor():
    from tools import get_account_status
    acc = get_account_status()
    s   = load_s()
    connected = acc.get("connected", False)
    balance   = acc.get("balance",   0.0)
    equity    = acc.get("equity",    0.0)
    pnl       = acc.get("profit",    0.0)
    margin    = acc.get("margin",    0.0)
    ml        = acc.get("margin_level", 0.0)

    # ── Top status bar ─────────────────────────────────────────────
    is_running = s["global"].get("is_running", False)
    run_badge  = '<span class="badge-running">● RUNNING</span>' if is_running else '<span class="badge-stopped">■ STOPPED</span>'
    conn_badge = '<span class="badge-running">● MT5 Connected</span>' if connected else '<span class="badge-stopped">✕ MT5 Disconnected</span>'

    st.markdown(f"""
    <div style="display:flex;align-items:center;gap:12px;padding:8px 0 16px 0;">
        <div style="font-size:20px;font-weight:800;color:#e2e8f0;letter-spacing:-0.02em;">⚔️ THE TRIPLET</div>
        <div style="font-size:11px;color:#475569;margin-top:2px;">v10.1 Smart Hedge System</div>
        <div style="margin-left:auto;display:flex;gap:8px;">{run_badge}{conn_badge}</div>
    </div>
    """, unsafe_allow_html=True)

    # ── Main metrics ───────────────────────────────────────────────
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    pnl_color = "#22c55e" if pnl >= 0 else "#ef4444"
    pnl_sign  = "+" if pnl >= 0 else ""

    ml_color = "#22c55e" if ml > 300 else ("#f59e0b" if ml > 150 else "#ef4444")

    with c1:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Balance</div><div class="metric-value">${balance:,.2f}</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Equity</div><div class="metric-value">${equity:,.2f}</div></div>', unsafe_allow_html=True)
    with c3:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Floating P&L</div><div class="metric-value" style="color:{pnl_color};">{pnl_sign}${pnl:,.2f}</div></div>', unsafe_allow_html=True)
    with c4:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Margin Used</div><div class="metric-value">${margin:,.2f}</div></div>', unsafe_allow_html=True)
    with c5:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Margin Level</div><div class="metric-value" style="color:{ml_color};">{ml:.0f}%</div></div>', unsafe_allow_html=True)
    with c6:
        tgt = balance * s["global"].get("daily_target_pct", 20) / 100
        prog = min(1.0, max(0.0, pnl / tgt)) if tgt > 0 else 0
        pct_done = prog * 100
        st.markdown(f'<div class="metric-box"><div class="metric-label">Daily Target</div><div class="metric-value">{pct_done:.1f}%</div><div style="color:#6b7fa3;font-size:11px;">of ${tgt:,.2f}</div></div>', unsafe_allow_html=True)

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)

    # ── Chart + TF alignment + Live Positions ─────────────────────
    col_chart, col_tf, col_pos = st.columns([3, 1.1, 1.4])

    with col_chart:
        st.markdown('<div class="section-header">📊 BTCUSD — Candlestick Chart</div>', unsafe_allow_html=True)
        symbol_sel = st.selectbox("Symbol", ["BTCUSD", "ETHUSD"], key="chart_sym", label_visibility="collapsed")
        tf_sel     = st.selectbox("Timeframe", ["M1", "M5", "M15", "H1", "H4"], index=2, key="chart_tf", label_visibility="collapsed")
        if mt5.connected:
            rates = mt5.get_market_data(symbol_sel, timeframe=tf_sel, count=120)
            if rates is not None and not rates.empty:
                fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                                    row_heights=[0.75, 0.25], vertical_spacing=0.02)
                fig.add_trace(go.Candlestick(
                    x=rates['time'], open=rates['open'], high=rates['high'],
                    low=rates['low'], close=rates['close'],
                    increasing_line_color='#22c55e', decreasing_line_color='#ef4444',
                    name='Price'
                ), row=1, col=1)

                # Volume bars
                colors = ['#22c55e' if c >= o else '#ef4444'
                          for c, o in zip(rates['close'], rates['open'])]
                fig.add_trace(go.Bar(
                    x=rates['time'], y=rates['tick_volume'],
                    marker_color=colors, name='Volume', opacity=0.6
                ), row=2, col=1)

                # MA20
                ma20 = rates['close'].rolling(20).mean()
                fig.add_trace(go.Scatter(
                    x=rates['time'], y=ma20,
                    line=dict(color='#f59e0b', width=1.5, dash='dot'),
                    name='MA20'
                ), row=1, col=1)

                fig.update_layout(
                    height=420, margin=dict(l=0, r=0, t=10, b=0),
                    template="plotly_dark", paper_bgcolor="#0a0e17",
                    plot_bgcolor="#0d1520", xaxis_rangeslider_visible=False,
                    legend=dict(orientation="h", yanchor="bottom", y=1.01, font=dict(size=11)),
                    font=dict(color="#94a3b8", size=11)
                )
                fig.update_xaxes(gridcolor="#1a2035", showgrid=True)
                fig.update_yaxes(gridcolor="#1a2035", showgrid=True)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.markdown('<div class="alert-box alert-warn">No market data from MT5</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="alert-box alert-danger">MT5 Disconnected — cannot load chart</div>', unsafe_allow_html=True)

    with col_tf:
        st.markdown('<div class="section-header">⏱ Timeframe Alignment</div>', unsafe_allow_html=True)
        try:
            digest = json.loads(db.get_state("market_digest_cache") or "{}")
        except Exception:
            digest = {}

        tf_icons = {"H4": "4H", "H1": "1H", "M15": "15m", "M5": "5m", "M1": "1m"}
        tf_html  = []
        for tf in ["H4", "H1", "M15", "M5", "M1"]:
            tf_data   = digest.get(tf, {})
            direction = "NEUTRAL"
            rsi_v     = 50.0
            if isinstance(tf_data, dict):
                trend = tf_data.get("trend", "FLAT")
                if trend == "UP":   direction = "BULLISH"
                elif trend == "DOWN": direction = "BEARISH"
                rsi_v = float(tf_data.get("rsi", 50))

            if direction == "BULLISH":
                icon, col = "▲", "#22c55e"
            elif direction == "BEARISH":
                icon, col = "▼", "#ef4444"
            else:
                icon, col = "─", "#6b7fa3"

            tf_html.append(f"""
            <div class="tf-row">
                <span style="color:#94a3b8;font-weight:600;font-size:12px;">{tf_icons[tf]}</span>
                <span style="color:{col};font-weight:700;font-size:12px;">{icon} {direction[:4]}</span>
                <span style="color:#6b7fa3;font-size:11px;">RSI {rsi_v:.0f}</span>
            </div>""")

        st.markdown(f'<div class="triplet-card" style="padding:8px 0;">' + "".join(tf_html) + '</div>', unsafe_allow_html=True)

        # MACD signals
        st.markdown('<div class="section-header" style="margin-top:10px;">📈 MACD Signals</div>', unsafe_allow_html=True)
        macd_html = []
        for tf in ["H1", "M15", "M5"]:
            tf_data = digest.get(tf, {})
            macd = tf_data.get("macd_signal", "FLAT") if isinstance(tf_data, dict) else "FLAT"
            if "BULL" in macd:   mc, mv = "#22c55e", macd.replace("_", " ")
            elif "BEAR" in macd: mc, mv = "#ef4444", macd.replace("_", " ")
            else:                mc, mv = "#6b7fa3", "FLAT"
            macd_html.append(f'<div class="tf-row"><span style="color:#94a3b8;font-size:12px;">{tf}</span><span style="color:{mc};font-size:11px;font-weight:600;">{mv}</span></div>')
        st.markdown(f'<div class="triplet-card" style="padding:8px 0;">' + "".join(macd_html) + '</div>', unsafe_allow_html=True)

    with col_pos:
        st.markdown('<div class="section-header">📋 Open Positions</div>', unsafe_allow_html=True)
        import MetaTrader5 as mql
        try:
            positions = mql.positions_get(symbol="BTCUSD") or []
        except Exception:
            positions = []

        if positions:
            total_pnl  = sum(p.profit for p in positions)
            buy_count  = sum(1 for p in positions if p.type == 0)
            sell_count = sum(1 for p in positions if p.type == 1)
            buy_lots   = sum(p.volume for p in positions if p.type == 0)
            sell_lots  = sum(p.volume for p in positions if p.type == 1)

            tc = "#22c55e" if total_pnl >= 0 else "#ef4444"
            st.markdown(f"""
            <div class="triplet-card" style="padding:12px 14px;">
                <div style="display:flex;justify-content:space-between;margin-bottom:10px;">
                    <span style="color:#6b7fa3;font-size:11px;">Total P&L</span>
                    <span style="color:{tc};font-weight:700;font-size:16px;">{"+" if total_pnl >= 0 else ""}${total_pnl:,.2f}</span>
                </div>
                <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:12px;">
                    <div><span style="color:#22c55e;">▲ BUY</span> {buy_count} ({buy_lots:.2f}L)</div>
                    <div><span style="color:#ef4444;">▼ SELL</span> {sell_count} ({sell_lots:.2f}L)</div>
                </div>
            </div>""", unsafe_allow_html=True)

            for p in positions[:6]:
                ptype = "▲ BUY" if p.type == 0 else "▼ SELL"
                pcolor = "#22c55e" if p.type == 0 else "#ef4444"
                pp = p.profit
                pc = "#22c55e" if pp >= 0 else "#ef4444"
                ps = "+" if pp >= 0 else ""
                st.markdown(f"""
                <div style="display:flex;justify-content:space-between;align-items:center;
                            padding:6px 10px;border-bottom:1px solid #1a2035;font-size:12px;">
                    <span style="color:{pcolor};font-weight:600;">{ptype}</span>
                    <span style="color:#94a3b8;">{p.volume:.2f}L</span>
                    <span style="color:{pc};font-weight:600;">{ps}${pp:.2f}</span>
                </div>""", unsafe_allow_html=True)
            if len(positions) > 6:
                st.markdown(f'<div style="color:#475569;font-size:11px;padding:4px 10px;">... +{len(positions)-6} more</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="triplet-card" style="text-align:center;color:#475569;padding:24px;">No open positions</div>', unsafe_allow_html=True)

    # ── Session progress bar ────────────────────────────────────────
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    target_pct = s["global"].get("daily_target_pct", 20)
    tgt_usd    = balance * target_pct / 100
    max_dd_pct = s["global"].get("max_dd_pct", 8)
    max_dd_usd = balance * max_dd_pct / 100

    prog_val  = min(1.0, max(0.0, pnl / tgt_usd))  if tgt_usd > 0  else 0
    dd_used   = min(1.0, max(0.0, -pnl / max_dd_usd)) if max_dd_usd > 0 and pnl < 0 else 0

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f'<div class="section-header">🎯 Daily Target Progress — ${tgt_usd:,.2f}</div>', unsafe_allow_html=True)
        st.progress(prog_val, text=f"{prog_val*100:.1f}% (${pnl:+,.2f} / ${tgt_usd:,.2f})")
    with c2:
        st.markdown(f'<div class="section-header">⚠️ Drawdown Usage — Max ${max_dd_usd:,.2f}</div>', unsafe_allow_html=True)
        st.progress(dd_used, text=f"{dd_used*100:.1f}% drawdown used")


# ══════════════════════════════════════════════════════════════════════
#  PAGE 2: AGENTS CONFIG
# ══════════════════════════════════════════════════════════════════════

def render_agents_config(model_labels, l2a):
    st.markdown('<div style="font-size:22px;font-weight:800;color:#e2e8f0;padding:4px 0 18px;">🤖 Agent Configuration Center</div>', unsafe_allow_html=True)
    s = load_s()

    tab_global, tab_eyad, tab_tamim, tab_adnan, tab_mt5 = st.tabs([
        "🌐 Global Settings",
        "👁️ Eyad — Oracle",
        "🧠 Tamim — Strategist",
        "⚔️ Adnan — Executioner",
        "🔌 MT5 Connection"
    ])

    # ── GLOBAL ──────────────────────────────────────────────────────
    with tab_global:
        st.markdown('<div class="section-header">System-Wide Parameters</div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        with c1:
            daily_tgt = st.number_input("Daily Target (%)", 1.0, 200.0,
                                        float(s["global"].get("daily_target_pct", 20.0)),
                                        step=0.5, help="الهدف اليومي كنسبة من الرصيد")
            max_dd   = st.number_input("Max Drawdown (%)", 1.0, 50.0,
                                       float(s["global"].get("max_dd_pct", 8.0)),
                                       step=0.5, help="الحد الأقصى للخسارة اليومية")
        with c2:
            magic_num = st.number_input("Magic Number", 100000, 9999999,
                                        int(s["global"].get("magic_number", 777888)),
                                        help="رقم سحري لتمييز الصفقات")
            trail_act = st.number_input("Trailing Stop Activation ($)", 1.0, 1000.0,
                                        float(s["global"].get("trailing_activation_usd", 15.0)),
                                        step=1.0, help="الربح اللازم لتفعيل Trailing Stop")
        with c3:
            trail_ret = st.slider("Trailing Retracement (%)", 5, 80,
                                  int(s["global"].get("trailing_retracement_pct", 30)),
                                  help="نسبة التراجع المسموح بها قبل إغلاق الصفقات")
            hedge_mode = st.toggle("Hedge Mode (وضع التحوط)", value=s["global"].get("hedge_mode", True))

        st.markdown('<div class="section-header">Risk Controls</div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        with c1:
            min_conf_init = st.slider("Min Confidence for Initial Entry",
                                      0.30, 0.95,
                                      float(s["global"].get("min_initial_confidence", 0.55)),
                                      step=0.01)
        with c2:
            init_entry = st.toggle("Allow Initial Entries", value=s["global"].get("initial_entry_enabled", True))
        with c3:
            profit_tgt = st.number_input("Profit Target (%)", 0.01, 50.0,
                                         float(s["global"].get("profit_target_pct", 0.1)),
                                         step=0.01)

        st.divider()
        if st.button("💾 Save Global Settings", type="primary", key="save_global"):
            s["global"].update({
                "daily_target_pct": daily_tgt, "max_dd_pct": max_dd,
                "magic_number": int(magic_num), "trailing_activation_usd": trail_act,
                "trailing_retracement_pct": trail_ret, "hedge_mode": hedge_mode,
                "min_initial_confidence": min_conf_init, "initial_entry_enabled": init_entry,
                "profit_target_pct": profit_tgt,
            })
            save_s(s)
            st.success("✅ Global settings saved!")

    # ── EYAD ────────────────────────────────────────────────────────
    with tab_eyad:
        st.markdown("""
        <div class="triplet-card" style="margin-bottom:16px;">
            <div style="font-size:15px;font-weight:700;color:#60a5fa;">👁️ Eyad — Oracle Engine v10.1</div>
            <div style="color:#6b7fa3;font-size:12px;margin-top:4px;">Multi-timeframe market analysis: H4 H1 M15 M5 M1 | RSI • MACD • Bollinger • ATR</div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3 = st.columns(3)
        with c1:
            eyad_idx = get_model_idx(model_labels, l2a, s["eyad"]["model"])
            eyad_lbl = st.selectbox("Oracle Model", model_labels, index=eyad_idx, key="eyad_mod",
                                    help="نموذج الذكاء الاصطناعي لإياد")
            eyad_model = l2a.get(eyad_lbl, eyad_lbl)
            rsi_p = st.number_input("RSI Period", 5, 50, int(s["eyad"].get("rsi_period", 14)),
                                    help="فترة حساب مؤشر RSI")
        with c2:
            atr_p   = st.number_input("ATR Period", 5, 50, int(s["eyad"].get("atr_period", 14)))
            bb_std  = st.slider("Bollinger Std Dev", 1.0, 5.0, float(s["eyad"].get("bb_std_dev", 2.0)),
                                help="انحراف معياري لنطاقات بولينجر")
        with c3:
            use_div  = st.toggle("Detect Divergences", value=s["eyad"].get("use_divergence", True))
            min_conf = st.slider("Min Confidence Threshold", 0.30, 0.95,
                                 float(s["eyad"].get("min_confidence", 0.55)), step=0.01)

        st.markdown('<div class="section-header">MACD Parameters</div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        with c1:
            macd_fast = st.number_input("MACD Fast", 3, 50, int(s["eyad"].get("macd_fast", 12)))
        with c2:
            macd_slow = st.number_input("MACD Slow", 10, 200, int(s["eyad"].get("macd_slow", 26)))
        with c3:
            macd_sig  = st.number_input("MACD Signal", 3, 50, int(s["eyad"].get("macd_signal", 9)))

        st.divider()
        if st.button("💾 Save Eyad Settings", type="primary", key="save_eyad"):
            s["eyad"].update({
                "model": eyad_model, "rsi_period": rsi_p, "atr_period": atr_p,
                "bb_std_dev": bb_std, "use_divergence": use_div, "min_confidence": min_conf,
                "macd_fast": int(macd_fast), "macd_slow": int(macd_slow), "macd_signal": int(macd_sig),
            })
            save_s(s)
            st.success("✅ Eyad settings saved!")

    # ── TAMIM ───────────────────────────────────────────────────────
    with tab_tamim:
        st.markdown("""
        <div class="triplet-card" style="margin-bottom:16px;">
            <div style="font-size:15px;font-weight:700;color:#a78bfa;">🧠 Tamim — Strategy Engine</div>
            <div style="color:#6b7fa3;font-size:12px;margin-top:4px;">Risk management • Position sizing • Hedge strategy • Chain management</div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3 = st.columns(3)
        with c1:
            tam_idx = get_model_idx(model_labels, l2a, s["tamim"]["model"])
            tam_lbl = st.selectbox("Strategist Model", model_labels, index=tam_idx, key="tam_mod")
            tam_model = l2a.get(tam_lbl, tam_lbl)
            risk_pct  = st.slider("Risk Per Trade (%)", 0.1, 10.0,
                                  float(s["tamim"]["risk_per_trade_pct"]), step=0.1)
        with c2:
            martingale   = st.number_input("Martingale Multiplier", 1.0, 5.0,
                                           float(s["tamim"]["martingale_multiplier"]), step=0.1)
            max_chains   = st.number_input("Max Concurrent Chains", 1, 20,
                                           int(s["tamim"].get("max_concurrent_chains", 4)))
        with c3:
            aggression   = st.select_slider("Aggression Level",
                                            options=["CONSERVATIVE", "NEUTRAL", "AGGRESSIVE"],
                                            value=s["tamim"].get("aggression_level", "NEUTRAL"))
            hedge_thresh = st.number_input("Hedge Trigger Threshold (%)", 0.5, 20.0,
                                           float(s["tamim"].get("hedge_threshold_pct", 2.0)), step=0.5)

        st.markdown('<div class="section-header">Position Limits</div>', unsafe_allow_html=True)
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            max_lot = st.number_input("Max Lot Size", 0.01, 10.0, float(s["tamim"].get("max_lot_size", 0.15)), step=0.01)
        with c2:
            max_net = st.number_input("Max Net Lots", 0.01, 10.0, float(s["tamim"].get("max_net_lots", 0.5)), step=0.01)
        with c3:
            max_pos = st.number_input("Max Total Positions", 1, 50, int(s["tamim"].get("max_total_positions", 8)))
        with c4:
            profit_tgt_t = st.number_input("Profit Target ($)", 1.0, 10000.0, float(s["tamim"].get("profit_target", 30.0)), step=1.0)

        st.markdown('<div class="section-header">Signal Requirements</div>', unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        with c1:
            min_conf_action = st.slider("Min Confidence for Action", 0.30, 0.95,
                                        float(s["tamim"].get("min_confidence_for_action", 0.55)), step=0.01)
        with c2:
            min_tf_align = st.selectbox("Min Timeframe Alignment",
                                        ["M1", "M5", "M15", "H1", "H4"],
                                        index=["M1","M5","M15","H1","H4"].index(s["tamim"].get("min_tf_alignment", "M15")))

        st.divider()
        if st.button("💾 Save Tamim Settings", type="primary", key="save_tamim"):
            s["tamim"].update({
                "model": tam_model, "risk_per_trade_pct": risk_pct,
                "martingale_multiplier": float(martingale), "max_concurrent_chains": int(max_chains),
                "aggression_level": aggression, "hedge_threshold_pct": float(hedge_thresh),
                "max_lot_size": float(max_lot), "max_net_lots": float(max_net),
                "max_total_positions": int(max_pos), "profit_target": float(profit_tgt_t),
                "min_confidence_for_action": min_conf_action, "min_tf_alignment": min_tf_align,
            })
            save_s(s)
            st.success("✅ Tamim settings saved!")

    # ── ADNAN ───────────────────────────────────────────────────────
    with tab_adnan:
        st.markdown("""
        <div class="triplet-card" style="margin-bottom:16px;">
            <div style="font-size:15px;font-weight:700;color:#f97316;">⚔️ Adnan — Execution Engine</div>
            <div style="color:#6b7fa3;font-size:12px;margin-top:4px;">Order execution • Slippage control • Spread filter • Trailing stop</div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3 = st.columns(3)
        with c1:
            adn_idx    = get_model_idx(model_labels, l2a, s["adnan"]["model"])
            adn_lbl    = st.selectbox("Executioner Model", model_labels, index=adn_idx, key="adn_mod")
            adn_model  = l2a.get(adn_lbl, adn_lbl)
            margin_th  = st.number_input("Emergency Margin Threshold (%)", 50, 2000,
                                         int(s["adnan"]["margin_threshold"]),
                                         help="يُغلق كل الصفقات عند هذا المستوى")
        with c2:
            max_slips = st.number_input("Max Slippage (Points)", 1, 5000,
                                        int(s["adnan"]["max_slippage"]))
            max_sprd  = st.number_input("Max Spread (Points)", 1, 20000,
                                        int(s["adnan"].get("max_spread", 5000)),
                                        help="يرفض التنفيذ إذا كان السبريد أعلى")
        with c3:
            tp_buf   = st.number_input("TP Buffer (Points)", 0, 500,
                                       int(s["adnan"].get("tp_buffer_points", 50)))
            use_trail = st.toggle("Enable Trailing Stop", value=s["adnan"].get("use_trailing_stop", True))

        st.divider()
        if st.button("💾 Save Adnan Settings", type="primary", key="save_adnan"):
            s["adnan"].update({
                "model": adn_model, "margin_threshold": int(margin_th),
                "max_slippage": int(max_slips), "max_spread": int(max_sprd),
                "tp_buffer_points": int(tp_buf), "use_trailing_stop": use_trail,
            })
            save_s(s)
            st.success("✅ Adnan settings saved!")

    # ── MT5 ─────────────────────────────────────────────────────────
    with tab_mt5:
        st.markdown('<div class="section-header">MetaTrader 5 Connection</div>', unsafe_allow_html=True)

        c1, c2 = st.columns([1, 1])
        with c1:
            mt5_login  = st.text_input("Account Login", value=str(s["mt5"].get("login", "")), type="default")
            mt5_pass   = st.text_input("Password", value=s["mt5"].get("password", ""), type="password")
            mt5_server = st.text_input("Server", value=s["mt5"].get("server", ""))

            if st.button("💾 Save MT5 Credentials", key="save_mt5"):
                s["mt5"].update({
                    "login": int(mt5_login) if mt5_login.isdigit() else mt5_login,
                    "password": mt5_pass,
                    "server": mt5_server,
                })
                save_s(s)
                st.success("✅ MT5 credentials saved!")

        with c2:
            from tools import get_account_status
            acc = get_account_status()
            status_color = "#22c55e" if acc.get("connected") else "#ef4444"
            status_text  = "Connected" if acc.get("connected") else "Disconnected"
            st.markdown(f"""
            <div class="triplet-card">
                <div style="font-size:13px;color:#6b7fa3;margin-bottom:10px;">Connection Status</div>
                <div style="font-size:18px;font-weight:700;color:{status_color};">● {status_text}</div>
                <div style="margin-top:12px;font-size:12px;color:#94a3b8;">
                    Balance: <b>${acc.get('balance', 0):,.2f}</b><br>
                    Equity:  <b>${acc.get('equity',  0):,.2f}</b><br>
                    Server:  <b>{mt5_server or '—'}</b>
                </div>
            </div>""", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════════════
#  PAGE 3: REPORTS & ANALYTICS
# ══════════════════════════════════════════════════════════════════════

def render_reports():
    st.markdown('<div style="font-size:22px;font-weight:800;color:#e2e8f0;padding:4px 0 18px;">📊 Reports & Analytics</div>', unsafe_allow_html=True)

    tab_chains, tab_acc, tab_mem, tab_perf = st.tabs([
        "🔗 Active Chains",
        "🎯 Oracle Accuracy",
        "🧠 Agent Memory",
        "📈 Performance"
    ])

    # ── ACTIVE CHAINS ────────────────────────────────────────────────
    with tab_chains:
        st.markdown('<div class="section-header">Active Strategy Chains</div>', unsafe_allow_html=True)
        active_chains = db.get_active_chains()
        if not active_chains.empty:
            # Compute per-chain PnL if MT5 available
            st.dataframe(
                active_chains.style.set_properties(**{'background-color': '#0d1520', 'color': '#e2e8f0'}),
                use_container_width=True, height=300
            )

            # Chain breakdown pie
            if "symbol" in active_chains.columns:
                sym_count = active_chains["symbol"].value_counts().reset_index()
                sym_count.columns = ["symbol", "count"]
                fig = px.pie(sym_count, names="symbol", values="count",
                             title="Chains by Symbol",
                             color_discrete_sequence=["#2563eb","#7c3aed","#db2777"])
                fig.update_layout(template="plotly_dark", paper_bgcolor="#0a0e17",
                                  plot_bgcolor="#0d1520", height=280,
                                  margin=dict(l=0,r=0,t=40,b=0))
                st.plotly_chart(fig, use_container_width=True)
        else:
            st.markdown('<div class="alert-box alert-info">No active chains at the moment</div>', unsafe_allow_html=True)

    # ── ORACLE ACCURACY ──────────────────────────────────────────────
    with tab_acc:
        col_pie, col_table = st.columns([1, 2])

        acc_df = db.get_accuracy_report(limit=50)
        if not acc_df.empty:
            resolved = acc_df[acc_df['final_price'].notnull()]
            total_r  = len(resolved)

            with col_pie:
                if total_r > 0:
                    correct = int(resolved['is_correct'].sum())
                    wrong   = total_r - correct
                    rate    = correct / total_r * 100

                    st.markdown(f"""
                    <div class="metric-box" style="margin-bottom:12px;">
                        <div class="metric-label">Oracle Precision Rate</div>
                        <div class="metric-value" style="color:{'#22c55e' if rate >= 55 else '#ef4444'};">
                            {rate:.1f}%
                        </div>
                        <div style="color:#6b7fa3;font-size:11px;">{correct}/{total_r} correct</div>
                    </div>""", unsafe_allow_html=True)

                    fig = go.Figure(data=[go.Pie(
                        labels=['✅ Correct', '❌ Wrong'],
                        values=[correct, wrong],
                        hole=0.55,
                        marker_colors=['#22c55e', '#ef4444'],
                    )])
                    fig.update_layout(
                        template="plotly_dark", paper_bgcolor="#0a0e17",
                        height=260, margin=dict(l=0,r=0,t=10,b=0),
                        showlegend=True, legend=dict(font=dict(size=11))
                    )
                    st.plotly_chart(fig, use_container_width=True)

                    # Direction breakdown
                    bull_df = resolved[resolved['direction']=='BULLISH']
                    bear_df = resolved[resolved['direction']=='BEARISH']
                    bull_acc = (bull_df['is_correct'].sum() / len(bull_df) * 100) if len(bull_df) > 0 else 0
                    bear_acc = (bear_df['is_correct'].sum() / len(bear_df) * 100) if len(bear_df) > 0 else 0
                    st.markdown(f"""
                    <div class="triplet-card" style="font-size:12px;">
                        <div style="display:flex;justify-content:space-between;padding:4px 0;">
                            <span style="color:#22c55e;">▲ Bullish Accuracy</span>
                            <span style="color:#e2e8f0;font-weight:700;">{bull_acc:.1f}%</span>
                        </div>
                        <div style="display:flex;justify-content:space-between;padding:4px 0;">
                            <span style="color:#ef4444;">▼ Bearish Accuracy</span>
                            <span style="color:#e2e8f0;font-weight:700;">{bear_acc:.1f}%</span>
                        </div>
                    </div>""", unsafe_allow_html=True)
                else:
                    st.info("No resolved predictions yet")

            with col_table:
                st.markdown('<div class="section-header">Recent Predictions</div>', unsafe_allow_html=True)

                def highlight_row(row):
                    if row.get('is_correct') == 1:
                        return ['background-color:rgba(34,197,94,0.08)'] * len(row)
                    elif row.get('is_correct') == 0:
                        return ['background-color:rgba(239,68,68,0.08)'] * len(row)
                    return [''] * len(row)

                display_cols = [c for c in ['timestamp','symbol','direction','entry_price','final_price','forecast_prob','is_correct'] if c in acc_df.columns]
                styled = acc_df[display_cols].style.apply(highlight_row, axis=1)
                st.dataframe(styled, use_container_width=True, height=380)
        else:
            st.info("No prediction data available yet")

    # ── AGENT MEMORY ─────────────────────────────────────────────────
    with tab_mem:
        col_pat, col_mem = st.columns([1, 2])

        with col_pat:
            st.markdown('<div class="section-header">Top Market Patterns</div>', unsafe_allow_html=True)
            patterns = db.get_active_patterns(limit=10)
            if not patterns.empty:
                fig = px.bar(patterns.head(8), x='occurrences', y='pattern_name',
                             orientation='h', color='occurrences',
                             color_continuous_scale='Blues')
                fig.update_layout(template="plotly_dark", paper_bgcolor="#0a0e17",
                                  plot_bgcolor="#0d1520", height=320,
                                  margin=dict(l=0,r=0,t=10,b=0),
                                  coloraxis_showscale=False,
                                  yaxis_title="", xaxis_title="Occurrences")
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No patterns recorded yet")

        with col_mem:
            for agent, color in [("EYAD", "#60a5fa"), ("TAMIM", "#a78bfa"), ("ADNAN", "#f97316")]:
                mem = db.get_recent_memory(agent, limit=4)
                if not mem.empty:
                    with st.expander(f"🧠 {agent} — Recent Memory ({len(mem)} entries)", expanded=False):
                        for _, row in mem.iterrows():
                            ts = str(row.get('timestamp',''))[:16]
                            insight_type = str(row.get('insight_type',''))
                            content = str(row.get('content',''))[:200]
                            st.markdown(f"""
                            <div style="border-left:3px solid {color};padding:6px 10px;
                                        margin-bottom:6px;background:#0d1520;border-radius:0 6px 6px 0;">
                                <div style="color:{color};font-size:11px;font-weight:600;">{insight_type} · {ts}</div>
                                <div style="color:#94a3b8;font-size:12px;margin-top:2px;">{content}</div>
                            </div>""", unsafe_allow_html=True)

    # ── PERFORMANCE ───────────────────────────────────────────────────
    with tab_perf:
        st.markdown('<div class="section-header">Prediction Confidence Distribution</div>', unsafe_allow_html=True)
        acc_df2 = db.get_accuracy_report(limit=200)
        if not acc_df2.empty and 'forecast_prob' in acc_df2.columns:
            resolved2 = acc_df2[acc_df2['final_price'].notnull()].copy()
            if not resolved2.empty:
                # Calibration chart: confidence buckets vs actual accuracy
                resolved2['conf_bucket'] = pd.cut(resolved2['forecast_prob'],
                                                   bins=[0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.01],
                                                   labels=['<40%','40-50%','50-60%','60-70%','70-80%','80-90%','>90%'])
                cal = resolved2.groupby('conf_bucket', observed=True)['is_correct'].agg(['mean','count']).reset_index()
                cal.columns = ['bucket','accuracy','count']

                fig = go.Figure()
                fig.add_trace(go.Bar(x=cal['bucket'], y=cal['accuracy']*100,
                                     marker_color='#2563eb', name='Actual Accuracy',
                                     text=[f"{v:.0f}%" for v in cal['accuracy']*100],
                                     textposition='outside'))
                fig.add_hline(y=50, line_color='#6b7fa3', line_dash='dash', annotation_text='50% baseline')
                fig.update_layout(
                    template="plotly_dark", paper_bgcolor="#0a0e17", plot_bgcolor="#0d1520",
                    height=320, margin=dict(l=0,r=0,t=20,b=0),
                    yaxis_range=[0, 105], yaxis_title="Accuracy (%)", xaxis_title="Confidence Bucket"
                )
                st.plotly_chart(fig, use_container_width=True)

                # Cumulative P&L trend (simulated from accuracy)
                st.markdown('<div class="section-header">Signal Accuracy Over Time</div>', unsafe_allow_html=True)
                acc_df2_sorted = acc_df2[acc_df2['final_price'].notnull()].sort_values('timestamp')
                if not acc_df2_sorted.empty and len(acc_df2_sorted) >= 3:
                    acc_df2_sorted['cumulative_correct'] = acc_df2_sorted['is_correct'].cumsum()
                    acc_df2_sorted['total_so_far'] = range(1, len(acc_df2_sorted)+1)
                    acc_df2_sorted['rolling_accuracy'] = acc_df2_sorted['cumulative_correct'] / acc_df2_sorted['total_so_far'] * 100

                    fig2 = go.Figure()
                    fig2.add_trace(go.Scatter(
                        x=acc_df2_sorted['timestamp'], y=acc_df2_sorted['rolling_accuracy'],
                        fill='tozeroy', fillcolor='rgba(37,99,235,0.12)',
                        line=dict(color='#2563eb', width=2), name='Rolling Accuracy'
                    ))
                    fig2.add_hline(y=50, line_color='#6b7fa3', line_dash='dash')
                    fig2.update_layout(
                        template="plotly_dark", paper_bgcolor="#0a0e17", plot_bgcolor="#0d1520",
                        height=280, margin=dict(l=0,r=0,t=10,b=0),
                        yaxis_title="Accuracy (%)", xaxis_title=""
                    )
                    st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("Not enough data for performance charts")


# ══════════════════════════════════════════════════════════════════════
#  PAGE 4: SYSTEM LOGS
# ══════════════════════════════════════════════════════════════════════

def render_logs():
    st.markdown('<div style="font-size:22px;font-weight:800;color:#e2e8f0;padding:4px 0 18px;">📋 System Logs & Execution</div>', unsafe_allow_html=True)

    tab_sys, tab_trades, tab_model = st.tabs(["🖥️ System State", "💹 Trade Log", "🤖 Model Status"])

    with tab_sys:
        st.markdown('<div class="section-header">Database State Keys</div>', unsafe_allow_html=True)
        import sqlite3
        try:
            with sqlite3.connect("triplet_trading.db") as conn:
                state_df = pd.read_sql_query(
                    "SELECT key, substr(value,1,120) as value, updated_at FROM system_state ORDER BY updated_at DESC",
                    conn
                )
            if not state_df.empty:
                st.dataframe(state_df, use_container_width=True, height=400)
        except Exception as e:
            st.error(f"DB read error: {e}")

        st.markdown('<div class="section-header" style="margin-top:16px;">Orchestrator Configuration</div>', unsafe_allow_html=True)
        s = load_s()
        with st.expander("Current settings.json", expanded=False):
            st.json(s)

    with tab_trades:
        st.markdown('<div class="section-header">Executed Tickets</div>', unsafe_allow_html=True)
        try:
            import sqlite3
            with sqlite3.connect("triplet_trading.db") as conn:
                tickets_df = pd.read_sql_query(
                    "SELECT * FROM tickets ORDER BY timestamp DESC LIMIT 100", conn
                )
            if not tickets_df.empty:
                def color_type(val):
                    if val == "BUY":
                        return "color: #22c55e; font-weight:700"
                    elif val == "SELL":
                        return "color: #ef4444; font-weight:700"
                    return ""
                st.dataframe(
                    tickets_df.style.applymap(color_type, subset=['type']),
                    use_container_width=True, height=400
                )
            else:
                st.info("No trades executed yet")
        except Exception as e:
            st.error(f"Could not load trades: {e}")

    with tab_model:
        st.markdown('<div class="section-header">LLM Interface — Model Status</div>', unsafe_allow_html=True)
        try:
            from llm_interface import LLMInterface
            dead  = LLMInterface._dead_models
            quar  = LLMInterface._quarantine
            sticky = LLMInterface._sticky

            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown('<div class="section-header">📌 Sticky (Active) Models</div>', unsafe_allow_html=True)
                if sticky:
                    for alias, idx in sticky.items():
                        st.markdown(f"""
                        <div style="padding:6px 10px;border-bottom:1px solid #1a2035;font-size:12px;">
                            <span style="color:#7c93b8;">{alias}</span><br>
                            <span style="color:#60a5fa;">→ index {idx}</span>
                        </div>""", unsafe_allow_html=True)
                else:
                    st.markdown('<div style="color:#475569;font-size:12px;">No sticky models set</div>', unsafe_allow_html=True)

            with c2:
                st.markdown('<div class="section-header">☠️ Dead Models</div>', unsafe_allow_html=True)
                if any(dead.values()):
                    for alias, models in dead.items():
                        for m in models:
                            st.markdown(f'<div style="color:#ef4444;font-size:12px;padding:3px 6px;">✕ {m} ({alias})</div>', unsafe_allow_html=True)
                else:
                    st.markdown('<div style="color:#22c55e;font-size:12px;padding:6px;">All models alive</div>', unsafe_allow_html=True)

            with c3:
                st.markdown('<div class="section-header">⏳ Quarantined Models</div>', unsafe_allow_html=True)
                now = time.time()
                if quar:
                    for m, exp in quar.items():
                        remaining = max(0, exp - now)
                        st.markdown(f'<div style="color:#f59e0b;font-size:12px;padding:3px 6px;">⏳ {m[:30]}<br><span style="color:#6b7fa3;">{remaining:.0f}s remaining</span></div>', unsafe_allow_html=True)
                else:
                    st.markdown('<div style="color:#22c55e;font-size:12px;padding:6px;">No models quarantined</div>', unsafe_allow_html=True)
        except Exception as e:
            st.error(f"Could not load LLM status: {e}")


# ══════════════════════════════════════════════════════════════════════
#  PAGE 5: CONTROL PANEL
# ══════════════════════════════════════════════════════════════════════

def render_control_panel():
    st.markdown('<div style="font-size:22px;font-weight:800;color:#e2e8f0;padding:4px 0 18px;">🕹️ Control Panel</div>', unsafe_allow_html=True)
    s = load_s()

    # ── Emergency controls ────────────────────────────────────────
    st.markdown('<div class="section-header">⚠️ Emergency Controls</div>', unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown('<div class="triplet-card">', unsafe_allow_html=True)
        st.markdown("**🚨 Emergency Kill Switch**")
        st.markdown('<div style="color:#94a3b8;font-size:12px;margin-bottom:10px;">Halts all trading immediately and closes no positions</div>', unsafe_allow_html=True)
        if st.button("🚨 EMERGENCY HALT", type="primary", key="ks_btn", use_container_width=True):
            s["global"]["is_running"] = False
            s["global"]["emergency_kill_switch"] = True
            save_s(s)
            st.error("⛔ System HALTED — All trading stopped")
            st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    with c2:
        st.markdown('<div class="triplet-card">', unsafe_allow_html=True)
        st.markdown("**▶️ Start / Resume System**")
        st.markdown('<div style="color:#94a3b8;font-size:12px;margin-bottom:10px;">Re-enables trading engine</div>', unsafe_allow_html=True)
        if st.button("▶️ START SYSTEM", key="start_btn", use_container_width=True):
            s["global"]["is_running"] = True
            s["global"]["emergency_kill_switch"] = False
            save_s(s)
            st.success("✅ System STARTED")
            st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    with c3:
        st.markdown('<div class="triplet-card">', unsafe_allow_html=True)
        st.markdown("**🔄 Reset to Defaults**")
        st.markdown('<div style="color:#94a3b8;font-size:12px;margin-bottom:10px;">Resets all parameters to safe defaults</div>', unsafe_allow_html=True)
        if st.button("🔄 RESET DEFAULTS", key="reset_btn", use_container_width=True):
            from settings_manager import DEFAULT_SETTINGS
            cur = load_s()
            # Keep MT5 creds and running state
            new_s = DEFAULT_SETTINGS.copy()
            new_s["mt5"] = cur.get("mt5", {})
            new_s["global"]["is_running"] = cur["global"].get("is_running", False)
            save_s(new_s)
            st.success("✅ Settings reset to defaults")
            st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    st.divider()

    # ── Quick parameter adjustment ────────────────────────────────
    st.markdown('<div class="section-header">⚡ Quick Adjustments</div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)

    with c1:
        st.markdown("**Risk Dial**")
        risk_quick = st.slider("Risk Per Trade (%)", 0.1, 5.0,
                               float(s["tamim"].get("risk_per_trade_pct", 1.0)), step=0.1,
                               key="risk_quick")
        aggr_quick = st.select_slider("Aggression", ["CONSERVATIVE", "NEUTRAL", "AGGRESSIVE"],
                                       value=s["tamim"].get("aggression_level", "NEUTRAL"),
                                       key="aggr_quick")

        if st.button("⚡ Apply Risk Changes", key="apply_risk"):
            s["tamim"]["risk_per_trade_pct"] = risk_quick
            s["tamim"]["aggression_level"]   = aggr_quick
            save_s(s)
            st.success("✅ Risk settings updated!")

    with c2:
        st.markdown("**Target & Drawdown**")
        daily_tgt_q = st.number_input("Daily Target (%)", 1.0, 200.0,
                                       float(s["global"].get("daily_target_pct", 20.0)), step=1.0,
                                       key="tgt_quick")
        max_dd_q    = st.number_input("Max Drawdown (%)", 1.0, 50.0,
                                       float(s["global"].get("max_dd_pct", 8.0)), step=0.5,
                                       key="dd_quick")

        if st.button("⚡ Apply Target Changes", key="apply_tgt"):
            s["global"]["daily_target_pct"] = daily_tgt_q
            s["global"]["max_dd_pct"]       = max_dd_q
            save_s(s)
            st.success("✅ Targets updated!")

    st.divider()

    # ── Position management ───────────────────────────────────────
    st.markdown('<div class="section-header">📋 Position Management</div>', unsafe_allow_html=True)
    import MetaTrader5 as mql

    try:
        positions = mql.positions_get(symbol="BTCUSD") or []
    except Exception:
        positions = []

    if positions:
        pos_data = []
        for p in positions:
            pos_data.append({
                "Ticket": p.ticket,
                "Type": "BUY" if p.type == 0 else "SELL",
                "Volume": p.volume,
                "Open Price": f"{p.price_open:.2f}",
                "Current": f"{p.price_current:.2f}",
                "P&L $": f"+{p.profit:.2f}" if p.profit >= 0 else f"{p.profit:.2f}",
                "Magic": p.magic,
                "Comment": p.comment,
            })
        pos_df = pd.DataFrame(pos_data)
        st.dataframe(pos_df, use_container_width=True, height=220)

        c1, c2 = st.columns(2)
        with c1:
            st.markdown('<div class="alert-box alert-danger">⚠️ Close ALL positions immediately</div>', unsafe_allow_html=True)
            confirm_close = st.checkbox("I confirm: Close all positions NOW", key="confirm_all")
            if confirm_close:
                if st.button("🚫 CLOSE ALL POSITIONS", type="primary", key="close_all_btn"):
                    from tools import get_account_status
                    import MetaTrader5 as mql2
                    closed = 0
                    for pos in mql2.positions_get(symbol="BTCUSD") or []:
                        tick      = mql2.symbol_info_tick("BTCUSD")
                        close_type = mql2.ORDER_TYPE_SELL if pos.type == 0 else mql2.ORDER_TYPE_BUY
                        price     = tick.bid if pos.type == 0 else tick.ask
                        req = {
                            "action": mql2.TRADE_ACTION_DEAL, "symbol": "BTCUSD",
                            "volume": pos.volume, "type": close_type, "position": pos.ticket,
                            "price": price, "magic": pos.magic, "comment": "MANUAL_CLOSE",
                            "type_time": mql2.ORDER_TIME_GTC, "type_filling": mql2.ORDER_FILLING_IOC,
                        }
                        res = mql2.order_send(req)
                        if res and res.retcode == mql2.TRADE_RETCODE_DONE:
                            closed += 1
                    st.success(f"✅ Closed {closed} positions")
                    st.rerun()
        with c2:
            st.markdown('<div class="alert-box alert-warn">⚠️ Toggle trading engine</div>', unsafe_allow_html=True)
            is_r = s["global"].get("is_running", False)
            new_state = st.toggle("Trading Engine Active", value=is_r, key="engine_toggle")
            if new_state != is_r:
                s["global"]["is_running"] = new_state
                save_s(s)
                state_str = "STARTED" if new_state else "PAUSED"
                st.success(f"✅ Engine {state_str}")
                st.rerun()
    else:
        st.markdown('<div class="alert-box alert-info">No open positions at the moment</div>', unsafe_allow_html=True)

        is_r = s["global"].get("is_running", False)
        new_state = st.toggle("Trading Engine Active", value=is_r, key="engine_toggle_empty")
        if new_state != is_r:
            s["global"]["is_running"] = new_state
            save_s(s)
            st.rerun()


# ══════════════════════════════════════════════════════════════════════
#  SIDEBAR
# ══════════════════════════════════════════════════════════════════════

def render_sidebar():
    s = load_s()
    with st.sidebar:
        # Logo & Title
        st.markdown("""
        <div style="padding:16px 0 8px 0;text-align:center;">
            <div style="font-size:28px;">⚔️</div>
            <div style="font-size:16px;font-weight:800;color:#e2e8f0;letter-spacing:-0.02em;">THE TRIPLET</div>
            <div style="font-size:10px;color:#475569;letter-spacing:0.15em;text-transform:uppercase;">v10.1 Smart Hedge</div>
        </div>
        """, unsafe_allow_html=True)

        st.divider()

        # System status
        is_running = s["global"].get("is_running", False)
        if is_running:
            st.markdown('<div style="text-align:center;margin-bottom:8px;"><span class="badge-running" style="font-size:13px;padding:5px 16px;">● SYSTEM RUNNING</span></div>', unsafe_allow_html=True)
        else:
            st.markdown('<div style="text-align:center;margin-bottom:8px;"><span class="badge-stopped" style="font-size:13px;padding:5px 16px;">■ SYSTEM STOPPED</span></div>', unsafe_allow_html=True)

        # Master toggle
        new_running = st.toggle("Master Orchestrator", value=is_running, key="master_toggle")
        if new_running != is_running:
            s["global"]["is_running"] = new_running
            save_s(s)
            st.rerun()

        st.divider()

        # Quick stats
        try:
            from tools import get_account_status
            acc   = get_account_status()
            pnl   = acc.get("profit", 0)
            bal   = acc.get("balance", 0)
            pc    = "#22c55e" if pnl >= 0 else "#ef4444"
            ps    = "+" if pnl >= 0 else ""
            tgt_u = bal * s["global"].get("daily_target_pct", 20) / 100
            prog  = min(1.0, max(0.0, pnl / tgt_u)) if tgt_u > 0 else 0

            st.markdown(f"""
            <div style="font-size:11px;color:#6b7fa3;margin-bottom:4px;">ACCOUNT SNAPSHOT</div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px;font-size:12px;margin-bottom:8px;">
                <div style="color:#94a3b8;">Balance</div><div style="color:#e2e8f0;text-align:right;">${bal:,.0f}</div>
                <div style="color:#94a3b8;">P&L</div><div style="color:{pc};text-align:right;font-weight:700;">{ps}${pnl:,.2f}</div>
                <div style="color:#94a3b8;">Target</div><div style="color:#e2e8f0;text-align:right;">${tgt_u:,.0f}</div>
            </div>""", unsafe_allow_html=True)
            st.progress(prog, text=f"Target: {prog*100:.0f}%")
        except Exception:
            pass

        st.divider()

        # Navigation
        st.markdown('<div style="font-size:11px;color:#6b7fa3;text-transform:uppercase;letter-spacing:0.1em;margin-bottom:6px;">Navigation</div>', unsafe_allow_html=True)
        page = st.radio("", [
            "📈 Live Monitor",
            "🤖 Agent Config",
            "📊 Reports",
            "📋 System Logs",
            "🕹️ Control Panel",
        ], label_visibility="collapsed")

        st.divider()

        # Kill switch
        if st.button("🚨 EMERGENCY HALT", key="sidebar_kill", use_container_width=True, type="primary"):
            s["global"]["is_running"] = False
            s["global"]["emergency_kill_switch"] = True
            save_s(s)
            st.error("⛔ HALTED")
            st.rerun()

        # Version info
        st.markdown("""
        <div style="margin-top:16px;font-size:10px;color:#2d3d55;text-align:center;">
            The Triplet v10.1<br>Eyad · Tamim · Adnan
        </div>""", unsafe_allow_html=True)

    return page


# ══════════════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════════════

def main():
    model_labels, l2a, _ = get_model_options()
    page = render_sidebar()

    if page == "📈 Live Monitor":
        render_live_monitor()
    elif page == "🤖 Agent Config":
        render_agents_config(model_labels, l2a)
    elif page == "📊 Reports":
        render_reports()
    elif page == "📋 System Logs":
        render_logs()
    elif page == "🕹️ Control Panel":
        render_control_panel()


if __name__ == "__main__":
    main()
