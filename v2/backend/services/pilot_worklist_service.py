"""Sandboxed Pilot Control Room — Checkpoint 1: Advisor Worklist service.

Stores ONLY simulated workflow state in a separate sandbox SQLite DB
(`pilot_sandbox.db`), never modifying `servicepulse_v2_clean.db` or existing
model/recommendation outputs. Server-side eligibility, consent, opt-out,
Sleeping Dog, dealership ownership, and 20-call/day capacity guardrails are
recalculated on every read and every status/assignment update.
"""

from __future__ import annotations

import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from v2.backend.config import ADVISOR_DAILY_CAPACITY, DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.model_service import ACTION_DISPLAY_NAMES, evaluate_customer_actions
from v2.backend.services.worklist_service import _load_never_offered_map
from v2.config import ACTIONS, V2_ROOT

DEFAULT_SANDBOX_DB_PATH = V2_ROOT / "db" / "pilot_sandbox.db"
VALID_WORKFLOW_STATUSES = (
    "Pending",
    "In Review",
    "Contacted (Simulated)",
    "Snoozed",
    "Dismissed",
)
DEMO_DISCLOSURE = (
    "Demo only · Synthetic data — Sandboxed advisor worklist simulation. "
    "No real CRM integration, real messages, or live customer outcomes."
)


def get_sandbox_db_path() -> Path:
    override = os.getenv("SP_V2_PILOT_SANDBOX_DB")
    return Path(override) if override else DEFAULT_SANDBOX_DB_PATH


def _ensure_sandbox_db(db_path: Optional[Path] = None) -> Path:
    path = db_path or get_sandbox_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pilot_worklist_state (
                customer_id INTEGER PRIMARY KEY,
                assigned_advisor_id INTEGER NULL,
                workflow_status TEXT NOT NULL DEFAULT 'Pending',
                advisor_note TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


@lru_cache(maxsize=1)
def _load_advisors_by_id() -> Dict[int, Dict[str, Any]]:
    """Load synthetic advisors from read-only servicepulse_v2_clean.db."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT advisor_id, dealership_id, name, experience_years FROM service_advisors ORDER BY dealership_id, advisor_id"
        ).fetchall()
    finally:
        conn.close()
    return {
        int(r[0]): {
            "advisor_id": int(r[0]),
            "dealership_id": int(r[1]),
            "name": str(r[2]),
            "experience_years": int(r[3]),
        }
        for r in rows
    }


def _load_sandbox_opt_outs(db_path: Optional[Path] = None) -> Dict[int, set[str]]:
    """Load sandboxed opt-out channels per customer_id from pilot_outcomes (if present)."""
    path = _ensure_sandbox_db(db_path)
    conn = sqlite3.connect(str(path), timeout=15.0)
    try:
        tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='pilot_outcomes'"
        ).fetchone()
        if not tbl:
            return {}
        rows = conn.execute(
            "SELECT customer_id, LOWER(COALESCE(channel, 'unknown')) FROM pilot_outcomes WHERE outcome_status = 'opted_out'"
        ).fetchall()
    finally:
        conn.close()
    opt_map: Dict[int, set[str]] = defaultdict(set)
    for cid, ch in rows:
        opt_map[int(cid)].add(str(ch or "unknown").strip().lower() or "unknown")
    return opt_map


def _apply_sandbox_opt_outs(
    customer_id: int,
    opt_o: bool,
    sms_c: bool,
    email_c: bool,
    call_c: bool,
    sandbox_opt_map: Dict[int, set[str]],
) -> Tuple[bool, bool, bool, bool, List[str]]:
    """Apply sandbox opt-out suppression while preserving channel-specific granularity."""
    chans = sandbox_opt_map.get(int(customer_id))
    if not chans:
        return opt_o, sms_c, email_c, call_c, []
    notes: List[str] = []
    if "unknown" in chans or "" in chans:
        opt_o = True
        notes.append("Sandbox opt-out suppression")
    else:
        if "sms" in chans:
            sms_c = False
            notes.append("Sandbox SMS opt-out")
        if "email" in chans:
            email_c = False
            notes.append("Sandbox Email opt-out")
        if "call" in chans:
            call_c = False
            notes.append("Sandbox Call opt-out")
    return opt_o, sms_c, email_c, call_c, notes


def _evaluate_customer_eligibility(
    customer_id: int,
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Recalculate canonical server-side eligibility, consent, Sleeping Dog & capacity gates."""
    store = get_customer_store()
    idx = store.by_cid.get(int(customer_id))
    if idx is None:
        return {"found": False, "contact_allowed": False, "block_reason": "Customer not found"}

    r = store.df.iloc[idx]
    act = str(r["recommended_action"])
    seg = str(r["segment"])
    opt_o = bool((r.get("opted_out") or 0) == 1)
    sms_c = bool((r.get("sms_consent") or 0) == 1)
    email_c = bool((r.get("email_consent") or 0) == 1)
    call_c = bool((r.get("call_consent") or 0) == 1)
    sandbox_opt_map = _load_sandbox_opt_outs(sandbox_db_path)
    opt_o, sms_c, email_c, call_c, sb_opt_notes = _apply_sandbox_opt_outs(
        int(customer_id), opt_o, sms_c, email_c, call_c, sandbox_opt_map
    )
    consent_channels = ", ".join([k for k, v in [("SMS", sms_c), ("Email", email_c), ("Call", call_c)] if v])

    reasons: List[str] = []
    if seg == "Sleeping Dogs":
        reasons.append("Sleeping Dog suppression")
    if opt_o:
        reasons.append("Sandbox opt-out suppression" if "Sandbox opt-out suppression" in sb_opt_notes else "Customer opted out")
    if act == "none":
        reasons.append("Recommended action is 'none'")
    if not consent_channels:
        reasons.append("Missing active channel consent")

    if not reasons:
        p_b_map = {a: float(r[f"p_book_{a}"]) for a in ACTIONS}
        _, comps = evaluate_customer_actions(p_b_map, sms_c, email_c, call_c, opt_o, is_sleeping_dog=False)
        comp = next((c for c in comps if c["action"] == act), None)
        if comp is None or not bool(comp["eligible"]):
            ch_note = f" ({', '.join(sb_opt_notes)})" if sb_opt_notes else ""
            reasons.append(f"Ineligible for recommended action under consent gates{ch_note}")

    # Enforce 20/day per-dealership advisor_call cap deterministically by NV rank
    if not reasons and act == "advisor_call":
        dealer_id = int(r["dealership_id"])
        obs_date = str(r["observation_date"])
        df_sub = store.df[
            (store.df["recommended_action"] == "advisor_call")
            & (store.df["dealership_id"] == dealer_id)
            & (store.df["observation_date"] == obs_date)
        ].sort_values("estimated_incremental_net_value", ascending=False, kind="mergesort")
        allowed_cids = set(df_sub["customer_id"].astype(int).head(ADVISOR_DAILY_CAPACITY).tolist())
        if int(customer_id) not in allowed_cids:
            reasons.append(f"Exceeds {ADVISOR_DAILY_CAPACITY}/day dealership advisor call capacity")

    return {
        "found": True,
        "customer_id": int(customer_id),
        "dealership_id": int(r["dealership_id"]),
        "recommended_action": act,
        "segment": seg,
        "consent_channels": consent_channels or "None",
        "contact_allowed": len(reasons) == 0,
        "block_reason": "; ".join(reasons) if reasons else "",
    }


@lru_cache(maxsize=1)
def _build_base_worklist_records() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build immutable read-only base lists: (eligible_contact_rows, non_contact_manager_review_rows)."""
    store = get_customer_store()
    df = store.df.sort_values("estimated_incremental_net_value", ascending=False, kind="mergesort")
    never_map = _load_never_offered_map()
    advisor_counts: Dict[Tuple[int, str], int] = defaultdict(int)

    eligible_rows: List[Dict[str, Any]] = []
    non_contact_review_rows: List[Dict[str, Any]] = []

    for _, r in df.iterrows():
        cid = int(r["customer_id"])
        act = str(r["recommended_action"])
        seg = str(r["segment"])
        opt_o = bool((r.get("opted_out") or 0) == 1)
        sms_c = bool((r.get("sms_consent") or 0) == 1)
        email_c = bool((r.get("email_consent") or 0) == 1)
        call_c = bool((r.get("call_consent") or 0) == 1)
        consent_channels = ", ".join([k for k, v in [("SMS", sms_c), ("Email", email_c), ("Call", call_c)] if v])

        never_tag = never_map.get(cid, "")
        declined_val = r.get("declined_job_value_total")
        has_declined = declined_val is not None and float(declined_val or 0.0) > 0.0
        advisor_review_tag = "Declined job → Advisor review" if has_declined else ""

        block_reasons: List[str] = []
        if seg == "Sleeping Dogs":
            block_reasons.append("Sleeping Dog suppression")
        if opt_o:
            block_reasons.append("Customer opted out")
        if act == "none":
            block_reasons.append("No-contact ('none') recommendation")
        if not consent_channels:
            block_reasons.append("Missing active channel consent")

        if not block_reasons:
            p_b_map = {a: float(r[f"p_book_{a}"]) for a in ACTIONS}
            _, comps = evaluate_customer_actions(p_b_map, sms_c, email_c, call_c, opt_o, is_sleeping_dog=False)
            comp = next((c for c in comps if c["action"] == act), None)
            if comp is None or not bool(comp["eligible"]):
                block_reasons.append("Ineligible under channel consent")

        if not block_reasons and act == "advisor_call":
            cap_key = (int(r["dealership_id"]), str(r["observation_date"]))
            if advisor_counts[cap_key] >= ADVISOR_DAILY_CAPACITY:
                block_reasons.append(f"Advisor call cap ({ADVISOR_DAILY_CAPACITY}/day) reached")
            else:
                advisor_counts[cap_key] += 1

        rec = {
            "customer_id": cid,
            "customer_name": str(r["name"] or f"Customer #{cid}"),
            "dealership_id": int(r["dealership_id"]),
            "dealership_name": str(r["dealership_name"] or f"Dealership {int(r['dealership_id'])}"),
            "recommended_action": act,
            "display_action": ACTION_DISPLAY_NAMES.get(act, act),
            "segment": seg,
            "risk_category": str(r["risk_category"]),
            "consent_channels": consent_channels or "None",
            "simulated_net_value": round(float(r["estimated_incremental_net_value"]), 2),
            "never_offered_manager_review": never_tag,
            "advisor_review_tag": advisor_review_tag,
            "contact_allowed": len(block_reasons) == 0,
            "block_reason": "; ".join(block_reasons),
        }

        if len(block_reasons) == 0:
            eligible_rows.append(rec)
        elif never_tag:
            # Non-contact customers with never-offered gaps remain visible for read-only Manager gap review,
            # strictly blocked from any outreach action.
            non_contact_review_rows.append(rec)

    return eligible_rows, non_contact_review_rows


def _load_sandbox_state_map(db_path: Optional[Path] = None) -> Dict[int, Dict[str, Any]]:
    path = _ensure_sandbox_db(db_path)
    conn = sqlite3.connect(str(path))
    try:
        rows = conn.execute(
            "SELECT customer_id, assigned_advisor_id, workflow_status, advisor_note, updated_at FROM pilot_worklist_state"
        ).fetchall()
    finally:
        conn.close()
    return {
        int(r[0]): {
            "assigned_advisor_id": (int(r[1]) if r[1] is not None else None),
            "workflow_status": str(r[2]),
            "advisor_note": str(r[3]),
            "updated_at": str(r[4]),
        }
        for r in rows
    }


def get_pilot_worklist(
    *,
    view_mode: str = "eligible",
    dealership_id: Optional[int] = None,
    action: Optional[str] = None,
    workflow_status: Optional[str] = None,
    advisor_id: Optional[int] = None,
    review_filter: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 15,
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return paginated Pilot Control Room Advisor Worklist merged with sandbox workflow state."""
    eligible_rows, non_contact_review_rows = _build_base_worklist_records()
    advisors = _load_advisors_by_id()
    state_map = _load_sandbox_state_map(sandbox_db_path)
    sandbox_opt_map = _load_sandbox_opt_outs(sandbox_db_path)

    # Apply dynamic sandbox opt-outs to worklist rows without mutating cached base rows
    if sandbox_opt_map:
        store = get_customer_store()
        updated_eligible: List[Dict[str, Any]] = []
        for r in eligible_rows:
            cid = r["customer_id"]
            if cid not in sandbox_opt_map:
                updated_eligible.append(r)
                continue
            elig = _evaluate_customer_eligibility(cid, sandbox_db_path=sandbox_db_path)
            if elig["contact_allowed"]:
                updated_eligible.append({**r, "consent_channels": elig["consent_channels"]})
            elif r["never_offered_manager_review"]:
                non_contact_review_rows = [*non_contact_review_rows, {**r, "consent_channels": elig["consent_channels"], "contact_allowed": False, "block_reason": elig["block_reason"]}]
        eligible_rows = updated_eligible

    base_list = non_contact_review_rows if view_mode == "non_contact_review" else eligible_rows

    # Compute status summary across eligible rows
    status_counts = {s: 0 for s in VALID_WORKFLOW_STATUSES}
    assigned_count = 0
    unassigned_count = 0
    never_offered_eligible_count = 0
    declined_review_count = 0
    for r in eligible_rows:
        st = state_map.get(r["customer_id"], {})
        w_stat = st.get("workflow_status", "Pending")
        status_counts[w_stat] = status_counts.get(w_stat, 0) + 1
        if st.get("assigned_advisor_id") is not None:
            assigned_count += 1
        else:
            unassigned_count += 1
        if r["never_offered_manager_review"]:
            never_offered_eligible_count += 1
        if r["advisor_review_tag"]:
            declined_review_count += 1

    filtered: List[Dict[str, Any]] = []
    q = search.strip().lower() if search else ""
    for r in base_list:
        if dealership_id is not None and r["dealership_id"] != dealership_id:
            continue
        if action and action != "all" and r["recommended_action"] != action:
            continue
        if review_filter == "never_offered" and not r["never_offered_manager_review"]:
            continue
        if review_filter == "declined_job" and not r["advisor_review_tag"]:
            continue
        if q and (q not in str(r["customer_id"]) and q not in r["customer_name"].lower()):
            continue

        st = state_map.get(r["customer_id"], {})
        w_stat = "Blocked (Review Only)" if not r["contact_allowed"] else st.get("workflow_status", "Pending")
        ass_adv_id = st.get("assigned_advisor_id") if r["contact_allowed"] else None

        if workflow_status and workflow_status != "all" and w_stat != workflow_status:
            continue
        if advisor_id is not None and ass_adv_id != advisor_id:
            continue

        adv_info = advisors.get(ass_adv_id) if ass_adv_id is not None else None
        filtered.append({
            **r,
            "workflow_status": w_stat,
            "assigned_advisor_id": ass_adv_id,
            "assigned_advisor_name": adv_info["name"] if adv_info else "Unassigned",
            "advisor_note": st.get("advisor_note", ""),
            "updated_at": st.get("updated_at"),
        })

    total = len(filtered)
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size]

    return {
        "disclosure": DEMO_DISCLOSURE,
        "view_mode": view_mode,
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": {
            "eligible_contact_count": len(eligible_rows),
            "non_contact_never_offered_review_count": len(non_contact_review_rows),
            "never_offered_in_eligible_count": never_offered_eligible_count,
            "declined_job_advisor_review_count": declined_review_count,
            "assigned_count": assigned_count,
            "unassigned_count": unassigned_count,
            "advisor_daily_capacity": ADVISOR_DAILY_CAPACITY,
            "status_counts": status_counts,
        },
        "advisors": list(advisors.values()),
        "valid_statuses": list(VALID_WORKFLOW_STATUSES),
        "items": page_items,
    }


def update_pilot_worklist_item(
    *,
    customer_id: int,
    workflow_status: str,
    assigned_advisor_id: Optional[int] = None,
    advisor_note: str = "",
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate guardrails & dealership ownership server-side and persist to sandbox DB only."""
    if workflow_status not in VALID_WORKFLOW_STATUSES:
        raise ValueError(f"Invalid workflow_status '{workflow_status}'")

    elig = _evaluate_customer_eligibility(customer_id, sandbox_db_path=sandbox_db_path)
    if not elig["found"]:
        raise LookupError(f"Customer {customer_id} not found")
    if not elig["contact_allowed"]:
        raise PermissionError(f"Contact/workflow blocked by guardrails: {elig['block_reason']}")

    if assigned_advisor_id is not None:
        advisors = _load_advisors_by_id()
        adv = advisors.get(int(assigned_advisor_id))
        if adv is None:
            raise ValueError(f"Advisor {assigned_advisor_id} not found")
        if int(adv["dealership_id"]) != int(elig["dealership_id"]):
            raise ValueError(
                f"Dealership ownership violation: advisor {assigned_advisor_id} belongs to dealership "
                f"{adv['dealership_id']}, not customer dealership {elig['dealership_id']}"
            )

    now_iso = datetime.now(timezone.utc).isoformat()
    note_clean = (advisor_note or "").strip()[:300]
    path = _ensure_sandbox_db(sandbox_db_path)
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=15.0)
    try:
        conn.execute("BEGIN IMMEDIATE")
        if elig["recommended_action"] == "advisor_call" and workflow_status == "Contacted (Simulated)":
            # Serialize dealership-wide daily cap check across concurrent requests
            store = get_customer_store()
            obs_date = str(store.df.iloc[store.by_cid[int(customer_id)]]["observation_date"])
            same_day_cids = set(
                store.df.loc[
                    (store.df["recommended_action"] == "advisor_call")
                    & (store.df["dealership_id"] == int(elig["dealership_id"]))
                    & (store.df["observation_date"] == obs_date),
                    "customer_id",
                ]
                .astype(int)
                .tolist()
            )
            existing_rows = conn.execute(
                "SELECT customer_id FROM pilot_worklist_state WHERE workflow_status = 'Contacted (Simulated)'"
            ).fetchall()
            active_today = {int(r[0]) for r in existing_rows if int(r[0]) in same_day_cids}
            if int(customer_id) not in active_today and len(active_today) >= ADVISOR_DAILY_CAPACITY:
                conn.execute("ROLLBACK")
                raise PermissionError(
                    f"Dealership {elig['dealership_id']} reached {ADVISOR_DAILY_CAPACITY}/day advisor call capacity"
                )
        conn.execute(
            """
            INSERT INTO pilot_worklist_state (customer_id, assigned_advisor_id, workflow_status, advisor_note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(customer_id) DO UPDATE SET
                assigned_advisor_id = excluded.assigned_advisor_id,
                workflow_status = excluded.workflow_status,
                advisor_note = excluded.advisor_note,
                updated_at = excluded.updated_at
            """,
            (int(customer_id), assigned_advisor_id, workflow_status, note_clean, now_iso),
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    return {
        "customer_id": int(customer_id),
        "workflow_status": workflow_status,
        "assigned_advisor_id": assigned_advisor_id,
        "advisor_note": note_clean,
        "updated_at": now_iso,
        "sandbox_only": True,
        "disclosure": DEMO_DISCLOSURE,
    }


def reset_pilot_worklist_sandbox(sandbox_db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Clear only sandboxed workflow state; never touches servicepulse_v2_clean.db."""
    path = _ensure_sandbox_db(sandbox_db_path)
    conn = sqlite3.connect(str(path))
    try:
        deleted = conn.execute("DELETE FROM pilot_worklist_state").rowcount
        conn.commit()
    finally:
        conn.close()
    return {"reset": True, "cleared_rows": int(deleted or 0), "sandbox_only": True}
