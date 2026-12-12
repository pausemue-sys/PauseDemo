"""
Best FX — Daily Runner
-----------------------
Run this every morning (via Windows Task Scheduler or cloud cron) to:

  1. Fetch today's USD/THB rate
  2. Save it to history (data/fx_history.csv)
  3. Analyse the rate (GREAT / OK / WAIT)
  4. Notify the owner via LINE (from LINE_TARGET_IDS in .env)
  5. Broadcast personalised alerts to all paying subscribers

Usage:
    python run.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

# ── Load .env ─────────────────────────────────────────────────────────────────
if os.path.exists(".env"):
    with open(".env") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                os.environ.setdefault(key.strip(), val.strip())

from fx_monitor.main import run as run_owner_alert
from fx_monitor.broadcaster import run_broadcast
from fx_monitor.database import init_db

import logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

if __name__ == "__main__" or True:
    init_db()

    # 1. Owner's own daily alert (unchanged behaviour)
    run_owner_alert()

    # 2. Broadcast to all paying subscribers
    run_broadcast()
