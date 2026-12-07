"""
Historical FX Data Backfill Script
----------------------------------
Fetches the past 60 days of USD/THB rates (from Frankfurter / ECB historical API)
and merges them into data/fx_history.csv without duplicating existing records.
"""

import csv
import os
import requests
from datetime import date, datetime, timedelta

DATA_FILE = "data/fx_history.csv"
DAYS_BACK = 60

def backfill():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)

    # 1. Read existing dates to prevent duplicate rows
    existing_records = {}
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if "date" in row and row["date"]:
                    existing_records[row["date"]] = row

    print(f"📁 Current records in {DATA_FILE}: {len(existing_records)}")

    # 2. Query Frankfurter API for historical USD/THB
    end_dt = date.today()
    start_dt = end_dt - timedelta(days=DAYS_BACK)
    url = f"https://api.frankfurter.dev/v1/{start_dt.isoformat()}..{end_dt.isoformat()}?from=USD&to=THB"
    print(f"🌐 Fetching historical FX rates from {start_dt} to {end_dt}...")

    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    rates_dict = data.get("rates", {})
    added_count = 0
    now_str = datetime.now().isoformat()

    for date_str, rates in rates_dict.items():
        if date_str not in existing_records and "THB" in rates:
            existing_records[date_str] = {
                "date": date_str,
                "rate": str(rates["THB"]),
                "source": "ECB / Frankfurter (Historical)",
                "fetched_at": now_str,
            }
            added_count += 1

    # 3. Sort chronologically and rewrite cleanly
    sorted_rows = sorted(existing_records.values(), key=lambda x: x["date"])

    fieldnames = ["date", "rate", "source", "fetched_at"]
    with open(DATA_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(sorted_rows)

    print(f"✅ Added {added_count} historical records!")
    print(f"📊 Total records now in {DATA_FILE}: {len(sorted_rows)}")
    print(f"📅 Date range: {sorted_rows[0]['date']} to {sorted_rows[-1]['date']}")

if __name__ == "__main__":
    backfill()
