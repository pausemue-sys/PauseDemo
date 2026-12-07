"""
Notification Sender
-------------------
Sends the daily FX alert via:
  • LINE Messaging API  (LINE Official Account — push message to User/Group IDs)
  • Email              (HTML formatted card)

⚠️  LINE Notify (notify-api.line.me) was shut down on March 31, 2025.
    This module uses the official replacement: LINE Messaging API v2.
    Docs: https://developers.line.biz/en/docs/messaging-api/
"""

import smtplib
import logging
import requests
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from fx_monitor.config import (
    LINE_CHANNEL_ACCESS_TOKEN,
    LINE_TARGET_IDS,
    EMAIL_SENDER,
    EMAIL_PASSWORD,
    EMAIL_RECIPIENTS,
    SMTP_HOST,
    SMTP_PORT,
    SERVICE_NAME,
    SERVICE_TAGLINE,
    CONTACT_EMAIL,
)

logger = logging.getLogger(__name__)


# ── LINE Messaging API ────────────────────────────────────────────────────────
LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"


def _build_line_text(rate_info: dict, analysis: dict) -> str:
    """Build the plain-text LINE message body."""
    today   = rate_info["date"]
    rate    = rate_info["rate"]
    emoji   = analysis["emoji"]
    verdict = analysis["verdict"]
    avg     = analysis.get("avg_rate", 0)
    max_r   = analysis.get("max_rate", 0)
    recommendation = analysis["recommendation"]

    return (
        f"📊 {SERVICE_NAME} — {today}\n"
        f"{'─' * 32}\n"
        f"{emoji} Verdict: {verdict}\n"
        f"💱 USD/THB Rate  : {rate:.4f}\n"
        f"📈 30-Day Average: {avg:.4f}\n"
        f"🏆 30-Day High   : {max_r:.4f}\n"
        f"{'─' * 32}\n"
        f"{recommendation}\n"
        f"{'─' * 32}\n"
        f"Source: {rate_info['source']}"
    )


def send_line_message(rate_info: dict, analysis: dict) -> bool:
    """
    Send a push message to every LINE_TARGET_ID via the LINE Messaging API.

    Each target ID is sent individually (not multicast) so that group chats
    and personal chats can be mixed in LINE_TARGET_IDS.

    Returns True if at least one message was sent successfully.
    """
    token = LINE_CHANNEL_ACCESS_TOKEN
    targets = [t.strip() for t in LINE_TARGET_IDS if t.strip()]

    if token == "YOUR_CHANNEL_ACCESS_TOKEN_HERE" or not targets:
        logger.warning(
            "LINE Messaging API credentials not set — skipping LINE notification.\n"
            "  Set LINE_CHANNEL_ACCESS_TOKEN and LINE_TARGET_IDS in your .env file."
        )
        return False

    text_body = _build_line_text(rate_info, analysis)
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }

    any_success = False
    for target_id in targets:
        payload = {
            "to": target_id,
            "messages": [
                {"type": "text", "text": text_body}
            ],
        }
        try:
            resp = requests.post(LINE_PUSH_URL, headers=headers, json=payload, timeout=10)
            resp.raise_for_status()
            logger.info(f"✅ LINE push sent to {target_id}")
            any_success = True
        except requests.HTTPError as e:
            # Provide a helpful error message for common mistakes
            status = e.response.status_code if e.response else "?"
            body   = e.response.text if e.response else ""
            if status == 400:
                logger.error(
                    f"LINE push to {target_id} failed (400 Bad Request). "
                    "Check that the target ID is correct (starts with U... or C...) "
                    "and that the user has added your bot as a friend.\n"
                    f"Response: {body}"
                )
            elif status == 401:
                logger.error(
                    "LINE push failed (401 Unauthorized). "
                    "Your LINE_CHANNEL_ACCESS_TOKEN may be wrong or expired."
                )
            else:
                logger.error(f"LINE push to {target_id} failed ({status}): {body}")
        except Exception as e:
            logger.error(f"LINE push to {target_id} raised an exception: {e}")

    return any_success


# ── Email ─────────────────────────────────────────────────────────────────────
def _build_html_email(rate_info: dict, analysis: dict) -> str:
    """Build a clean HTML email body."""
    today   = rate_info["date"]
    rate    = rate_info["rate"]
    emoji   = analysis["emoji"]
    verdict = analysis["verdict"]
    recommendation = analysis["recommendation"]
    avg     = analysis.get("avg_rate", 0)
    max_r   = analysis.get("max_rate", 0)
    min_r   = analysis.get("min_rate", 0)
    percentile = analysis.get("percentile")
    days    = analysis.get("days_in_window", 0)

    percentile_text = f"{percentile:.0f}th percentile" if percentile is not None else "N/A"

    verdict_colors = {
        "GREAT": ("#22c55e", "#f0fdf4"),
        "OK":    ("#f59e0b", "#fffbeb"),
        "WAIT":  ("#ef4444", "#fef2f2"),
        "NEW":   ("#6366f1", "#eef2ff"),
    }
    text_color, bg_color = verdict_colors.get(verdict, ("#374151", "#f9fafb"))

    return f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #f3f4f6; margin:0; padding:20px; }}
    .card {{ background: white; border-radius: 12px; max-width: 540px; margin: 0 auto;
             box-shadow: 0 4px 16px rgba(0,0,0,.08); overflow: hidden; }}
    .header {{ background: #1e3a5f; color: white; padding: 24px 28px; }}
    .header h1 {{ margin: 0; font-size: 20px; }}
    .header p  {{ margin: 4px 0 0; font-size: 13px; opacity: .75; }}
    .verdict-banner {{ background: {bg_color}; border-left: 5px solid {text_color};
                       padding: 18px 24px; margin: 20px; border-radius: 8px; }}
    .verdict-banner .label {{ font-size: 13px; color: #6b7280; text-transform: uppercase; letter-spacing:.5px }}
    .verdict-banner .value {{ font-size: 28px; font-weight: 700; color: {text_color}; margin-top: 2px; }}
    .stats {{ display: flex; gap: 12px; padding: 0 20px 20px; flex-wrap: wrap; }}
    .stat {{ flex: 1; min-width: 110px; background: #f9fafb; border-radius: 8px; padding: 14px; }}
    .stat .label {{ font-size: 11px; color: #9ca3af; text-transform: uppercase; letter-spacing:.5px }}
    .stat .value {{ font-size: 20px; font-weight: 600; color: #111827; margin-top: 4px; }}
    .rec {{ background: #eff6ff; border-radius: 8px; margin: 0 20px 20px; padding: 16px 18px;
            font-size: 14px; color: #1e40af; line-height: 1.6; }}
    .footer {{ background: #f9fafb; padding: 14px 24px; font-size: 12px; color: #9ca3af;
               border-top: 1px solid #e5e7eb; text-align: center; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="header">
      <h1>📊 {SERVICE_NAME}</h1>
      <p>{SERVICE_TAGLINE} &mdash; {today}</p>
    </div>

    <div class="verdict-banner">
      <div class="label">Today's Verdict</div>
      <div class="value">{emoji} {verdict}</div>
    </div>

    <div class="stats">
      <div class="stat">
        <div class="label">Today's Rate</div>
        <div class="value">{rate:.4f}</div>
        <div style="font-size:11px;color:#6b7280;">THB per 1 USD</div>
      </div>
      <div class="stat">
        <div class="label">30-Day Average</div>
        <div class="value">{avg:.4f}</div>
      </div>
      <div class="stat">
        <div class="label">30-Day High</div>
        <div class="value">{max_r:.4f}</div>
      </div>
      <div class="stat">
        <div class="label">30-Day Low</div>
        <div class="value">{min_r:.4f}</div>
      </div>
      <div class="stat">
        <div class="label">Percentile</div>
        <div class="value">{percentile_text}</div>
        <div style="font-size:11px;color:#6b7280;">vs last {days} days</div>
      </div>
    </div>

    <div class="rec">
      💡 <strong>Recommendation:</strong><br>{recommendation}
    </div>

    <div class="footer">
      Rate source: {rate_info['source']} &bull; {SERVICE_NAME} &bull;
      <a href="mailto:{CONTACT_EMAIL}" style="color:#6366f1;">Unsubscribe</a>
    </div>
  </div>
</body>
</html>
"""


def send_email(rate_info: dict, analysis: dict) -> bool:
    """Send HTML email to all configured recipients."""
    if EMAIL_SENDER == "your_gmail@gmail.com":
        logger.warning("Email credentials not configured — skipping email notification.")
        return False

    today   = rate_info["date"]
    verdict = analysis["verdict"]
    emoji   = analysis["emoji"]
    subject = f"{emoji} FX Alert {today}: USD/THB = {rate_info['rate']:.4f} [{verdict}]"

    html_body = _build_html_email(rate_info, analysis)

    try:
        msg = MIMEMultipart("alternative")
        msg["From"]    = f"{SERVICE_NAME} <{EMAIL_SENDER}>"
        msg["To"]      = ", ".join(EMAIL_RECIPIENTS)
        msg["Subject"] = subject
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, EMAIL_RECIPIENTS, msg.as_string())

        logger.info(f"✅ Email sent to {len(EMAIL_RECIPIENTS)} recipient(s).")
        return True
    except Exception as e:
        logger.error(f"Email sending failed: {e}")
        return False
