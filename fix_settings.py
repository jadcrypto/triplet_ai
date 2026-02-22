import json
import os

SETTINGS_FILE = "settings.json"

if os.path.exists(SETTINGS_FILE):
    with open(SETTINGS_FILE, "r") as f:
        settings = json.load(f)
    
    # Force BTC-Friendly Updates
    settings["adnan"]["max_spread"] = 5000
    settings["adnan"]["max_slippage"] = 500
    settings["adnan"]["margin_threshold"] = 200
    settings["tamim"]["max_lot_size"] = 1.0 # Ensure this exists
    
    with open(SETTINGS_FILE, "w") as f:
        json.dump(settings, f, indent=4)
    print("SETTINGS_FILE updated with BTC-Resilient values.")
else:
    print("SETTINGS_FILE not found. Defaults will be used.")
