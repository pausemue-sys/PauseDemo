"""
FX Monitor Configuration
------------------------
Edit this file to customize currencies, thresholds, and notification settings.
"""

import os

# ── Currencies to track ──────────────────────────────────────────────────────
BASE_CURRENCY = "USD"       # Currency you hold
TARGET_CURRENCY = "THB"     # Currency you want to exchange INTO

# ── Rate Analysis Windows ────────────────────────────────────────────────────
# How many past days to include when calculating the "good rate" threshold
ANALYSIS_DAYS = 30          # Look back 30 days
GOOD_RATE_PERCENTILE = 70   # Rate is "good" if it beats 70% of recent days

# ── LINE Messaging API Settings ──────────────────────────────────────────────
# ⚠️  LINE Notify was discontinued on March 31, 2025.
#     Use the LINE Messaging API (via a LINE Official Account) instead.
#
# Setup steps:
#   1. Create a LINE Official Account at https://manager.line.biz/
#   2. Go to https://developers.line.biz/ → create a Messaging API Channel
#   3. Issue a "Long-lived Channel Access Token" from the Messaging API tab
#   4. Find your target User ID or Group ID (see README.md for how)
#
# Free plan: 300 messages/month (counts per recipient, not per API call)
LINE_CHANNEL_ACCESS_TOKEN = os.getenv(
    "LINE_CHANNEL_ACCESS_TOKEN", "YOUR_CHANNEL_ACCESS_TOKEN_HERE"
)

# WHO to send the Line message to:
#   - Your own User ID: start with "U..." (find in LINE Developers Console → Basic settings)
#   - A Group ID:       start with "C..." (invite bot to group, capture via webhook)
# You can list multiple IDs to send to several people/groups
LINE_TARGET_IDS: list[str] = os.getenv(
    "LINE_TARGET_IDS", "YOUR_USER_ID_OR_GROUP_ID_HERE"
).split(",")

# Email settings (use Gmail App Password or any SMTP provider)
EMAIL_SENDER    = os.getenv("EMAIL_SENDER",   "your_gmail@gmail.com")
EMAIL_PASSWORD  = os.getenv("EMAIL_PASSWORD", "your_app_password_here")
EMAIL_RECIPIENTS = [
    # Add all subscriber emails here (including yourself)
    "your_gmail@gmail.com",
]

# SMTP config (default: Gmail)
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587

# ── Data Storage ─────────────────────────────────────────────────────────────
DATA_FILE = "data/fx_history.csv"   # Historical rate storage

# ── FX Vendor Sources ────────────────────────────────────────────────────────
# Primary: Bank of Thailand official API (always enabled)
# Secondary vendor scraping can be added in fx_scraper.py
VENDORS = [
    {"name": "Bank of Thailand (BOT)", "type": "api"},
    {"name": "Superrich (Green)",       "type": "scrape", "enabled": False},
    {"name": "King Power Money",        "type": "scrape", "enabled": False},
]

# ── Schedule ─────────────────────────────────────────────────────────────────
# Cron expression for cloud scheduler (e.g., Railway / Google Cloud)
# Default: every day at 08:00 AM Bangkok time (UTC+7 = 01:00 UTC)
SCHEDULE_CRON = "0 1 * * *"  # 01:00 UTC = 08:00 Bangkok

# ── Branding (for your business) ─────────────────────────────────────────────
SERVICE_NAME    = "FX Daily Alert"
SERVICE_TAGLINE = "Smart FX rate monitoring for import/export businesses"
CONTACT_EMAIL   = "your_gmail@gmail.com"
