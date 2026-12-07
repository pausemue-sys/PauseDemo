"""
Daily Broadcaster  (v2 — Free / Pro tiers)
-------------------------------------------
Free  subscribers → USD/THB alert (GREAT/OK/WAIT analysis)
Pro   subscribers → all their custom pairs
"""

import json
import logging
import requests
from datetime import datetime

from fx_monitor.database import init_db, get_free_subscribers, get_pro_subscribers
from fx_monitor.multi_fx import fetch_pair_rate, CURRENCY_NAMES
from fx_monitor.rate_analyzer import analyze_rate
from fx_monitor.config import LINE_CHANNEL_ACCESS_TOKEN

logger = logging.getLogger(__name__)
LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"


def push_text_to_user(user_id: str, text: str) -> bool:
    token = LINE_CHANNEL_ACCESS_TOKEN
    if not token or token == "YOUR_CHANNEL_ACCESS_TOKEN_HERE":
        logger.warning("LINE token not set — skipping push.")
        return False
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    payload = {"to": user_id, "messages": [{"type": "text", "text": text}]}
    try:
        resp = requests.post(LINE_PUSH_URL, headers=headers, json=payload, timeout=10)
        resp.raise_for_status()
        return True
    except requests.HTTPError as e:
        status = e.response.status_code if e.response else "?"
        body   = e.response.text        if e.response else ""
        logger.error(f"Push to {user_id} failed ({status}): {body}")
    except Exception as e:
        logger.error(f"Push to {user_id} error: {e}")
    return False


def _build_free_alert(rate_cache: dict) -> str:
    """Build alert for free-tier subscribers (USD/THB only)."""
    today = datetime.now().strftime("%d %b %Y")
    if "USD/THB" not in rate_cache:
        rate_cache["USD/THB"] = fetch_pair_rate("USD", "THB")

    info = rate_cache.get("USD/THB")
    if not info:
        return f"📊 Best FX — {today}\n⚠️ ดึงข้อมูลไม่ได้ในขณะนี้ครับ"

    rate     = info["rate"]
    analysis = analyze_rate(rate)
    emoji    = analysis.get("emoji", "💱")
    verdict  = analysis.get("verdict", "")
    pct      = analysis.get("percentile")
    pct_str  = f" ({pct:.0f}th percentile)" if pct is not None else ""
    avg      = analysis.get("avg_rate", 0)
    rec      = analysis.get("recommendation", "")

    return (
        f"📊 Best FX — {today}\n"
        f"{'─'*28}\n"
        f"{emoji} USD/THB: {rate:.4f} — {verdict}{pct_str}\n"
        f"📈 30-Day Avg: {avg:.4f}\n"
        f"{'─'*28}\n"
        f"{rec}\n"
        f"{'─'*28}\n"
        f"💎 อัปเกรด Pro → คู่เงินที่เลือกเอง\n"
        f"พิมพ์ /upgrade"
    )


def _build_pro_alert(pairs: list[str], rate_cache: dict) -> str:
    """Build alert for pro-tier subscribers (custom pairs)."""
    today = datetime.now().strftime("%d %b %Y")
    lines = [f"💎 Best FX Pro — {today}", "─" * 28]

    for pair in pairs:
        if pair not in rate_cache:
            parts = pair.split("/")
            if len(parts) == 2:
                rate_cache[pair] = fetch_pair_rate(parts[0], parts[1])

        info = rate_cache.get(pair)
        if not info:
            lines.append(f"⚠️ {pair}: ดึงข้อมูลไม่ได้")
            continue

        rate = info["rate"]
        if pair == "USD/THB":
            analysis = analyze_rate(rate)
            emoji    = analysis.get("emoji", "💱")
            verdict  = analysis.get("verdict", "")
            pct      = analysis.get("percentile")
            pct_str  = f" ({pct:.0f}th %ile)" if pct is not None else ""
            lines.append(f"{emoji} {pair}: {rate:.4f} — {verdict}{pct_str}")
        else:
            base_name   = CURRENCY_NAMES.get(info["base"],   info["base"])
            target_name = CURRENCY_NAMES.get(info["target"], info["target"])
            lines.append(
                f"💱 {pair}\n"
                f"   1 {base_name} = {rate:.4f} {target_name}"
            )

    lines += ["─" * 28, "Best FX Pro • /status /pairs"]
    return "\n".join(lines)


def run_broadcast() -> None:
    init_db()
    rate_cache: dict = {}

    # ── Free tier ─────────────────────────────────────────────────────────────
    free_subs = get_free_subscribers()
    logger.info(f"=== Broadcast: {len(free_subs)} FREE + ", end="")

    free_msg = _build_free_alert(rate_cache)
    free_ok  = 0
    for sub in free_subs:
        if push_text_to_user(sub["user_id"], free_msg):
            free_ok += 1

    # ── Pro tier ──────────────────────────────────────────────────────────────
    pro_subs = get_pro_subscribers()
    logger.info(f"{len(pro_subs)} PRO subscribers ===")
    pro_ok = 0
    for sub in pro_subs:
        pairs_json = sub.get("pairs", '["USD/THB"]')
        try:
            pairs = json.loads(pairs_json)
        except Exception:
            pairs = ["USD/THB"]
        msg = _build_pro_alert(pairs, rate_cache)
        if push_text_to_user(sub["user_id"], msg):
            pro_ok += 1

    logger.info(
        f"=== Broadcast DONE — Free {free_ok}/{len(free_subs)} | "
        f"Pro {pro_ok}/{len(pro_subs)} ==="
    )
