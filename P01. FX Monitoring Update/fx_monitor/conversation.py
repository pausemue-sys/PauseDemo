"""
LINE Conversation State Machine  (v2 — Free / Pro tiers)
---------------------------------------------------------

States
------
new              → Just followed bot
free_active      → Free subscriber, gets daily USD/THB (auto on follow)
awaiting_payment → Requested Pro upgrade, waiting for payment slip
setup_step1      → Payment confirmed, asking for custom pair input
setup_step2      → Pair entered, waiting confirmation
active           → Pro subscriber, fully configured

User journey
------------
Follow bot  →  Welcome  →  FREE daily USD/THB activated immediately
              └─ type /upgrade  →  Show Pro benefits + PromptPay QR
                                  └─ send slip image  →  pair setup  →  PRO active
"""

import json
import logging

from fx_monitor.database import (
    get_subscriber, upsert_subscriber,
    set_state, activate_free, confirm_payment, save_pairs,
)
from fx_monitor.multi_fx import (
    fetch_multiple_pairs, fetch_pair_rate, parse_pair,
    supported_currencies_text, CURRENCY_NAMES,
)

logger = logging.getLogger(__name__)

POPULAR_PAIRS = [
    "USD/THB", "EUR/THB", "JPY/THB", "GBP/THB", "CNY/THB",
    "USD/SGD", "THB/KRW", "USD/JPY", "SGD/THB", "HKD/THB",
]

YES_WORDS = {"ใช่", "yes", "y", "ok", "ยืนยัน", "confirm", "ตกลง", "ใช้", "ถูก", "correct"}
NO_WORDS  = {"ไม่", "no", "n", "ไม่ใช่", "แก้ไข", "เปลี่ยน", "cancel", "ยกเลิก"}


# ── Entry points ──────────────────────────────────────────────────────────────

def handle_follow(user_id: str, display_name: str, send_fn) -> None:
    """
    Called on LINE Follow event.
    Instantly activates the user as a FREE subscriber and shows today's rate.
    """
    upsert_subscriber(user_id, display_name)
    activate_free(user_id)

    # Fetch today's USD/THB right now for a warm welcome
    rate_info = fetch_pair_rate("USD", "THB")
    rate_line = (
        f"💱 USD/THB วันนี้: {rate_info['rate']:.4f} ({rate_info['date']})"
        if rate_info else "💱 USD/THB: กำลังโหลดข้อมูล..."
    )

    send_fn(
        user_id,
        f"สวัสดีครับ คุณ{display_name}! 👋\n"
        f"ยินดีต้อนรับสู่ ✨ Best FX\n\n"
        f"🎉 คุณได้รับสิทธิ์ FREE แล้ว!\n"
        f"📅 รับแจ้งเตือนอัตรา USD/THB ทุกวัน เวลา 08:00 น.\n\n"
        f"{rate_line}\n\n"
        f"💎 อยากติดตามคู่เงินอื่น? อัปเกรดเป็น Pro!\n"
        f"พิมพ์ /upgrade เพื่อดูรายละเอียด",
    )
    logger.info(f"Follow → FREE activated: {user_id} ({display_name})")


def handle_message(
    user_id: str,
    message_type: str,   # 'text' | 'image'
    content: str,
    send_fn,
) -> None:
    """Route incoming LINE message based on subscriber state."""
    sub = get_subscriber(user_id)
    if not sub:
        upsert_subscriber(user_id)
        activate_free(user_id)
        sub = get_subscriber(user_id)

    state = sub.get("state", "new")
    tier  = sub.get("tier", "free")
    logger.info(f"Msg from {user_id} | tier={tier} | state={state} | type={message_type}")

    # ── Image: treat as payment slip ──────────────────────────────────────────
    if message_type == "image":
        if state == "awaiting_payment":
            _handle_payslip(user_id, sub, send_fn)
        else:
            send_fn(user_id, "ขอบคุณครับ! 😊 ส่งสลิปเมื่อต้องการอัปเกรดเป็น Pro นะครับ")
        return

    if message_type != "text":
        return

    text = content.strip()

    # ── Global commands (any state) ───────────────────────────────────────────
    if text in ("/status", "สถานะ"):
        _send_status(user_id, sub, send_fn)
        return
    if text in ("/help",):
        _send_help(user_id, tier, send_fn)
        return
    if text in ("/upgrade", "อัปเกรด", "upgrade"):
        _send_upgrade_info(user_id, send_fn)
        return
    if text in ("/pairs", "เปลี่ยนคู่เงิน") and tier == "pro" and state == "active":
        _send_pairs_menu(user_id, send_fn)
        return
    if text in ("/rate", "อัตรา", "rate"):
        _send_live_rate(user_id, sub, send_fn)
        return

    # ── State routing ─────────────────────────────────────────────────────────
    if state in ("new", "free_active", "active") and tier == "free":
        # Free user typed something → nudge to upgrade
        if text == "/qr":
            send_fn(user_id, "พิมพ์ /upgrade เพื่อดู QR ชำระเงิน Pro ครับ 🙏")
        else:
            send_fn(
                user_id,
                "📌 คำสั่งที่ใช้ได้:\n"
                "• /rate     — ดูอัตราแลกเปลี่ยนล่าสุด\n"
                "• /status   — ดูสถานะสมาชิก\n"
                "• /upgrade  — อัปเกรดเป็น Pro (คู่เงินที่เลือกเอง)\n"
                "• /help     — วิธีใช้",
            )

    elif state == "awaiting_payment":
        if text == "/qr":
            set_state(user_id, "awaiting_payment")
            send_fn(user_id, "กำลังส่ง QR ชำระเงินให้ครับ ⏳")
        else:
            send_fn(
                user_id,
                "กรุณาส่งสลิปโอนเงินเพื่อยืนยันการอัปเกรด Pro ครับ 🙏\n"
                "พิมพ์ /qr เพื่อรับ QR อีกครั้ง",
            )

    elif state == "setup_step1":
        _handle_pair_input(user_id, text, send_fn)

    elif state == "setup_step2":
        _handle_confirmation(user_id, sub, text, send_fn)

    elif state == "active" and tier == "pro":
        send_fn(
            user_id,
            "📌 คำสั่ง Pro:\n"
            "• /rate     — ดูอัตราแลกเปลี่ยนล่าสุด\n"
            "• /pairs    — เปลี่ยนคู่เงินที่ติดตาม\n"
            "• /status   — ดูสถานะสมาชิก",
        )


# ── Upgrade flow ──────────────────────────────────────────────────────────────

def _send_upgrade_info(user_id: str, send_fn) -> None:
    """Send the Pro upgrade pitch + tell them to pay and send slip."""
    set_state(user_id, "awaiting_payment")
    send_fn(
        user_id,
        "💎 Best FX Pro — ฿499 / 30 วัน\n"
        "─────────────────────────\n"
        "✅ เลือกคู่เงินได้เองสูงสุด 5 คู่\n"
        "✅ รองรับ 30 สกุลเงินทั่วโลก\n"
        "✅ วิเคราะห์ percentile 30 วัน\n"
        "✅ แจ้งเตือน GREAT/OK/WAIT ทุกวัน 08:00 น.\n"
        "─────────────────────────\n"
        "📲 ชำระผ่าน PromptPay ตาม QR ด้านล่างครับ\n"
        "📸 เมื่อโอนแล้ว ส่งสลิปกลับมาในแชทนี้ได้เลย!",
    )
    # The webhook server will send the QR image separately after this


def _handle_payslip(user_id: str, sub: dict, send_fn) -> None:
    confirm_payment(user_id, days=30)
    display_name = sub.get("display_name", "คุณลูกค้า")
    send_fn(
        user_id,
        f"✅ ได้รับสลิปแล้ว ขอบคุณ คุณ{display_name}!\n"
        f"🎉 อัปเกรดเป็น Pro สำเร็จแล้วครับ!\n\n"
        f"เลือกคู่เงินที่ต้องการติดตามได้เลยครับ 👇",
    )
    _send_pairs_menu(user_id, send_fn)


# ── Pair setup flow ───────────────────────────────────────────────────────────

def _send_pairs_menu(user_id: str, send_fn) -> None:
    set_state(user_id, "setup_step1")
    popular = "\n".join(f"  • {p}" for p in POPULAR_PAIRS)
    send_fn(
        user_id,
        "💱 เลือกคู่เงินที่ต้องการ (สูงสุด 5 คู่)\n"
        "─────────────────────\n"
        f"คู่เงินยอดนิยม:\n{popular}\n\n"
        "พิมพ์คู่เงินได้เลย เช่น:\n"
        "  USD/SGD, THB/KRW, EUR/THB\n\n"
        f"🌐 สกุลเงินที่รองรับ:\n{supported_currencies_text()}",
    )


def _handle_pair_input(user_id: str, text: str, send_fn) -> None:
    raw_pairs = [p.strip() for p in text.replace("،", ",").split(",")]
    valid_pairs: list[str] = []
    invalid: list[str] = []

    for raw in raw_pairs[:5]:   # max 5 pairs
        parsed = parse_pair(raw)
        if parsed:
            ps = f"{parsed[0]}/{parsed[1]}"
            if ps not in valid_pairs:
                valid_pairs.append(ps)
        elif raw:
            invalid.append(raw)

    if not valid_pairs:
        send_fn(
            user_id,
            "❌ ไม่พบคู่เงินที่ถูกต้อง\n"
            "รูปแบบ: USD/THB หรือ THB KRW\n\n"
            f"สกุลเงินที่รองรับ:\n{supported_currencies_text()}",
        )
        return

    pairs_lines  = "\n".join(f"  ✅ {p}" for p in valid_pairs)
    invalid_note = f"⚠️ ข้ามรายการไม่รู้จัก: {', '.join(invalid)}\n" if invalid else ""

    set_state(user_id, "setup_step2", pending_pair=json.dumps(valid_pairs))
    send_fn(
        user_id,
        f"📋 ยืนยันคู่เงินที่เลือก:\n{pairs_lines}\n\n"
        f"{invalid_note}"
        "พิมพ์ ใช่ เพื่อยืนยัน หรือ ไม่ใช่ เพื่อเลือกใหม่",
    )


def _handle_confirmation(user_id: str, sub: dict, text: str, send_fn) -> None:
    t = text.lower().strip()

    if t in YES_WORDS:
        pairs_json = sub.get("pending_pair", '["USD/THB"]')
        try:
            pairs = json.loads(pairs_json)
        except Exception:
            pairs = ["USD/THB"]

        save_pairs(user_id, pairs)
        expires_at = (sub.get("expires_at") or "")[:10]

        # Fetch live rates now
        rates = fetch_multiple_pairs(pairs)
        pairs_display = "\n".join(f"  💱 {p}" for p in pairs)
        send_fn(
            user_id,
            f"🎉 ตั้งค่าเสร็จสมบูรณ์ครับ!\n\n"
            f"คู่เงินที่ติดตาม:\n{pairs_display}\n\n"
            f"📅 Pro หมดอายุ: {expires_at}\n"
            f"⏰ แจ้งเตือนทุกวัน 08:00 น.\n\nอัตราตอนนี้ 👇",
        )
        for r in rates:
            send_fn(
                user_id,
                f"💱 {r['pair']}\n"
                f"   1 {CURRENCY_NAMES.get(r['base'], r['base'])} = "
                f"{r['rate']:.4f} {CURRENCY_NAMES.get(r['target'], r['target'])}\n"
                f"   📅 {r['date']}",
            )
        send_fn(user_id, "✅ พร้อมแล้ว! พิมพ์ /status หรือ /pairs เมื่อต้องการ")

    elif t in NO_WORDS:
        _send_pairs_menu(user_id, send_fn)
    else:
        _handle_pair_input(user_id, text, send_fn)


# ── Info helpers ──────────────────────────────────────────────────────────────

def _send_live_rate(user_id: str, sub: dict, send_fn) -> None:
    pairs_json = sub.get("pairs", '["USD/THB"]')
    try:
        pairs = json.loads(pairs_json)
    except Exception:
        pairs = ["USD/THB"]
    rates = fetch_multiple_pairs(pairs)
    if not rates:
        send_fn(user_id, "⚠️ ไม่สามารถดึงข้อมูลได้ในขณะนี้ กรุณาลองใหม่ครับ")
        return
    for r in rates:
        send_fn(
            user_id,
            f"💱 {r['pair']}: {r['rate']:.4f}\n   📅 {r['date']}",
        )


def _send_status(user_id: str, sub: dict, send_fn) -> None:
    pairs  = json.loads(sub.get("pairs", '["USD/THB"]'))
    tier   = sub.get("tier", "free")
    state  = sub.get("state", "unknown")
    expiry = (sub.get("expires_at") or "")[:10]

    tier_label = "💎 Pro" if tier == "pro" else "🆓 Free"
    state_map = {
        "active":           "✅ ใช้งานอยู่",
        "awaiting_payment": "💳 รอสลิปชำระ",
        "setup_step1":      "⚙️ กำลังตั้งค่า",
        "setup_step2":      "✍️ รอยืนยัน",
        "new":              "⏳ ใหม่",
    }
    send_fn(
        user_id,
        f"📊 สถานะ Best FX\n"
        f"─────────────────────\n"
        f"👤 ชื่อ    : {sub.get('display_name', 'N/A')}\n"
        f"🏷️ แพลน   : {tier_label}\n"
        f"📌 สถานะ  : {state_map.get(state, state)}\n"
        f"💱 คู่เงิน : {', '.join(pairs)}\n"
        f"📅 หมดอายุ: {expiry or 'ไม่มีกำหนด (Free)'}\n"
        f"⏰ แจ้งเตือน: ทุกวัน 08:00 น.",
    )


def _send_help(user_id: str, tier: str, send_fn) -> None:
    if tier == "pro":
        send_fn(
            user_id,
            "📌 คำสั่ง Best FX Pro:\n"
            "• /rate    — ดูอัตราแลกเปลี่ยนล่าสุด\n"
            "• /pairs   — เปลี่ยนคู่เงินที่ติดตาม\n"
            "• /status  — ดูสถานะสมาชิก\n"
            "• /help    — แสดงวิธีใช้",
        )
    else:
        send_fn(
            user_id,
            "📌 คำสั่ง Best FX Free:\n"
            "• /rate    — ดูอัตรา USD/THB ล่าสุด\n"
            "• /status  — ดูสถานะสมาชิก\n"
            "• /upgrade — อัปเกรดเป็น Pro\n"
            "• /help    — แสดงวิธีใช้\n\n"
            "💎 Pro: เลือกคู่เงินเองได้สูงสุด 5 คู่ ฿499/เดือน",
        )
