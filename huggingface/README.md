---
title: The Triplet V10
emoji: 📈
colorFrom: blue
colorTo: purple
sdk: gradio
sdk_version: "4.44.0"
app_file: app.py
pinned: false
license: mit
---

# The Triplet V10 — Hybrid AI Trading Oracle

- **Eyad** (LLM Oracle): Multi-timeframe analysis, runs every 15 minutes
- **Local GGUF Model**: Qwen2.5-1.5B-Instruct — zero API cost, runs inside the Space
- **CCXT**: Live market data from Binance
- **Hybrid Logic**: Fast execution layer uses cached direction, no API wait per tick
