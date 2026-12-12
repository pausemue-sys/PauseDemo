"""
Best FX — LINE Webhook Server
==============================
FastAPI app that receives LINE Messaging API webhook events and drives the
subscriber onboarding & preference-setup state machine.

Start locally:
    python webhook_server.py

For production / cloud (Railway / Render):
    uvicorn webhook_server:app --host 0.0.0.0 --port $PORT

Expose locally with ngrok for testing:
    ngrok http 8000
    → copy the https://xxxx.ngrok-free.app URL into LINE Developers Console
      (Messaging API → Webhook URL → https://xxxx.ngrok-free.app/webhook)
"""

import os
import json
import hmac
import hashlib
import base64
import logging
import requests
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse

# ── Load .env ─────────────────────────────────────────────────────────────────
if os.path.exists(".env"):
    with open(".env") as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                os.environ.setdefault(_k.strip(), _v.strip())

from fx_monitor.database import init_db, get_subscriber, set_state
from fx_monitor.conversation import handle_follow, handle_message
from fx_monitor.payment_qr import save_payment_qr

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
CHANNEL_SECRET  = os.getenv("LINE_CHANNEL_SECRET", "")
CHANNEL_TOKEN   = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
PROMPTPAY_PHONE = os.getenv("PROMPTPAY_PHONE", "")
SUB_AMOUNT      = float(os.getenv("SUBSCRIPTION_AMOUNT", "499"))

LINE_PUSH_URL    = "https://api.line.me/v2/bot/message/push"
LINE_PROFILE_URL = "https://api.line.me/v2/bot/profile/{user_id}"

app = FastAPI(title="Best FX Webhook", version="1.0")

init_db()


# ── LINE helpers ──────────────────────────────────────────────────────────────
def _headers() -> dict:
    return {
        "Content-Type":  "application/json",
        "Authorization": f"Bearer {CHANNEL_TOKEN}",
    }


def send_text(user_id: str, text: str) -> None:
    """Push a plain text message to a LINE user."""
    try:
        resp = requests.post(
            LINE_PUSH_URL,
            headers=_headers(),
            json={"to": user_id, "messages": [{"type": "text", "text": text}]},
            timeout=10,
        )
        resp.raise_for_status()
        logger.info(f"→ Sent text to {user_id}")
    except Exception as e:
        logger.error(f"send_text({user_id}) failed: {e}")


def send_image(user_id: str, image_url: str, preview_url: str | None = None) -> None:
    """Push an image message (requires a publicly accessible HTTPS URL)."""
    try:
        resp = requests.post(
            LINE_PUSH_URL,
            headers=_headers(),
            json={
                "to": user_id,
                "messages": [{
                    "type":               "image",
                    "originalContentUrl": image_url,
                    "previewImageUrl":    preview_url or image_url,
                }],
            },
            timeout=10,
        )
        resp.raise_for_status()
        logger.info(f"→ Sent image to {user_id}")
    except Exception as e:
        logger.error(f"send_image({user_id}) failed: {e}")


def get_display_name(user_id: str) -> str:
    """Fetch the user's LINE display name."""
    try:
        resp = requests.get(
            LINE_PROFILE_URL.format(user_id=user_id),
            headers=_headers(),
            timeout=5,
        )
        resp.raise_for_status()
        return resp.json().get("displayName", "คุณลูกค้า")
    except Exception:
        return "คุณลูกค้า"


def send_payment_qr(user_id: str) -> None:
    """
    Send the PromptPay payment QR to the user.

    If PROMPTPAY_PHONE is set in .env, generates a real PromptPay QR and
    uploads it via LINE Image Send URL (requires a public server for the image).
    Falls back to a text-based payment card in all other cases.
    """
    public_base = os.getenv("PUBLIC_BASE_URL", "")  # e.g. https://xxxx.ngrok-free.app

    if PROMPTPAY_PHONE and public_base:
        qr_path = save_payment_qr(PROMPTPAY_PHONE, SUB_AMOUNT)
        image_url = f"{public_base.rstrip('/')}/payment-qr"
        send_image(user_id, image_url, image_url)
    else:
        # Text-based fallback (always works, no server needed)
        phone_display = PROMPTPAY_PHONE or "[ตั้งค่า PROMPTPAY_PHONE ใน .env]"
        send_text(
            user_id,
            f"💳 ชำระค่าบริการ Best FX Pro\n"
            f"─────────────────────\n"
            f"💰 ราคา: ฿{SUB_AMOUNT:.0f} / 30 วัน\n"
            f"📱 PromptPay: {phone_display}\n"
            f"─────────────────────\n"
            f"📸 เมื่อโอนเงินแล้ว ส่งสลิปกลับมาในแชทนี้ได้เลยครับ!",
        )


# ── Signature verification ────────────────────────────────────────────────────
def _verify_signature(body: bytes, signature: str) -> bool:
    if not CHANNEL_SECRET:
        logger.warning("LINE_CHANNEL_SECRET not set — skipping signature check!")
        return True
    expected = base64.b64encode(
        hmac.new(CHANNEL_SECRET.encode(), body, hashlib.sha256).digest()
    ).decode()
    return hmac.compare_digest(expected, signature)


# ── Webhook endpoint ──────────────────────────────────────────────────────────
@app.post("/webhook")
async def webhook(request: Request, background_tasks: BackgroundTasks):
    signature = request.headers.get("X-Line-Signature", "")
    body      = await request.body()

    if not _verify_signature(body, signature):
        raise HTTPException(status_code=400, detail="Invalid signature")

    try:
        payload = json.loads(body)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    for event in payload.get("events", []):
        background_tasks.add_task(_dispatch_event, event)

    return JSONResponse({"status": "ok"})


def _dispatch_event(event: dict) -> None:
    """Route a single LINE event to the correct handler."""
    event_type = event.get("type")
    source     = event.get("source", {})
    user_id    = source.get("userId")

    if not user_id:
        return

    try:
        if event_type == "follow":
            display_name = get_display_name(user_id)
            handle_follow(user_id, display_name, send_text)

        elif event_type == "unfollow":
            logger.info(f"Unfollowed by {user_id}")

        elif event_type == "message":
            msg      = event.get("message", {})
            msg_type = msg.get("type")

            if msg_type == "text":
                text = msg.get("text", "").strip()
                # Handle /qr command before passing to conversation handler
                if text == "/qr":
                    sub = get_subscriber(user_id)
                    if sub and sub.get("state") in ("new", "awaiting_payment"):
                        send_payment_qr(user_id)
                        return
                handle_message(user_id, "text", text, send_text)
                if text in ("/upgrade", "อัปเกรด", "upgrade"):
                    send_payment_qr(user_id)

            elif msg_type == "image":
                handle_message(user_id, "image", "", send_text)

            else:
                logger.debug(f"Ignored message type: {msg_type}")

        else:
            logger.debug(f"Ignored event type: {event_type}")

    except Exception as e:
        logger.error(f"Error handling event for {user_id}: {e}", exc_info=True)


# ── Payment QR image endpoint (served for LINE image messages) ────────────────
@app.get("/payment-qr")
async def serve_payment_qr():
    """Serve the PromptPay QR PNG so LINE can display it as an image message."""
    from fastapi.responses import FileResponse
    qr_path = "data/payment_qr.png"
    if not os.path.exists(qr_path) and PROMPTPAY_PHONE:
        save_payment_qr(PROMPTPAY_PHONE, SUB_AMOUNT)
    if os.path.exists(qr_path):
        return FileResponse(qr_path, media_type="image/png")
    raise HTTPException(status_code=404, detail="QR not generated yet")


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "service": "Best FX Webhook", "version": "1.0"}


@app.get("/admin/subscribers")
async def admin_subscribers():
    """Debug endpoint: list all subscribers (remove before production)."""
    from fx_monitor.database import list_all_subscribers
    return list_all_subscribers()


@app.post("/cron/broadcast")
async def cron_broadcast(request: Request, background_tasks: BackgroundTasks):
    """Trigger the daily FX fetch + owner alert + subscriber broadcast."""
    expected = os.getenv("CRON_SECRET") or CHANNEL_SECRET
    token = request.headers.get("X-Cron-Secret", "") or request.query_params.get("secret", "")
    if expected and not hmac.compare_digest(expected, token):
        raise HTTPException(status_code=401, detail="Unauthorized")

    from fx_monitor.main import run as run_owner_alert
    from fx_monitor.broadcaster import run_broadcast

    def _run_daily():
        run_owner_alert()
        run_broadcast()

    background_tasks.add_task(_run_daily)
    return {"status": "started"}


# ── Dev entry point ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    logger.info(f"Starting Best FX webhook server on port {port}")
    uvicorn.run("webhook_server:app", host="0.0.0.0", port=port, reload=True)
