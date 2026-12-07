"""
Rate Analyzer
-------------
Loads historical rate data and decides whether today's rate is good.

Verdict logic:
  🟢 GREAT  — today's rate beats the top {GOOD_RATE_PERCENTILE}% of recent days
  🟡 OK     — rate is average (40th–70th percentile)
  🔴 WAIT   — rate is below average; better to hold
"""

import csv
import os
import logging
import numpy as np
from datetime import date, timedelta
from pathlib import Path

from fx_monitor.config import DATA_FILE, ANALYSIS_DAYS, GOOD_RATE_PERCENTILE

logger = logging.getLogger(__name__)


# ── History I/O ──────────────────────────────────────────────────────────────
def _ensure_data_dir():
    Path(DATA_FILE).parent.mkdir(parents=True, exist_ok=True)


def load_history() -> list[dict]:
    """Load all stored daily rates from CSV."""
    _ensure_data_dir()
    if not os.path.exists(DATA_FILE):
        return []

    with open(DATA_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader)


def save_rate(rate_info: dict) -> None:
    """Append today's rate to the CSV history file."""
    _ensure_data_dir()
    file_exists = os.path.exists(DATA_FILE)
    fieldnames = ["date", "rate", "source", "fetched_at"]

    with open(DATA_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow({k: rate_info.get(k, "") for k in fieldnames})

    logger.info(f"Saved rate {rate_info['rate']} for {rate_info['date']}")


def is_already_saved(for_date: date) -> bool:
    """Return True if we already have a record for this date."""
    history = load_history()
    return any(row["date"] == for_date.isoformat() for row in history)


# ── Analysis ─────────────────────────────────────────────────────────────────
def analyze_rate(today_rate: float) -> dict:
    """
    Compare today_rate against the past ANALYSIS_DAYS days.

    Returns:
        {
            "verdict":      str,   # "GREAT" | "OK" | "WAIT"
            "emoji":        str,   # 🟢 / 🟡 / 🔴
            "percentile":   float, # how today ranks (0–100)
            "avg_rate":     float, # rolling average
            "max_rate":     float, # best rate in window
            "min_rate":     float, # worst rate in window
            "days_in_window": int,
            "recommendation": str, # human-readable advice
        }
    """
    history = load_history()

    # Filter to the analysis window
    cutoff = (date.today() - timedelta(days=ANALYSIS_DAYS)).isoformat()
    window_rates = [
        float(row["rate"])
        for row in history
        if row["date"] >= cutoff and row["date"] != date.today().isoformat()
    ]

    if len(window_rates) < 3:
        # Not enough history yet — neutral verdict
        return {
            "verdict": "NEW",
            "emoji": "🆕",
            "percentile": None,
            "avg_rate": today_rate,
            "max_rate": today_rate,
            "min_rate": today_rate,
            "days_in_window": len(window_rates),
            "recommendation": (
                "Not enough history yet to compare. "
                "Keep running the system daily to build up data!"
            ),
        }

    arr = np.array(window_rates)
    avg = float(np.mean(arr))
    max_r = float(np.max(arr))
    min_r = float(np.min(arr))

    # Percentile: what % of past days had a rate LOWER than today?
    percentile = float(np.sum(arr < today_rate) / len(arr) * 100)

    if percentile >= GOOD_RATE_PERCENTILE:
        verdict = "GREAT"
        emoji = "🟢"
        recommendation = (
            f"Today's rate ({today_rate:.4f}) is better than {percentile:.0f}% "
            f"of the past {ANALYSIS_DAYS} days. 💪 This is a GREAT time to exchange!"
        )
    elif percentile >= 40:
        verdict = "OK"
        emoji = "🟡"
        recommendation = (
            f"Today's rate ({today_rate:.4f}) is average. "
            f"It's around the {percentile:.0f}th percentile of the past {ANALYSIS_DAYS} days. "
            f"You could exchange now, or wait for a better opportunity."
        )
    else:
        verdict = "WAIT"
        emoji = "🔴"
        recommendation = (
            f"Today's rate ({today_rate:.4f}) is below average "
            f"(only {percentile:.0f}th percentile over {ANALYSIS_DAYS} days). "
            f"💡 Consider waiting — recent high was {max_r:.4f} THB/USD."
        )

    return {
        "verdict": verdict,
        "emoji": emoji,
        "percentile": percentile,
        "avg_rate": avg,
        "max_rate": max_r,
        "min_rate": min_r,
        "days_in_window": len(window_rates),
        "recommendation": recommendation,
    }
