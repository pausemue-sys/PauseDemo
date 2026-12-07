"""
Multi-Currency FX Fetcher
--------------------------
Fetches live and historical rates for any currency pair supported
by the Frankfurter / ECB API (free, no key required).

Supported currencies (30):
  AUD BRL CAD CHF CNY CZK DKK EUR GBP HKD HUF IDR ILS INR ISK
  JPY KRW MXN MYR NOK NZD PHP PLN RON SEK SGD THB TRY USD ZAR
"""

import requests
import logging
from datetime import date

logger = logging.getLogger(__name__)

FRANKFURTER_LATEST_URL = "https://api.frankfurter.dev/v1/latest"
FRANKFURTER_HIST_URL   = "https://api.frankfurter.dev/v1/{start}..{end}"

# Full set of currencies supported by Frankfurter/ECB
SUPPORTED_CURRENCIES: set[str] = {
    "AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK",
    "EUR", "GBP", "HKD", "HUF", "IDR", "ILS", "INR",
    "ISK", "JPY", "KRW", "MXN", "MYR", "NOK", "NZD",
    "PHP", "PLN", "RON", "SEK", "SGD", "THB", "TRY",
    "USD", "ZAR",
}

CURRENCY_NAMES: dict[str, str] = {
    "AUD": "Australian Dollar",   "BRL": "Brazilian Real",
    "CAD": "Canadian Dollar",     "CHF": "Swiss Franc",
    "CNY": "Chinese Yuan",        "CZK": "Czech Koruna",
    "DKK": "Danish Krone",        "EUR": "Euro",
    "GBP": "British Pound",       "HKD": "Hong Kong Dollar",
    "HUF": "Hungarian Forint",    "IDR": "Indonesian Rupiah",
    "ILS": "Israeli Shekel",      "INR": "Indian Rupee",
    "ISK": "Icelandic Króna",     "JPY": "Japanese Yen",
    "KRW": "South Korean Won",    "MXN": "Mexican Peso",
    "MYR": "Malaysian Ringgit",   "NOK": "Norwegian Krone",
    "NZD": "New Zealand Dollar",  "PHP": "Philippine Peso",
    "PLN": "Polish Złoty",        "RON": "Romanian Leu",
    "SEK": "Swedish Krona",       "SGD": "Singapore Dollar",
    "THB": "Thai Baht",           "TRY": "Turkish Lira",
    "USD": "US Dollar",           "ZAR": "South African Rand",
}


def parse_pair(text: str) -> tuple[str, str] | None:
    """
    Parse a user-supplied currency pair string into (base, target).

    Accepts: 'USD/THB', 'USD THB', 'usd to thb', 'USD-THB'
    Returns None if either currency is not recognised.
    """
    text = text.upper().strip()
    for sep in ["/", " TO ", "-", " "]:
        if sep in text:
            parts = text.split(sep, 1)
            base, target = parts[0].strip(), parts[1].strip()
            if base in SUPPORTED_CURRENCIES and target in SUPPORTED_CURRENCIES:
                return base, target
            break
    return None


def fetch_pair_rate(base: str, target: str) -> dict | None:
    """
    Fetch the current rate for a single currency pair.

    Returns:
        {
            "pair": "USD/THB",
            "base": "USD",
            "target": "THB",
            "rate": 33.72,
            "date": "2026-11-17",
        }
    or None on failure.
    """
    try:
        resp = requests.get(
            FRANKFURTER_LATEST_URL,
            params={"from": base, "to": target},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        rate = data.get("rates", {}).get(target)
        if rate:
            return {
                "pair":   f"{base}/{target}",
                "base":   base,
                "target": target,
                "rate":   float(rate),
                "date":   data.get("date", date.today().isoformat()),
            }
    except Exception as e:
        logger.warning(f"Failed to fetch {base}/{target}: {e}")
    return None


def fetch_multiple_pairs(pairs: list[str]) -> list[dict]:
    """
    Fetch rates for a list of pair strings, e.g. ['USD/THB', 'THB/KRW'].
    Skips any pair that fails to parse or fetch.
    """
    results = []
    seen: set[str] = set()

    for raw in pairs:
        parsed = parse_pair(raw)
        if not parsed:
            logger.warning(f"Unrecognised pair: {raw!r}")
            continue
        base, target = parsed
        key = f"{base}/{target}"
        if key in seen:
            continue
        seen.add(key)
        info = fetch_pair_rate(base, target)
        if info:
            results.append(info)

    return results


def supported_currencies_text() -> str:
    """Return a readable, sorted list of supported currency codes."""
    return "  ".join(sorted(SUPPORTED_CURRENCIES))
