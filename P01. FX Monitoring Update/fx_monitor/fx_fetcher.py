"""
FX Rate Fetcher
---------------
Fetches USD/THB rates from:
  1. Bank of Thailand (BOT) official API  ← primary source
  2. ExchangeRate-API (free tier)         ← fallback
Returns the best buying rate (how many THB you get per 1 USD).
"""

import requests
from datetime import date, datetime
import logging

logger = logging.getLogger(__name__)


# ── Bank of Thailand API ─────────────────────────────────────────────────────
BOT_API_URL = (
    "https://apigw1.bot.or.th/bot/public/Stat-ExchangeRate/v2/DAILY_AVG_EXG_RATE/"
    "?start_period={date}&end_period={date}&currency=USD"
)
# No auth needed for this endpoint (public)


def fetch_bot_rate(for_date: date | None = None) -> float | None:
    """
    Fetch the official Bank of Thailand average USD/THB exchange rate.
    Returns THB per 1 USD, or None if unavailable.
    """
    target = for_date or date.today()
    date_str = target.strftime("%Y-%m-%d")
    url = BOT_API_URL.format(date=date_str)

    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        # Navigate BOT response structure
        result = (
            data.get("result", {})
                .get("data", {})
                .get("data_detail", [])
        )
        if result:
            # 'selling_sight' = rate banks sell USD (you receive THB when selling USD)
            rate = result[0].get("selling_sight")
            if rate:
                logger.info(f"BOT rate for {date_str}: {rate} THB/USD")
                return float(rate)
    except Exception as e:
        logger.warning(f"BOT API failed: {e}")

    return None


# ── ExchangeRate-API Fallback ────────────────────────────────────────────────
EXCHANGERATE_API_URL = "https://open.er-api.com/v6/latest/USD"


def fetch_fallback_rate() -> float | None:
    """
    Fallback: fetch USD/THB from free ExchangeRate-API (no key needed for open tier).
    Returns THB per 1 USD, or None if unavailable.
    """
    try:
        resp = requests.get(EXCHANGERATE_API_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        rate = data.get("rates", {}).get("THB")
        if rate:
            logger.info(f"Fallback rate: {rate} THB/USD")
            return float(rate)
    except Exception as e:
        logger.warning(f"Fallback API failed: {e}")

    return None


# ── Public API ───────────────────────────────────────────────────────────────
def get_usd_thb_rate() -> dict:
    """
    Get today's USD→THB rate from the best available source.

    Returns:
        {
            "rate": float,       # THB per 1 USD
            "source": str,       # Where the rate came from
            "date": str,         # YYYY-MM-DD
            "fetched_at": str,   # ISO timestamp
        }
    """
    today = date.today()

    rate = fetch_bot_rate(today)
    source = "Bank of Thailand (BOT)"

    if rate is None:
        logger.warning("BOT rate unavailable, trying fallback...")
        rate = fetch_fallback_rate()
        source = "ExchangeRate-API (fallback)"

    if rate is None:
        raise RuntimeError("All FX rate sources failed. Check internet connection.")

    return {
        "rate": rate,
        "source": source,
        "date": today.isoformat(),
        "fetched_at": datetime.now().isoformat(),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    result = get_usd_thb_rate()
    print(f"\n✅ Today's USD/THB rate: {result['rate']:.4f}")
    print(f"   Source : {result['source']}")
    print(f"   Date   : {result['date']}")
