"""Configurable per-channel 30-day & min-gap frequency cap guardrails (A1)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from v2.backend.config import OUTCOMES_DB_PATH
from v2.backend.services.customer_service import get_customer_store

DEFAULT_MAX_CONTACTS_30D = 2
DEFAULT_MIN_GAP_DAYS = 7


def _ensure_cap_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS guardrail_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS channel_contact_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                channel TEXT NOT NULL,
                contact_ts TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def get_frequency_cap_settings(db_path: Optional[Path] = None) -> Dict[str, int]:
    """Read configured max_contacts_30d (default 2) and min_gap_days (default 7)."""
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    out = {
        "max_contacts_30d": DEFAULT_MAX_CONTACTS_30D,
        "min_gap_days": DEFAULT_MIN_GAP_DAYS,
    }
    if not target.exists():
        return out
    conn = sqlite3.connect(str(target))
    try:
        tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='guardrail_settings'"
        ).fetchone()
        if tbl:
            for k, v in conn.execute("SELECT key, value FROM guardrail_settings").fetchall():
                if k in out:
                    out[k] = max(0, int(v))
    finally:
        conn.close()
    return out


def update_frequency_cap_settings(
    *,
    max_contacts_30d: int,
    min_gap_days: int,
    db_path: Optional[Path] = None,
) -> Dict[str, int]:
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    _ensure_cap_tables(target)
    conn = sqlite3.connect(str(target))
    try:
        conn.executemany(
            "INSERT INTO guardrail_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [
                ("max_contacts_30d", str(max(0, int(max_contacts_30d)))),
                ("min_gap_days", str(max(0, int(min_gap_days)))),
            ],
        )
        conn.commit()
    finally:
        conn.close()
    if db_path is None:
        from v2.backend.services.analytics_service import get_executive_overview
        get_executive_overview.cache_clear()
    return get_frequency_cap_settings(target)


def record_channel_contact(
    *,
    customer_id: int,
    channel: str,
    contact_ts: str,
    db_path: Optional[Path] = None,
) -> None:
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    _ensure_cap_tables(target)
    ch = channel.strip().lower()
    conn = sqlite3.connect(str(target))
    try:
        conn.execute(
            "INSERT INTO channel_contact_events (customer_id, channel, contact_ts) VALUES (?, ?, ?)",
            (int(customer_id), ch, str(contact_ts)),
        )
        conn.commit()
    finally:
        conn.close()


def _action_to_channel(action: str, row: pd.Series) -> Optional[str]:
    if action == "advisor_call":
        return "call"
    if action in ("proof_flex_slot", "discount", "reminder"):
        pref_map = {1: "sms", 2: "email", 3: "call"}
        pref = pref_map.get(int(row.get("preferred_channel_encoded", 0) or 0))
        if pref == "sms" and int(row.get("sms_consent") or 0) == 1:
            return "sms"
        if pref == "email" and int(row.get("email_consent") or 0) == 1:
            return "email"
        if int(row.get("sms_consent") or 0) == 1:
            return "sms"
        if int(row.get("email_consent") or 0) == 1:
            return "email"
        if action == "reminder" and int(row.get("call_consent") or 0) == 1:
            return "call"
    return None


def load_recent_channel_contacts(db_path: Optional[Path] = None) -> Dict[Tuple[int, str], List[pd.Timestamp]]:
    """Load recorded per-(customer_id, channel) contact timestamps from separate writable outcomes/cap DB."""
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    events: Dict[Tuple[int, str], List[pd.Timestamp]] = {}
    if not target.exists():
        return events

    conn = sqlite3.connect(str(target))
    try:
        has_ch = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='channel_contact_events'"
        ).fetchone()
        if has_ch:
            for cid, ch, ts_str in conn.execute("SELECT customer_id, channel, contact_ts FROM channel_contact_events").fetchall():
                ts = pd.to_datetime(ts_str, errors="coerce", utc=True)
                if pd.notna(ts):
                    events.setdefault((int(cid), str(ch).lower()), []).append(ts.tz_localize(None))

        has_out = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='logged_outcomes'"
        ).fetchone()
        if has_out:
            store = get_customer_store()
            for cid, act, ts_str in conn.execute("SELECT customer_id, action, event_ts FROM logged_outcomes").fetchall():
                idx = store.by_cid.get(int(cid))
                if idx is None:
                    continue
                ch = _action_to_channel(str(act), store.df.iloc[idx])
                ts = pd.to_datetime(ts_str, errors="coerce", utc=True)
                if ch and pd.notna(ts):
                    events.setdefault((int(cid), ch), []).append(ts.tz_localize(None))
    finally:
        conn.close()
    return events


def check_channel_frequency_cap(
    *,
    customer_id: int,
    channel: Optional[str],
    ref_date: pd.Timestamp,
    events_map: Dict[Tuple[int, str], List[pd.Timestamp]],
    max_contacts_30d: int = DEFAULT_MAX_CONTACTS_30D,
    min_gap_days: int = DEFAULT_MIN_GAP_DAYS,
) -> Tuple[bool, Optional[str]]:
    """Return (is_blocked, reason) when (customer_id, channel) exceeds 30d count or min_gap_days."""
    if not channel:
        return False, None
    timestamps = events_map.get((int(customer_id), channel.lower()), [])
    if not timestamps:
        if max_contacts_30d <= 0:
            return True, f"Frequency cap reached (0/{max_contacts_30d} contacts allowed per 30d on {channel})"
        return False, None

    ref_naive = ref_date.tz_localize(None) if ref_date.tzinfo is not None else ref_date
    within_30 = [t for t in timestamps if 0 <= (ref_naive - t).total_seconds() / 86400.0 <= 30.0]
    if len(within_30) >= max_contacts_30d:
        return True, f"Frequency cap reached ({len(within_30)}/{max_contacts_30d} {channel.upper()} contacts in 30d)"

    min_delta = min((ref_naive - t).total_seconds() / 86400.0 for t in timestamps if ref_naive >= t) if any(ref_naive >= t for t in timestamps) else None
    if min_delta is not None and min_delta < float(min_gap_days):
        return True, f"Frequency cap reached (last {channel.upper()} contact {min_delta:.1f}d ago < {min_gap_days}d min gap)"

    return False, None


def get_effective_action_with_frequency_cap(
    row: pd.Series,
    events_map: Dict[Tuple[int, str], List[pd.Timestamp]],
    *,
    max_contacts_30d: int = DEFAULT_MAX_CONTACTS_30D,
    min_gap_days: int = DEFAULT_MIN_GAP_DAYS,
    ref_date: Optional[pd.Timestamp] = None,
    action_override: Optional[str] = None,
) -> Tuple[str, Optional[str], Optional[str]]:
    """Return (effective_action, active_or_blocked_channel, frequency_cap_reason) respecting per-channel caps."""
    act = str(action_override) if action_override is not None else str(row["recommended_action"])
    if act == "none" or ((not events_map) and max_contacts_30d > 0):
        return act, _action_to_channel(act, row), None

    cid = int(row["customer_id"])
    r_dt = ref_date or pd.to_datetime(row["observation_date"])

    if act == "advisor_call":
        ch = "call"
        blocked, reason = check_channel_frequency_cap(
            customer_id=cid, channel=ch, ref_date=r_dt, events_map=events_map,
            max_contacts_30d=max_contacts_30d, min_gap_days=min_gap_days,
        )
        if blocked:
            return "none", ch, reason
        return act, ch, None

    sms_c = int(row.get("sms_consent") or 0) == 1
    email_c = int(row.get("email_consent") or 0) == 1
    call_c = int(row.get("call_consent") or 0) == 1
    if act in ("proof_flex_slot", "discount"):
        candidates = [c for c, ok in [("sms", sms_c), ("email", email_c)] if ok]
    else:  # reminder
        candidates = [c for c, ok in [("sms", sms_c), ("email", email_c), ("call", call_c)] if ok]

    if not candidates:
        return act, None, None

    pref = _action_to_channel(act, row)
    if pref in candidates:
        candidates = [pref] + [c for c in candidates if c != pref]

    first_reason = None
    for ch in candidates:
        blocked, reason = check_channel_frequency_cap(
            customer_id=cid, channel=ch, ref_date=r_dt, events_map=events_map,
            max_contacts_30d=max_contacts_30d, min_gap_days=min_gap_days,
        )
        if not blocked:
            return act, ch, None
        if first_reason is None:
            first_reason = reason
    return "none", candidates[0], first_reason or "Frequency cap reached"
