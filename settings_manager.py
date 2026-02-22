import json
import os

SETTINGS_FILE = "settings.json"

DEFAULT_SETTINGS = {
    "global": {
        "daily_target_pct": 25.0,
        "max_dd_pct": 15.0,
        "is_running": False,
        "magic_number": 777888,
        "emergency_kill_switch": False,
        "profit_target_pct": 1.5,
        "trailing_stop_activation_pct": 1.0,
        "trailing_stop_step_pct": 0.2
    },
    "mt5": {
        "login": None,
        "password": None,
        "server": None
    },
    "eyad": {
        "model": "oracle-model",
        "rsi_period": 14,
        "atr_period": 14,
        "bb_std_dev": 2.0,
        "use_divergence": True,
        "sentiment_weight": 0.5,
        "min_confidence": 0.7
    },
    "tamim": {
        "model": "strategist-model",
        "risk_per_trade_pct": 1.0,
        "martingale_multiplier": 1.5,
        "hedge_threshold_pct": 2.0,
        "max_concurrent_chains": 3,
        "aggression_level": "NEUTRAL",
        "min_tf_alignment": "M15"
    },
    "adnan": {
        "model": "executioner-model",
        "margin_threshold": 200,
        "max_slippage": 500,
        "max_spread": 3000,
        "tp_buffer_points": 50,
        "sl_buffer_points": 100,
        "use_trailing_stop": False
    }
}

def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        save_settings(DEFAULT_SETTINGS)
        return DEFAULT_SETTINGS
    with open(SETTINGS_FILE, "r") as f:
        return json.load(f)

def save_settings(settings):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(settings, f, indent=4)

def update_agent_setting(agent, key, value):
    settings = load_settings()
    if agent in settings:
        settings[agent][key] = value
        save_settings(settings)
