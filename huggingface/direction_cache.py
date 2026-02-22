"""
direction_cache.py — ذاكرة مؤقتة للاتجاه العام
تُحدَّث كل 15 دقيقة فقط (LLM call)
تنفيذ الطبقة السريعة يقرأ منها مباشرة
"""
import time
import json
from pathlib import Path

CACHE_FILE = Path("/tmp/direction_cache.json")
CACHE_TTL  = 900   # 15 دقيقة


class DirectionCache:
    def __init__(self):
        self._report:      dict  = {}
        self._last_update: float = 0.0
        self._llm_calls:   int   = 0
        self._cache_hits:  int   = 0
        self._load_from_disk()

    def _load_from_disk(self):
        """يُحمّل الـ cache من القرص عند إعادة التشغيل."""
        try:
            if CACHE_FILE.exists():
                data = json.loads(CACHE_FILE.read_text())
                self._report      = data.get("report", {})
                self._last_update = float(data.get("ts", 0.0))
                print(f"[+] Cache loaded from disk: {self._report.get('direction','?')} age={self.age:.0f}s")
        except Exception:
            pass

    def _save_to_disk(self):
        try:
            CACHE_FILE.write_text(json.dumps({
                "report": self._report,
                "ts":     self._last_update,
            }))
        except Exception:
            pass

    @property
    def age(self) -> float:
        return time.time() - self._last_update

    @property
    def is_stale(self) -> bool:
        return self.age >= CACHE_TTL

    def store(self, report: dict):
        self._report      = report
        self._last_update = time.time()
        self._llm_calls  += 1
        self._save_to_disk()

    def get(self) -> dict:
        self._cache_hits += 1
        return self._report

    @property
    def stats(self) -> dict:
        return {
            "llm_calls":  self._llm_calls,
            "cache_hits": self._cache_hits,
            "age_sec":    round(self.age, 1),
            "ttl_sec":    CACHE_TTL,
            "direction":  self._report.get("direction", "N/A"),
            "confidence": self._report.get("prediction_confidence", 0.0),
            "alignment":  self._report.get("alignment", "N/A"),
        }
