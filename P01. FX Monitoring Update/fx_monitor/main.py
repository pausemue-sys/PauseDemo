"""
FX Monitor — Main Entry Point
------------------------------
Run this script daily (via scheduler or cloud cron) to:
  1. Fetch today's USD/THB rate
  2. Store it in history
  3. Analyze whether today is a good exchange rate
  4. Send alerts via Line Notify + Email
"""

import logging
import sys
from datetime import date

from fx_monitor.fx_fetcher import get_usd_thb_rate
from fx_monitor.rate_analyzer import analyze_rate, save_rate, is_already_saved
from fx_monitor.notifier import send_line_message, send_email

# ── Logging setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def run():
    logger.info("=" * 50)
    logger.info("FX Monitor — Daily Run Starting")
    logger.info("=" * 50)

    today = date.today()

    # ── 1. Fetch rate ─────────────────────────────────────────────────────────
    logger.info("Fetching today's USD/THB rate...")
    try:
        rate_info = get_usd_thb_rate()
    except RuntimeError as e:
        logger.error(f"❌ Could not fetch rate: {e}")
        sys.exit(1)

    logger.info(f"✅ Rate: {rate_info['rate']:.4f} THB/USD  (source: {rate_info['source']})")

    # ── 2. Save to history (skip if already saved today) ─────────────────────
    if is_already_saved(today):
        logger.info("Rate for today already in history — skipping save.")
    else:
        save_rate(rate_info)
        logger.info("Rate saved to history.")

    # ── 3. Analyze ────────────────────────────────────────────────────────────
    analysis = analyze_rate(rate_info["rate"])
    logger.info(
        f"Analysis: {analysis['emoji']} {analysis['verdict']} "
        f"(percentile: {analysis.get('percentile', 'N/A')})"
    )
    logger.info(f"Recommendation: {analysis['recommendation']}")

    # ── 4. Notify ─────────────────────────────────────────────────────────────
    line_ok  = send_line_message(rate_info, analysis)
    email_ok = send_email(rate_info, analysis)

    # ── Summary ───────────────────────────────────────────────────────────────
    logger.info("=" * 50)
    logger.info(f"Line Notify : {'✅ Sent' if line_ok  else '⚠️  Skipped/Failed'}")
    logger.info(f"Email       : {'✅ Sent' if email_ok else '⚠️  Skipped/Failed'}")
    logger.info("FX Monitor — Done.")
    logger.info("=" * 50)


if __name__ == "__main__":
    run()
