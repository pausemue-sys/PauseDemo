"""
Subscriber Database  (v2 — Free / Pro Tiers)
---------------------------------------------
SQLite-backed storage for all LINE subscribers.

Tier model
----------
free  → Automatically activated on LINE Follow. Gets daily USD/THB alert.
pro   → Paid subscriber (฿499/30 days). Gets custom currency pairs alert.
"""

import sqlite3
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

DB_FILE = "data/subscribers.db"


# ── Connection ────────────────────────────────────────────────────────────────
def _get_conn() -> sqlite3.Connection:
    Path(DB_FILE).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create / migrate the subscribers table."""
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subscribers (
                user_id           TEXT PRIMARY KEY,
                display_name      TEXT DEFAULT '',
                tier              TEXT DEFAULT 'free',
                state             TEXT DEFAULT 'new',
                pairs             TEXT DEFAULT '["USD/THB"]',
                pending_pair      TEXT DEFAULT '',
                payment_confirmed INTEGER DEFAULT 0,
                paid_at           TEXT,
                expires_at        TEXT,
                created_at        TEXT DEFAULT (datetime('now'))
            )
        """)
        # Migrate older tables that may lack the 'tier' column
        try:
            conn.execute("ALTER TABLE subscribers ADD COLUMN tier TEXT DEFAULT 'free'")
        except Exception:
            pass
        conn.commit()
    logger.info("Database initialised.")


# ── CRUD ──────────────────────────────────────────────────────────────────────
def upsert_subscriber(user_id: str, display_name: str = "") -> None:
    with _get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO subscribers (user_id, display_name) VALUES (?, ?)",
            (user_id, display_name),
        )
        if display_name:
            conn.execute(
                "UPDATE subscribers SET display_name=? WHERE user_id=?",
                (display_name, user_id),
            )
        conn.commit()


def get_subscriber(user_id: str) -> dict | None:
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM subscribers WHERE user_id=?", (user_id,)
        ).fetchone()
        return dict(row) if row else None


def set_state(user_id: str, state: str, **extra_fields) -> None:
    if extra_fields:
        set_clause = ", ".join(f"{k}=?" for k in extra_fields)
        values = list(extra_fields.values()) + [state, user_id]
        sql = f"UPDATE subscribers SET {set_clause}, state=? WHERE user_id=?"
    else:
        values = [state, user_id]
        sql = "UPDATE subscribers SET state=? WHERE user_id=?"
    with _get_conn() as conn:
        conn.execute(sql, values)
        conn.commit()


def activate_free(user_id: str) -> None:
    """Immediately activate subscriber as a free-tier member (USD/THB)."""
    with _get_conn() as conn:
        conn.execute(
            """UPDATE subscribers
               SET tier='free', state='active', pairs='["USD/THB"]'
               WHERE user_id=?""",
            (user_id,),
        )
        conn.commit()
    logger.info(f"Free tier activated: {user_id}")


def confirm_payment(user_id: str, days: int = 30) -> None:
    """Mark payment confirmed, upgrade to pro, set expiry."""
    now     = datetime.now()
    expires = (now + timedelta(days=days)).isoformat()
    with _get_conn() as conn:
        conn.execute(
            """UPDATE subscribers
               SET tier='pro', payment_confirmed=1, paid_at=?, expires_at=?,
                   state='setup_step1'
               WHERE user_id=?""",
            (now.isoformat(), expires, user_id),
        )
        conn.commit()
    logger.info(f"Pro payment confirmed: {user_id}, expires {expires[:10]}")


def save_pairs(user_id: str, pairs: list[str]) -> None:
    with _get_conn() as conn:
        conn.execute(
            "UPDATE subscribers SET pairs=?, state='active' WHERE user_id=?",
            (json.dumps(pairs), user_id),
        )
        conn.commit()
    logger.info(f"Pairs saved for {user_id}: {pairs}")


# ── Queries ───────────────────────────────────────────────────────────────────
def get_free_subscribers() -> list[dict]:
    """All free-tier active subscribers."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM subscribers WHERE state='active' AND tier='free'"
        ).fetchall()
        return [dict(r) for r in rows]


def get_pro_subscribers() -> list[dict]:
    """All pro-tier active, paid, non-expired subscribers."""
    now = datetime.now().isoformat()
    with _get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM subscribers
               WHERE state='active' AND tier='pro'
               AND payment_confirmed=1
               AND (expires_at IS NULL OR expires_at > ?)""",
            (now,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_active_subscribers() -> list[dict]:
    """All active subscribers (free + pro)."""
    return get_free_subscribers() + get_pro_subscribers()


def list_all_subscribers() -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM subscribers ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
