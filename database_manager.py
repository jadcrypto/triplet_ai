import sqlite3
import pandas as pd
from datetime import datetime

class DatabaseManager:
    def __init__(self, db_path="triplet_trading.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS chains ("
                "chain_id TEXT PRIMARY KEY, "
                "symbol TEXT, "
                "total_lots REAL, "
                "status TEXT, "
                "start_time TIMESTAMP, "
                "end_time TIMESTAMP)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS tickets ("
                "ticket_id INTEGER PRIMARY KEY, "
                "chain_id TEXT, "
                "type TEXT, "
                "price REAL, "
                "lots REAL, "
                "timestamp TIMESTAMP, "
                "FOREIGN KEY (chain_id) REFERENCES chains (chain_id))"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS system_state ("
                "key TEXT PRIMARY KEY, "
                "value TEXT, "
                "updated_at TIMESTAMP)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS agent_memory ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "agent_name TEXT, "
                "insight_type TEXT, "
                "content TEXT, "
                "timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS prediction_accuracy ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
                "symbol TEXT, "
                "direction TEXT, "
                "entry_price REAL, "
                "forecast_prob REAL, "
                "final_price REAL, "
                "is_correct INTEGER DEFAULT 0)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS market_patterns ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "pattern_name TEXT, "
                "setup_description TEXT, "
                "occurrences INTEGER DEFAULT 1, "
                "last_observed TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
            
            cursor.execute("SELECT value FROM system_state WHERE key = 'session_start_time'")
            if not cursor.fetchone():
                cursor.execute(
                    "INSERT INTO system_state (key, value, updated_at) VALUES (?, ?, ?)",
                    ("session_start_time", datetime.now().isoformat(), datetime.now().isoformat())
                )
            
            conn.commit()

    def update_state(self, key, value):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO system_state (key, value, updated_at) VALUES (?, ?, ?)",
                (key, str(value), datetime.now().isoformat())
            )
            conn.commit()

    def get_state(self, key):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM system_state WHERE key = ?", (key,))
            row = cursor.fetchone()
            return row[0] if row else None

    def add_chain(self, chain_id, symbol, lots, status="ACTIVE"):
        """Add or update chain - handles duplicates gracefully"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            # Check if chain exists
            cursor.execute("SELECT total_lots FROM chains WHERE chain_id = ?", (chain_id,))
            existing = cursor.fetchone()
            
            if existing:
                # Update existing chain
                new_lots = existing[0] + lots
                cursor.execute(
                    "UPDATE chains SET total_lots = ? WHERE chain_id = ?",
                    (new_lots, chain_id)
                )
            else:
                # Insert new chain
                cursor.execute(
                    "INSERT INTO chains (chain_id, symbol, total_lots, status, start_time) VALUES (?, ?, ?, ?, ?)",
                    (chain_id, symbol, lots, status, datetime.now().isoformat())
                )
            conn.commit()

    def add_ticket(self, ticket_id, chain_id, order_type, price, lots):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR IGNORE INTO tickets (ticket_id, chain_id, type, price, lots, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                (ticket_id, chain_id, order_type, price, lots, datetime.now().isoformat())
            )
            conn.commit()

    def get_active_chains(self):
        with sqlite3.connect(self.db_path) as conn:
            return pd.read_sql_query("SELECT * FROM chains WHERE status = 'ACTIVE'", conn)

    def get_chain_tickets(self, chain_id):
        with sqlite3.connect(self.db_path) as conn:
            return pd.read_sql_query("SELECT * FROM tickets WHERE chain_id = ?", conn, params=(chain_id,))

    def add_memory(self, agent_name, insight_type, content):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO agent_memory (agent_name, insight_type, content) VALUES (?, ?, ?)",
                (agent_name, insight_type, content)
            )
            conn.commit()

    def get_recent_memory(self, agent_name, limit=5):
        with sqlite3.connect(self.db_path) as conn:
            query = f"SELECT insight_type, content, timestamp FROM agent_memory WHERE agent_name = ? ORDER BY timestamp DESC LIMIT {limit}"
            return pd.read_sql_query(query, conn, params=(agent_name,))

    def upsert_pattern(self, pattern_name, description):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, occurrences FROM market_patterns WHERE pattern_name = ?", (pattern_name,))
            row = cursor.fetchone()
            if row:
                cursor.execute("UPDATE market_patterns SET occurrences = occurrences + 1, last_observed = CURRENT_TIMESTAMP WHERE id = ?", (row[0],))
            else:
                cursor.execute("INSERT INTO market_patterns (pattern_name, setup_description) VALUES (?, ?)", (pattern_name, description))
            conn.commit()

    def get_active_patterns(self, limit=5):
        with sqlite3.connect(self.db_path) as conn:
            return pd.read_sql_query(
                "SELECT pattern_name, occurrences FROM market_patterns ORDER BY occurrences DESC LIMIT ?",
                conn, params=(limit,)
            )

    def add_prediction(self, symbol, direction, price, prob):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO prediction_accuracy (symbol, direction, entry_price, forecast_prob) VALUES (?, ?, ?, ?)",
                (symbol, direction, price, prob)
            )
            conn.commit()

    def update_past_predictions(self, current_price):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE prediction_accuracy "
                "SET final_price = ?, "
                "is_correct = CASE "
                "WHEN (direction = 'BULLISH' AND ? > entry_price) THEN 1 "
                "WHEN (direction = 'BEARISH' AND ? < entry_price) THEN 1 "
                "ELSE 0 END "
                "WHERE final_price IS NULL AND timestamp < datetime('now', '-5 minutes')",
                (current_price, current_price, current_price)
            )
            conn.commit()

    def get_accuracy_report(self, limit=10):
        with sqlite3.connect(self.db_path) as conn:
            return pd.read_sql_query(
                "SELECT * FROM prediction_accuracy ORDER BY timestamp DESC LIMIT ?",
                conn, params=(limit,)
            )
