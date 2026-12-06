"""Lightweight sandbox integration services (batch scoring, CRM task feed, writable outcomes DB)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from v2.backend.config import DEFAULT_SERVICE_MARGIN, OUTCOMES_DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.frequency_cap_service import (
    bump_cap_cache_epoch,
    get_effective_action_with_frequency_cap,
    get_frequency_cap_settings,
    load_recent_channel_contacts,
)
from v2.backend.services.model_service import ACTION_DISPLAY_NAMES
from v2.backend.services.worklist_service import iter_eligible_worklist_rows
from v2.closed_loop.evaluator import evaluate_monthly_holdout
from v2.closed_loop.service import get_closed_loop_summary
from v2.evaluation.uplift_metrics import ACTION_COSTS

PROVIDER_MOCK_LABEL = "mocked: not connected to a provider"


def score_batch(
    *,
    customer_ids: Optional[List[int]] = None,
    due_within_days: Optional[int] = None,
    reference_date: Optional[str] = None,
    limit: int = 100,
    max_contacts_30d: Optional[int] = None,
    min_gap_days: Optional[int] = None,
    outcomes_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return batch risk, segment, best action, net value, and contact window for requested customers."""
    store = get_customer_store()
    df = store.df
    ref_str = reference_date or str(pd.to_datetime(df["observation_date"]).max().date())
    cap_cfg = get_frequency_cap_settings(outcomes_db_path)
    eff_max = cap_cfg["max_contacts_30d"] if max_contacts_30d is None else int(max_contacts_30d)
    eff_gap = cap_cfg["min_gap_days"] if min_gap_days is None else int(min_gap_days)
    events_map = load_recent_channel_contacts(outcomes_db_path)

    if customer_ids:
        wanted = set(int(c) for c in customer_ids)
        sub = df[df["customer_id"].isin(wanted)].head(limit)
    elif due_within_days is not None:
        ref_dt = pd.Timestamp(ref_str)
        due_dt = pd.to_datetime(df["due_date"])
        delta_days = (due_dt - ref_dt).dt.days
        sub = df[(delta_days >= 0) & (delta_days <= int(due_within_days))].sort_values(
            "estimated_incremental_net_value", ascending=False
        ).head(limit)
    else:
        sub = df.sort_values("estimated_incremental_net_value", ascending=False).head(limit)

    items = []
    for _, r in sub.iterrows():
        eff_act, _, cap_reason = get_effective_action_with_frequency_cap(
            r, events_map, max_contacts_30d=eff_max, min_gap_days=eff_gap
        )
        items.append({
            "customer_id": int(r["customer_id"]),
            "due_date": str(r["due_date"])[:10],
            "risk_probability": round(float(r["churn_prob"]), 4),
            "risk_category": str(r["risk_category"]),
            "segment": str(r["segment"]),
            "best_action": eff_act,
            "display_action": ACTION_DISPLAY_NAMES.get(eff_act, eff_act),
            "net_value": 0.0 if cap_reason is not None else round(float(r["estimated_incremental_net_value"]), 2),
            "reason": cap_reason if cap_reason is not None else "Eligible under policy & frequency cap rules",
            "frequency_cap_blocked": cap_reason is not None,
            "best_contact_window": str(r["best_contact_window"]),
            "simulated_label": "Simulated estimate (synthetic V2 model)",
        })
    return {
        "count": len(items),
        "reference_date": ref_str,
        "frequency_cap_settings": {"max_contacts_30d": eff_max, "min_gap_days": eff_gap},
        "provider_status": PROVIDER_MOCK_LABEL,
        "simulated_label": "Synthetic V2 batch scoring; SMS/email sending is mocked: not connected to a provider.",
        "items": items,
    }


def list_worklist_tasks(
    *,
    action: Optional[str] = None,
    risk_category: Optional[str] = None,
    segment: Optional[str] = None,
    assigned_role: Optional[str] = None,
    page: int = 1,
    page_size: int = 25,
    max_contacts_30d: Optional[int] = None,
    min_gap_days: Optional[int] = None,
    outcomes_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return CRM-style task objects built directly from canonical eligible worklist rows."""
    eligible_rows = iter_eligible_worklist_rows(
        action=action,
        risk_category=risk_category,
        segment=segment,
        max_contacts_30d=max_contacts_30d,
        min_gap_days=min_gap_days,
        outcomes_db_path=outcomes_db_path,
    )
    tasks: List[Dict[str, Any]] = []
    role_filter = assigned_role.strip().lower() if assigned_role and assigned_role.strip().lower() != "all" else None

    for row in eligible_rows:
        never_tag = str(row["never_offered_manager_review"] or "")
        role = "manager" if never_tag else "advisor"
        if role_filter and role != role_filter:
            continue
        cid = int(row["customer_id"])
        act = str(row["action"])
        reason = (
            never_tag
            if never_tag
            else f"{row['eligibility_status']} (Segment: {row['segment']}, Risk: {row['risk_category']})"
        )
        tasks.append({
            "task_id": f"SP-V2-{cid:05d}",
            "customer_id": cid,
            "vehicle_id": int(row["vehicle_id"]),
            "action": act,
            "display_action": ACTION_DISPLAY_NAMES.get(act, act),
            "due_date": str(row["due_date"]),
            "best_contact_window": str(row["best_contact_window"]),
            "channel": str(row["primary_channel"]),
            "reason": reason,
            "assigned_role": role,
            "simulated_net_value": float(row["simulated_net_value"]),
        })

    total = len(tasks)
    start = (page - 1) * page_size
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "provider_status": PROVIDER_MOCK_LABEL,
        "note": "Synthetic CRM task preview (mocked: not connected to a provider).",
        "items": tasks[start : start + page_size],
    }


def _ensure_outcomes_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS logged_outcomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                outcome TEXT NOT NULL,
                event_ts TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def evaluate_logged_outcomes(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Read logged outcomes from separate writable SQLite DB and summarize via closed_loop.evaluator."""
    target = Path(db_path) if db_path is not None else OUTCOMES_DB_PATH
    if not target.exists():
        return {
            "total_logged": 0,
            "completion_rate": None,
            "by_outcome": {},
            "by_action": {},
            "holdout_comparison": None,
            "precomputed_5seed_summary_available": bool(get_closed_loop_summary().get("available")),
        }

    conn = sqlite3.connect(str(target))
    try:
        df = pd.read_sql_query("SELECT customer_id, action, outcome, event_ts, recorded_at FROM logged_outcomes", conn)
    finally:
        conn.close()

    if len(df) == 0:
        return {
            "total_logged": 0,
            "completion_rate": None,
            "by_outcome": {},
            "by_action": {},
            "holdout_comparison": None,
            "precomputed_5seed_summary_available": bool(get_closed_loop_summary().get("available")),
        }

    df["realized_completed"] = df["outcome"].isin(["completed", "redeemed"]).astype(int)
    df["group"] = df["action"].apply(lambda a: "holdout" if a == "reminder" else "policy")
    df["exploration_cost"] = 0.0
    df["is_explored"] = 0
    df["guardrail_blocked"] = (df["action"] == "none").astype(int)

    def _row_nv(r: pd.Series) -> float:
        disc_c, cont_c = ACTION_COSTS.get(str(r["action"]), (0.0, 0.0))
        rev = float(r["realized_completed"]) * (DEFAULT_SERVICE_MARGIN - float(disc_c))
        return rev - float(cont_c)

    df["realized_net_value"] = df.apply(_row_nv, axis=1)

    holdout_comp = None
    if (df["group"] == "policy").any() and (df["group"] == "holdout").any():
        holdout_comp = evaluate_monthly_holdout(df, seed=42, n_boot=50)

    return {
        "total_logged": int(len(df)),
        "completion_rate": round(float(df["realized_completed"].mean()), 4),
        "by_outcome": {str(k): int(v) for k, v in df["outcome"].value_counts().to_dict().items()},
        "by_action": {str(k): int(v) for k, v in df["action"].value_counts().to_dict().items()},
        "holdout_comparison": holdout_comp,
        "precomputed_5seed_summary_available": bool(get_closed_loop_summary().get("available")),
    }


def record_outcome_and_evaluate(
    *,
    customer_id: int,
    action: str,
    outcome: str,
    ts: str,
    outcomes_db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Persist an outreach outcome to separate writable SQLite DB and run closed-loop evaluator."""
    store = get_customer_store()
    if int(customer_id) not in store.by_cid:
        return None

    target = Path(outcomes_db_path) if outcomes_db_path is not None else OUTCOMES_DB_PATH
    _ensure_outcomes_db(target)
    recorded_at = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(target))
    try:
        conn.execute(
            "INSERT INTO logged_outcomes (customer_id, action, outcome, event_ts, recorded_at) VALUES (?, ?, ?, ?, ?)",
            (int(customer_id), str(action), str(outcome), str(ts), recorded_at),
        )
        conn.commit()
    finally:
        conn.close()
    if outcomes_db_path is None:
        bump_cap_cache_epoch()

    return {
        "recorded": True,
        "outcomes_db_path": str(target),
        "main_db_read_only": True,
        "provider_status": PROVIDER_MOCK_LABEL,
        "logged_row": {
            "customer_id": int(customer_id),
            "action": str(action),
            "outcome": str(outcome),
            "ts": str(ts),
            "recorded_at": recorded_at,
        },
        "closed_loop_evaluation": evaluate_logged_outcomes(target),
    }
