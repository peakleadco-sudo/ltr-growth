"""Run walk-forward backtests for a sport and select champions.

Usage:  python scripts/run_backtests.py NFL [n_trials]
"""
import json
import logging
import sys
from pathlib import Path

from sportsintel.research import run_full_backtest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
for noisy in ("pymc", "httpx", "matplotlib", "pytensor"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

sport = sys.argv[1].upper()
n_trials = int(sys.argv[2]) if len(sys.argv) > 2 else 15
res = run_full_backtest(sport, n_trials=n_trials)
print(json.dumps(res["champions"], indent=2, default=str)[:4000])
