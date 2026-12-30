"""alerts.py — optional Telegram alerts for Azure-Inspect (secret-safe).

Reuses the same Telegram bot + channel as the rest of the homelab stack:
TELEGRAM_BOT_TOKEN + TELEGRAM_HOME_CHANNEL are read from ~/.hermes/.env at
call time. No token is embedded in source or passed on a command line.

If Telegram is unconfigured or the request fails, send() returns False (never
raises) so alerting can never break the refresh loop.

Alert cooldown: each alert type is rate-limited via a small SQLite table so the
same condition can't spam the channel (e.g. a sustained spend spike alerts once
per COOLDOWN_HOURS, not every 15-minute refresh).
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

_ENV_PATH = Path.home() / ".hermes" / ".env"
_DB_PATH = Path.home() / "code" / "Azure-Inspect" / "azure_inspect.db"

COOLDOWN_SECONDS = 12 * 3600  # 12h per alert type


def _read_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            out[key.strip()] = val.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def send(message: str) -> bool:
    """Post ``message`` to the configured Telegram channel. Best-effort."""
    import requests

    env = _read_env(_ENV_PATH)
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    channel = env.get("TELEGRAM_HOME_CHANNEL", "").strip()
    if not token or not channel:
        return False
    thread = env.get("TELEGRAM_HOME_CHANNEL_THREAD_ID", "").strip()
    payload: dict[str, object] = {
        "chat_id": channel,
        "text": message,
        "disable_web_page_preview": True,
    }
    if thread:
        payload["message_thread_id"] = thread
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json=payload,
            timeout=10,
        )
        return resp.status_code == 200
    except requests.RequestException:
        return False


def _last_alerted(key: str) -> float:
    try:
        con = sqlite3.connect(_DB_PATH)
        cur = con.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS alert_cooldown (key TEXT PRIMARY KEY, ts REAL)")
        row = cur.execute("SELECT ts FROM alert_cooldown WHERE key=?", (key,)).fetchone()
        con.close()
        return row[0] if row else 0.0
    except sqlite3.Error:
        return 0.0


def last_fired_prefix(prefix: str) -> float | None:
    """Return the most recent cooldown timestamp among keys starting with ``prefix``.

    Used by rule-level alert views (one row for "RBAC change", say) where the
    actual cooldown keys are per-entity (``rbac_added:Owner:p2``): this finds
    the most recent firing across all of them.
    """
    try:
        con = sqlite3.connect(_DB_PATH)
        cur = con.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS alert_cooldown (key TEXT PRIMARY KEY, ts REAL)")
        row = cur.execute(
            "SELECT MAX(ts) FROM alert_cooldown WHERE key LIKE ?", (prefix + "%",)
        ).fetchone()
        con.close()
        return row[0] if row and row[0] is not None else None
    except sqlite3.Error:
        return None


def _mark_alerted(key: str) -> None:
    try:
        con = sqlite3.connect(_DB_PATH)
        con.execute(
            "CREATE TABLE IF NOT EXISTS alert_cooldown (key TEXT PRIMARY KEY, ts REAL)"
        )
        con.execute(
            "INSERT INTO alert_cooldown(key, ts) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET ts=excluded.ts",
            (key, time.time()),
        )
        con.commit()
        con.close()
    except sqlite3.Error:
        pass


def _record(key: str, message: str) -> None:
    """Append ``message`` to the alert-history table (best-effort).

    This is what lets the dashboard show a "Recent alerts" panel in addition
    to the Telegram notification — Telegram delivery and on-dashboard history
    are independent, so a Telegram outage never hides an alert from the UI.
    """
    try:
        con = sqlite3.connect(_DB_PATH)
        con.execute(
            "CREATE TABLE IF NOT EXISTS alert_history "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, message TEXT, ts REAL)"
        )
        con.execute(
            "INSERT INTO alert_history(key, message, ts) VALUES(?, ?, ?)",
            (key, message, time.time()),
        )
        con.commit()
        con.close()
    except sqlite3.Error:
        pass


def recent(limit: int = 30) -> list[dict]:
    """Return the most recent alerts (newest first), for the dashboard."""
    try:
        con = sqlite3.connect(_DB_PATH)
        con.execute(
            "CREATE TABLE IF NOT EXISTS alert_history "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, message TEXT, ts REAL)"
        )
        rows = con.execute(
            "SELECT key, message, ts FROM alert_history ORDER BY ts DESC LIMIT ?",
            (limit,),
        ).fetchall()
        con.close()
    except sqlite3.Error:
        return []
    return [{"key": k, "message": m, "ts": ts} for k, m, ts in rows]


def alert(key: str, message: str) -> bool:
    """Send ``message`` only if ``key`` hasn't fired within COOLDOWN_SECONDS.

    Returns True if an alert was actually sent. The message is recorded to
    local history regardless of whether Telegram delivery succeeds, so it
    still shows up on the dashboard during a Telegram outage.
    """
    now = time.time()
    if now - _last_alerted(key) < COOLDOWN_SECONDS:
        return False
    _mark_alerted(key)
    _record(key, message)
    return send(message)
