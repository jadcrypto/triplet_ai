import pandas as pd
import numpy as np
from agents.eyad import Eyad
from agents.tamim import Tamim
from datetime import datetime

def test_agents():
    print("Testing Eyad and Tamim communication...")
    
    # 1. Mock Market Data
    data = {
        'time': pd.date_range(start='2023-01-01', periods=100, freq='T'),
        'open': np.random.uniform(50000, 51000, 100),
        'high': np.random.uniform(51000, 52000, 100),
        'low': np.random.uniform(49000, 50000, 100),
        'close': np.random.uniform(50000, 51000, 100),
        'tick_volume': np.random.randint(10, 100, 100)
    }
    df = pd.DataFrame(data)
    
    # 2. Eyad Analysis
    eyad = Eyad()
    report = eyad.analyze("BTCUSD", df)
    print(f"Eyad Report: {report['market_context']['trend']}")
    
    # 3. Tamim Decision
    tamim = Tamim()
    account_state = {'balance': 10000, 'equity': 10000}
    active_chains = pd.DataFrame() # No active chains
    
    command = tamim.decide(report, account_state, active_chains)
    print(f"Tamim Command: {command['action']} | Reason: {command['logic_reasoning']}")

if __name__ == "__main__":
    test_agents()
