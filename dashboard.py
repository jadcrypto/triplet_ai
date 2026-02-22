import streamlit as st
import pandas as pd
import json
from datetime import datetime
import plotly.graph_objects as go

from database_manager import DatabaseManager
from mt5_interface import MT5Interface
from settings_manager import load_settings, save_settings
from llm_interface import get_available_models, FREE_OPENROUTER_MODELS

# Initialize components
db = DatabaseManager()
mt5 = MT5Interface()

st.set_page_config(page_title="The Triplet - Command Center", layout="wide", initial_sidebar_state="expanded")

def get_model_options():
    available_models = get_available_models()
    settings = load_settings()
    for agent in ["eyad", "tamim", "adnan"]:
        if settings[agent]["model"] not in available_models:
            available_models.append(settings[agent]["model"])
            
    free_display_names = {m["id"]: m["name"] for m in FREE_OPENROUTER_MODELS}
    
    def model_display_label(alias):
        if alias in free_display_names:
            return free_display_names[alias]
        return alias
        
    model_labels = [model_display_label(m) for m in available_models]
    label_to_alias = {model_display_label(m): m for m in available_models}
    
    return model_labels, label_to_alias, available_models

def get_model_index(model_labels, label_to_alias, model_alias):
    for label, alias in label_to_alias.items():
        if alias == model_alias:
            try:
                return model_labels.index(label)
            except ValueError:
                return 0
    return 0

@st.fragment(run_every="5s")
def render_live_monitor():
    st.header("📈 المراقبة الحية (Live Monitor)")
    
    from tools import get_account_status
    acc = get_account_status()
    
    # Metrics Row
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Balance (الرصيد)", f"${acc.get('balance', 0):,.2f}")
    col2.metric("Equity (السيولة)", f"${acc.get('equity', 0):,.2f}")
    pnl = acc.get('profit', 0)
    col3.metric("Floating P&L (الربح العائم)", f"${pnl:+,.2f}", delta_color="normal")
    margin_lvl = acc.get('margin_level', 0)
    col4.metric("Margin Level (مستوى الهامش)", f"{margin_lvl:.0f}%", delta_color="off")
    status_label = "🟢 Connected" if acc.get('connected') else "🔴 Disconnected"
    col5.metric("MT5 Status", status_label)
    
    st.markdown("---")
    
    col_chart, col_align = st.columns([3, 1])
    with col_chart:
        st.subheader("📊 رسم الشموع اليابانية (BTCUSD)")
        if mt5.connected:
            rates = mt5.get_market_data("BTCUSD", count=100)
            if rates is not None and not rates.empty:
                fig = go.Figure(data=[go.Candlestick(x=rates['time'],
                                open=rates['open'],
                                high=rates['high'],
                                low=rates['low'],
                                close=rates['close'])])
                fig.update_layout(height=400, margin=dict(l=0, r=0, t=30, b=0), template="plotly_dark")
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.warning("No market data available or MT5 is returning empty rates.")
        else:
            st.warning("MT5 Disconnected. Cannot load chart.")
            
    with col_align:
        st.subheader("⏱️ التوافق الزمني (Eyad)")
        digest = json.loads(db.get_state("market_digest_cache") or "{}")
        
        tfs = ["H4", "H1", "M15", "M5", "M1"]
        for tf in tfs:
            tf_data = digest.get(tf, {})
            direction = "NEUTRAL"
            if isinstance(tf_data, dict):
                trend = tf_data.get("trend", "FLAT")
                if trend == "UP": direction = "BULLISH"
                elif trend == "DOWN": direction = "BEARISH"
            
            color = "gray"
            icon = "➖"
            if direction == "BULLISH":
                color = "green"
                icon = "🟢"
            elif direction == "BEARISH":
                color = "red"
                icon = "🔴"
                
            st.markdown(f"**{tf}**: {icon} :{color}[{direction}]")


def render_agents_config(model_labels, label_to_alias):
    st.header("🤖 إعدادات الوكلاء (AI Agents Config)")
    settings = load_settings()
    
    tab_eyad, tab_tamim, tab_adnan = st.tabs(["👁️ Eyad (Oracle)", "🧠 Tamim (Strategist)", "⚔️ Adnan (Executioner)"])
    
    with tab_eyad:
        st.subheader("إعدادات إياد - المحلل")
        c1, c2, c3 = st.columns(3)
        with c1:
            eyad_index = get_model_index(model_labels, label_to_alias, settings["eyad"]["model"])
            eyad_model_label = st.selectbox("Intelligence Model", model_labels, index=eyad_index, key="eyad_mod")
            eyad_model = label_to_alias.get(eyad_model_label, eyad_model_label)
            rsi_p = st.number_input("RSI Period", 5, 50, int(settings["eyad"].get("rsi_period", 14)))
        with c2:
            atr_p = st.number_input("ATR Period", 5, 50, int(settings["eyad"].get("atr_period", 14)))
            bb_std = st.slider("Bollinger Std Dev", 1.0, 5.0, float(settings["eyad"].get("bb_std_dev", 2.0)))
        with c3:
            use_div = st.toggle("Detect Divergences (الدايفرجنس)", value=settings["eyad"].get("use_divergence", True))
            min_conf = st.slider("Min Confidence", 0.1, 1.0, float(settings["eyad"].get("min_confidence", 0.7)))
            
        if st.button("حفظ إعدادات إياد", key="save_eyad"):
            settings["eyad"].update({
                "model": eyad_model, "rsi_period": rsi_p, "atr_period": atr_p, 
                "bb_std_dev": bb_std, "use_divergence": use_div, "min_confidence": min_conf
            })
            save_settings(settings)
            st.success("تم حفظ إعدادات إياد بنجاح!")
            
    with tab_tamim:
        st.subheader("إعدادات تميم - الاستراتيجي")
        c1, c2, c3 = st.columns(3)
        with c1:
            tamim_index = get_model_index(model_labels, label_to_alias, settings["tamim"]["model"])
            tamim_model_label = st.selectbox("Strategist Model", model_labels, index=tamim_index, key="tam_mod")
            tamim_model = label_to_alias.get(tamim_model_label, tamim_model_label)
            risk_pct = st.slider("Risk Per Trade (%)", 0.1, 10.0, float(settings["tamim"]["risk_per_trade_pct"]))
        with c2:
            martingale = st.number_input("Martingale Multiplier", 1.0, 5.0, float(settings["tamim"]["martingale_multiplier"]))
            max_chains = st.number_input("Max Concurrent Chains", 1, 10, int(settings["tamim"].get("max_concurrent_chains", 3)))
        with c3:
            aggression = st.select_slider("Aggression Level", options=["CONSERVATIVE", "NEUTRAL", "AGGRESSIVE"], value=settings["tamim"].get("aggression_level", "NEUTRAL"))
            
        if st.button("حفظ إعدادات تميم", key="save_tamim"):
            settings["tamim"].update({
                "model": tamim_model, "risk_per_trade_pct": risk_pct, 
                "martingale_multiplier": martingale, "max_concurrent_chains": max_chains, 
                "aggression_level": aggression
            })
            save_settings(settings)
            st.success("تم حفظ إعدادات تميم بنجاح!")

    with tab_adnan:
        st.subheader("إعدادات عدنان - المنفذ")
        c1, c2, c3 = st.columns(3)
        with c1:
            adnan_index = get_model_index(model_labels, label_to_alias, settings["adnan"]["model"])
            adnan_model_label = st.selectbox("Executioner Model", model_labels, index=adnan_index, key="adn_mod")
            adnan_model = label_to_alias.get(adnan_model_label, adnan_model_label)
            margin_th = st.number_input("Emergency Margin Threshold (%)", 50, 1000, int(settings["adnan"]["margin_threshold"]))
        with c2:
            max_slips = st.number_input("Max Slippage (Pts)", 1, 2000, int(settings["adnan"]["max_slippage"]))
            max_sprd = st.number_input("Max Spread (Pts)", 1, 10000, int(settings["adnan"].get("max_spread", 5000)))
        with c3:
            use_trail = st.toggle("Enable Trailing Stop (تتبع الربح)", value=settings["adnan"].get("use_trailing_stop", False))
            
        if st.button("حفظ إعدادات عدنان", key="save_adnan"):
            settings["adnan"].update({
                "model": adnan_model, "margin_threshold": margin_th, 
                "max_slippage": max_slips, "max_spread": max_sprd, 
                "use_trailing_stop": use_trail
            })
            save_settings(settings)
            st.success("تم حفظ إعدادات عدنان بنجاح!")


def render_reports():
    st.header("📊 التقارير وأداء الحساب (Reports & Analytics)")
    
    st.subheader("سلاسل الاستراتيجية النشطة (Active Chains)")
    active_chains = db.get_active_chains()
    if not active_chains.empty:
        st.dataframe(active_chains, use_container_width=True)
    else:
        st.info("لا توجد سلاسل أوامر نشطة حالياً.")
        
    st.divider()
    
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("🎯 دقة توقعات إياد (Oracle Precision Rate)")
        accuracy_df = db.get_accuracy_report(limit=20)
        if not accuracy_df.empty:
            total_resolved = accuracy_df[accuracy_df['final_price'].notnull()].shape[0]
            if total_resolved > 0:
                correct_count = accuracy_df['is_correct'].sum()
                rate = (correct_count / total_resolved) * 100
                
                # Pie chart
                fig = go.Figure(data=[go.Pie(labels=['Correct', 'Incorrect'], values=[correct_count, total_resolved - correct_count], hole=.4)])
                fig.update_layout(height=300, margin=dict(l=20, r=20, t=30, b=20), template="plotly_dark")
                st.plotly_chart(fig, use_container_width=True)
                
                st.metric("Oracle Precision Rate", f"{rate:.1f}%")
                
                def highlight_correct(s):
                    return ['background-color: rgba(40,167,69,0.2)' if v == 1 else 'background-color: rgba(220,53,69,0.2)' if v == 0 else '' for v in s]

                st.dataframe(accuracy_df.style.apply(highlight_correct, subset=['is_correct']), use_container_width=True)
            else:
                 st.info("لا توجد بيانات توقعات مكتملة.")
        else:
            st.info("لا توجد بيانات كافية لحساب دقة التوقعات.")
            
    with col2:
        st.subheader("🧠 الذاكرة الدائمة (Permanent Memory)")
        patterns = db.get_active_patterns()
        if not patterns.empty:
            st.dataframe(patterns, use_container_width=True)
        else:
            st.info("لم يتم تسجيل أي أنماط بعد.")
            
        st.write("الدروس المستفادة حديثاً:")
        for agent in ["EYAD", "TAMIM", "ADNAN"]:
            mem = db.get_recent_memory(agent, limit=3)
            if not mem.empty:
                with st.expander(f"دروس {agent}"):
                    st.table(mem)

def render_logs():
    st.header("📋 سجلات النظام وعمليات التنفيذ (System Logs)")
    st.info("سيتم عرض السجلات الفنية وتنفيذات الأوامر هنا لتوفير نظرة شفافة على الانزلاق السعري (Slippage) وفروق الأسعار (Spread) وعمليات النظام ككل.")
    # Fetch logs if available in the database
    # Assuming there might be a logs table, or it can be a future implementation point.
    st.caption("أنت في صفحة السجلات.")

def main_dashboard():
    model_labels, label_to_alias, _ = get_model_options()
    settings = load_settings()
    
    with st.sidebar:
        st.title("🛡️ The Triplet")
        st.caption("أنظمة التحكم الذاتي (Command Center)")
        
        st.divider()
        st.header("🌐 حالة النظام")
        
        is_running = st.toggle("🚀 Master Orchestrator", value=settings["global"]["is_running"])
        if is_running != settings["global"]["is_running"]:
            settings["global"]["is_running"] = is_running
            save_settings(settings)
            st.rerun()
            
        if is_running:
            st.success("الحالة: متصل ويعمل ✅")
        else:
            st.warning("الحالة: متوقف (Standby) ⏸️")
            
        st.divider()
        
        # Navigation
        st.subheader("القائمة الرئيسية")
        page = st.radio("Navigation", [
            "📈 المراقبة الحية", 
            "🤖 إعدادات الوكلاء", 
            "📊 التقارير والأداء", 
            "📋 السجلات والتنفيذ"
        ], label_visibility="collapsed")
        
        st.divider()
        
        if st.button("🚨 إيقاف الطوارئ (KILL SWITCH)", type="primary", use_container_width=True):
            settings["global"]["is_running"] = False
            settings["global"]["emergency_kill_switch"] = True
            save_settings(settings)
            st.error("تم إيقاف النظام بالكامل (HALTED)")
            st.rerun()

    # Routing
    if page == "📈 المراقبة الحية":
        render_live_monitor()
    elif page == "🤖 إعدادات الوكلاء":
        render_agents_config(model_labels, label_to_alias)
    elif page == "📊 التقارير والأداء":
        render_reports()
    elif page == "📋 السجلات والتنفيذ":
        render_logs()

if __name__ == "__main__":
    main_dashboard()
