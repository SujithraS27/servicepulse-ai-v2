"""Configurable per-channel 30-day & min-gap frequency cap guardrails (A1)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from v2.backend.config import OUTCOMES_DB_PATH
from v2.backend.services.customer_service import get_customer_store

DEFAULT_MAX_CONTACTS_30D = 2
DEFAULT_MIN_GAP_DAYS = 7
DEMO_SEED_LABEL = "Synthetic prior-contact history (demo)"
DEMO_SEED_VERSION = "v1_seed42_10pct"

_CAP_CACHE_EPOCH = 0


def get_cap_cache_epoch() -> int:
    return _CAP_CACHE_EPOCH


def bump_cap_cache_epoch() -> int:
    global _CAP_CACHE_EPOCH
    _CAP_CACHE_EPOCH += 1
    try:
        from v2.backend.services.analytics_service import get_executive_overview

        get_executive_overview.cache_clear()
    except Exception:
        pass
    return _CAP_CACHE_EPOCH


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
                contact_ts TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'Synthetic prior-contact history (demo)'
            )
            """
        )
        cols = {row[1] for row in conn.execute("PRAGMA table_info(channel_contact_events)").fetchall()}
        if "source" not in cols:
            conn.execute(
                "ALTER TABLE channel_contact_events ADD COLUMN source TEXT NOT NULL DEFAULT 'Synthetic prior-contact history (demo)'"
            )
        conn.commit()
    finally:
        conn.close()


def ensure_demo_prior_contacts_seeded(db_path: Optional[Path] = None, *, force: bool = False) -> int:
    """Persist default caps (2/7) and deterministically seed 10% demo prior contacts into sandbox DB only."""
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    _ensure_cap_tables(target)
    conn = sqlite3.connect(str(target))
    try:
        conn.execute(
            "INSERT OR IGNORE INTO guardrail_settings (key, value) VALUES ('max_contacts_30d', ?)",
            (str(DEFAULT_MAX_CONTACTS_30D),),
        )
        conn.execute(
            "INSERT OR IGNORE INTO guardrail_settings (key, value) VALUES ('min_gap_days', ?)",
            (str(DEFAULT_MIN_GAP_DAYS),),
        )
        ver_row = conn.execute(
            "SELECT value FROM guardrail_settings WHERE key='demo_prior_contacts_seed_version'"
        ).fetchone()
        cnt_row = conn.execute("SELECT COUNT(*) FROM channel_contact_events").fetchone()
        existing_cnt = int(cnt_row[0]) if cnt_row else 0
        if not force and ver_row and ver_row[0] == DEMO_SEED_VERSION and existing_cnt > 0:
            conn.commit()
            return 0

        if force:
            conn.execute("DELETE FROM channel_contact_events WHERE source = ?", (DEMO_SEED_LABEL,))

        store = get_customer_store()
        df = store.df
        elig_df = df[
            (df["opted_out"].fillna(0) == 0)
            & (df["segment"] != "Sleeping Dogs")
            & (df["recommended_action"] != "none")
            & ((df["sms_consent"] == 1) | (df["email_consent"] == 1) | (df["call_consent"] == 1))
        ].sort_values("estimated_incremental_net_value", ascending=False, kind="mergesort")

        all_elig_cids = [int(c) for c in elig_df["customer_id"].tolist()]
        rng = np.random.default_rng(42)
        target_n = max(1, int(round(0.10 * len(df))))  # ~2,500 customers (10% of 25,000)

        # Ensure top-10 high-NV ranks #3 and #8 showcase blocked-cap reasons when filter is off
        forced_blocked = [all_elig_cids[i] for i in (2, 7) if i < len(all_elig_cids)]
        pool = [c for c in all_elig_cids if c not in set(forced_blocked)]
        chosen_rest = rng.choice(pool, size=max(0, target_n - len(forced_blocked)), replace=False).tolist()
        seeded_cids = forced_blocked + [int(c) for c in chosen_rest]

        # 30% get 2-3 contacts (-4d, -14d[, -23d]) -> blocked under default (2, 7)
        # 70% get 1 contact (-10d) -> allowed under (2, 7), blocked when tightened to (1, 14)
        heavy_cut = len(forced_blocked) + int(round(0.30 * len(chosen_rest)))
        rows_to_insert: List[Tuple[int, str, str, str]] = []
        for idx_pos, cid in enumerate(seeded_cids):
            r = df.iloc[store.by_cid[cid]]
            obs_dt = pd.to_datetime(r["observation_date"])
            channels = [
                ch
                for ch, col in (("sms", "sms_consent"), ("email", "email_consent"), ("call", "call_consent"))
                if int(r.get(col) or 0) == 1
            ]
            if not channels:
                continue
            if idx_pos < heavy_cut:
                lags = [4, 14, 23] if (idx_pos % 2 == 0 and idx_pos >= len(forced_blocked)) else [4, 14]
            else:
                lags = [10]
            for lag_d in lags:
                ts_str = (obs_dt - pd.Timedelta(days=int(lag_d))).isoformat()
                for ch in channels:
                    rows_to_insert.append((cid, ch, ts_str, DEMO_SEED_LABEL))

        conn.executemany(
            "INSERT INTO channel_contact_events (customer_id, channel, contact_ts, source) VALUES (?, ?, ?, ?)",
            rows_to_insert,
        )
        conn.execute(
            "INSERT INTO guardrail_settings (key, value) VALUES ('demo_prior_contacts_seed_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (DEMO_SEED_VERSION,),
        )
        conn.commit()
        return len(rows_to_insert)
    finally:
        conn.close()


def get_frequency_cap_settings(db_path: Optional[Path] = None) -> Dict[str, int]:
    """Read configured max_contacts_30d (default 2) and min_gap_days (default 7)."""
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    if db_path is None:
        ensure_demo_prior_contacts_seeded()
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
    if db_path is None:
        ensure_demo_prior_contacts_seeded()
    else:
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
        bump_cap_cache_epoch()
    return get_frequency_cap_settings(db_path)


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
            "INSERT INTO channel_contact_events (customer_id, channel, contact_ts, source) VALUES (?, ?, ?, ?)",
            (int(customer_id), ch, str(contact_ts), "logged_contact"),
        )
        conn.commit()
    finally:
        conn.close()
    if db_path is None:
        bump_cap_cache_epoch()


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
    if db_path is None:
        ensure_demo_prior_contacts_seeded()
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


@lru_cache(maxsize=16)
def get_capped_recommendations_overlay(
    max_contacts_30d: int,
    min_gap_days: int,
    mode: str,
    epoch: int,
    db_path_str: str = "",
) -> Dict[str, Any]:
    """Compute cached effective actions and frequency-cap block reasons keyed on cap settings & mode."""
    from v2.backend.services.phase_a_service import get_rule_based_recommendations_df
    from v2.config import ACTIONS

    sel_mode = "rule_based" if str(mode).strip().lower() == "rule_based" else "uplift"
    if sel_mode == "rule_based":
        df = get_rule_based_recommendations_df()
        act_col = "rule_action"
        nv_col = "rule_net_value"
    else:
        df = get_customer_store().df
        act_col = "recommended_action"
        nv_col = "estimated_incremental_net_value"

    target_db = Path(db_path_str) if db_path_str else None
    events_map = load_recent_channel_contacts(target_db)

    n = len(df)
    eff_actions = [str(a) for a in df[act_col].tolist()]
    eff_nvs = [float(v) for v in df[nv_col].tolist()]
    cap_reasons: List[Optional[str]] = [None] * n
    blocked_count = 0

    if events_map or max_contacts_30d <= 0:
        cids = df["customer_id"].to_numpy(dtype=int)
        obs_arr = df["observation_date"].to_numpy()
        sms_arr = df["sms_consent"].fillna(0).to_numpy(dtype=int)
        email_arr = df["email_consent"].fillna(0).to_numpy(dtype=int)
        call_arr = df["call_consent"].fillna(0).to_numpy(dtype=int)
        pref_arr = df["preferred_channel_encoded"].fillna(0).to_numpy(dtype=int)
        pref_map = {1: "sms", 2: "email", 3: "call"}

        for idx in range(n):
            act = eff_actions[idx]
            if act == "none":
                continue
            cid = int(cids[idx])
            if max_contacts_30d > 0 and not (
                (cid, "sms") in events_map or (cid, "email") in events_map or (cid, "call") in events_map
            ):
                continue

            r_dt = pd.to_datetime(obs_arr[idx])
            if act == "advisor_call":
                blocked, reason = check_channel_frequency_cap(
                    customer_id=cid,
                    channel="call",
                    ref_date=r_dt,
                    events_map=events_map,
                    max_contacts_30d=max_contacts_30d,
                    min_gap_days=min_gap_days,
                )
            else:
                sms_c = sms_arr[idx] == 1
                email_c = email_arr[idx] == 1
                call_c = call_arr[idx] == 1
                if act in ("proof_flex_slot", "discount"):
                    candidates = [c for c, ok in [("sms", sms_c), ("email", email_c)] if ok]
                else:
                    candidates = [c for c, ok in [("sms", sms_c), ("email", email_c), ("call", call_c)] if ok]
                if not candidates:
                    continue
                pref = pref_map.get(int(pref_arr[idx]))
                if pref in candidates:
                    candidates = [pref] + [c for c in candidates if c != pref]
                blocked = True
                reason = None
                for ch in candidates:
                    b, rsn = check_channel_frequency_cap(
                        customer_id=cid,
                        channel=ch,
                        ref_date=r_dt,
                        events_map=events_map,
                        max_contacts_30d=max_contacts_30d,
                        min_gap_days=min_gap_days,
                    )
                    if not b:
                        blocked = False
                        reason = None
                        break
                    if reason is None:
                        reason = rsn

            if blocked:
                eff_actions[idx] = "none"
                eff_nvs[idx] = 0.0
                cap_reasons[idx] = reason or "Frequency cap reached"
                blocked_count += 1

    action_summary = []
    eff_series = pd.Series(eff_actions)
    nv_series = pd.Series(eff_nvs, dtype=float)
    from v2.backend.services.model_service import ACTION_DISPLAY_NAMES

    for act in ACTIONS:
        mask = eff_series == act
        action_summary.append({
            "action": act,
            "display_action": ACTION_DISPLAY_NAMES[act],
            "count": int(mask.sum()),
            "total_sim_net_value": round(float(nv_series[mask].sum()), 2),
        })

    return {
        "effective_actions": eff_actions,
        "effective_nvs": eff_nvs,
        "cap_reasons": cap_reasons,
        "blocked_by_frequency_cap": blocked_count,
        "action_summary": action_summary,
    }
