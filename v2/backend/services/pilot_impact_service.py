"""Sandboxed Pilot Control Room — Checkpoint 3: Pilot Impact Analytics service.

Compares the deterministic 90:10 Policy vs Holdout experiment assignment
(from Pilot Design, seed=42) against sandbox-uploaded pilot outcomes
(`pilot_sandbox.db`) and, when explicitly selected, historical synthetic
completed repair orders (`servicepulse_v2_clean.db`, strictly read-only).

Truthfulness & Safeguards:
- Never claims proven causal uplift or measured business revenue.
- Counts ONLY 'completed' outcomes as completions ('booked' / 'attended' excluded).
- Deduplicates per (customer_id, vehicle_id) within the observation window.
- Excludes pre-assignment outcomes (outcome_date < observation_date).
- Reports immature cohorts without treating missing outcomes as failures.
- Reports unmatched and quarantined outcomes separately.
- Distinguishes zero observed violations vs not measured vs no available data.
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from v2.backend.config import ADVISOR_DAILY_CAPACITY, DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.pilot_outcome_service import ensure_outcome_sandbox_tables
from v2.backend.services.pilot_worklist_service import get_sandbox_db_path

IMPACT_BANNER_TITLE = "DEMO ONLY · SYNTHETIC PILOT ANALYTICS"
IMPACT_BANNER_BODY = (
    "Policy versus holdout comparisons use synthetic data and simulated pilot outcomes. "
    "Results are not measured dealership performance or proven causal impact."
)

MIN_MATURE_POLICY_FOR_COMPARISON = 30
MIN_MATURE_HOLDOUT_FOR_COMPARISON = 10
DEFAULT_MATURITY_DAYS = 30
DEFAULT_AS_OF_DATE = "2025-07-31"
ASSIGNMENT_SEED = 42
HOLDOUT_SHARE = 0.10


@lru_cache(maxsize=1)
def _get_experiment_assignment_df() -> pd.DataFrame:
    """Return canonical deterministic 90:10 Policy vs Holdout assignment (seed=42).

    Reuses the exact assignment logic from Pilot Design (`pilot_service.py`)
    over the 25,000 synthetic customer cohort.
    """
    store = get_customer_store()
    cols = [
        "customer_id",
        "vehicle_id",
        "dealership_id",
        "dealership_name",
        "observation_date",
        "due_date",
        "is_mature",
        "segment",
        "opted_out",
        "sms_consent",
        "email_consent",
        "call_consent",
        "recommended_action",
        "risk_category",
    ]
    df = store.df[cols].copy()
    rng = np.random.default_rng(ASSIGNMENT_SEED)
    n = len(df)
    target_holdout = int(round(HOLDOUT_SHARE * n))
    perm = rng.permutation(n)
    arms = np.full(n, "policy", dtype=object)
    arms[perm[:target_holdout]] = "holdout"
    df["arm"] = arms
    return df


@lru_cache(maxsize=1)
def _load_vehicle_owner_map() -> Dict[int, int]:
    """Map vehicle_id -> customer_id from read-only servicepulse_v2_clean.db."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT vehicle_id, customer_id FROM vehicles").fetchall()
    finally:
        conn.close()
    return {int(r[0]): int(r[1]) for r in rows}


@lru_cache(maxsize=1)
def _load_baseline_completed_ros() -> List[Dict[str, Any]]:
    """Load completed synthetic repair orders & non-erroneous invoice totals (read-only)."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            """
            SELECT ro.ro_id, v.customer_id, ro.vehicle_id, ro.dealership_id,
                   substr(ro.event_ts, 1, 10) AS outcome_date,
                   COALESCE(CASE WHEN pi.is_invoice_erroneous = 0 THEN pi.total_paid ELSE NULL END, NULL) AS net_paid
            FROM repair_orders ro
            JOIN vehicles v ON ro.vehicle_id = v.vehicle_id
            LEFT JOIN payments_invoices pi ON ro.ro_id = pi.ro_id
            WHERE ro.status = 'completed'
              AND ro.has_invalid_ts = 0
            """
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "source": "synthetic_baseline_ro",
            "ro_id": int(r[0]),
            "customer_id": int(r[1]),
            "vehicle_id": int(r[2]),
            "dealership_id": int(r[3]),
            "outcome_date": str(r[4]),
            "outcome_status": "completed",
            "channel": "baseline",
            "net_paid": (float(r[5]) if r[5] is not None else None),
        }
        for r in rows
    ]


def _load_sandbox_outcomes_and_stats(sandbox_db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load sandbox outcomes, quarantine count, and worklist contact state from pilot_sandbox.db."""
    path = ensure_outcome_sandbox_tables(sandbox_db_path)
    conn = sqlite3.connect(str(path), timeout=15.0)
    try:
        out_rows = conn.execute(
            """
            SELECT outcome_id, customer_id, vehicle_id, outcome_date, outcome_status,
                   LOWER(COALESCE(channel, 'unknown')), dealership_id, advisor_id
            FROM pilot_outcomes
            ORDER BY outcome_date ASC, outcome_id ASC
            """
        ).fetchall()
        quarantine_cnt = int(conn.execute("SELECT COUNT(*) FROM pilot_outcome_quarantine").fetchone()[0])
        batch_cnt = int(conn.execute("SELECT COUNT(*) FROM pilot_import_batches").fetchone()[0])
        q_reasons = conn.execute(
            "SELECT validation_error, COUNT(*) FROM pilot_outcome_quarantine GROUP BY validation_error"
        ).fetchall()

        wl_tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='pilot_worklist_state'"
        ).fetchone()
        contacted_cids: List[int] = []
        if wl_tbl:
            contacted_cids = [
                int(r[0])
                for r in conn.execute(
                    "SELECT customer_id FROM pilot_worklist_state WHERE workflow_status = 'Contacted (Simulated)'"
                ).fetchall()
            ]
    finally:
        conn.close()

    outcomes = [
        {
            "source": "sandbox_upload",
            "outcome_id": int(r[0]),
            "customer_id": int(r[1]),
            "vehicle_id": int(r[2]),
            "outcome_date": str(r[3]),
            "outcome_status": str(r[4]).lower(),
            "channel": str(r[5]),
            "dealership_id": int(r[6]),
            "advisor_id": (int(r[7]) if r[7] is not None else None),
            "net_paid": None,
        }
        for r in out_rows
    ]
    return {
        "outcomes": outcomes,
        "quarantine_count": quarantine_cnt,
        "quarantine_breakdown": {str(r[0]): int(r[1]) for r in q_reasons},
        "batch_count": batch_cnt,
        "contacted_cids": contacted_cids,
    }


def _parse_iso_date(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.strptime(val.strip()[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _compute_impact_core(
    *,
    dealership_id: Optional[int] = None,
    window_start: Optional[str] = None,
    window_end: Optional[str] = None,
    as_of_date: str = DEFAULT_AS_OF_DATE,
    maturity_days: int = DEFAULT_MATURITY_DAYS,
    outcome_source: str = "sandbox_only",
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Single source of truth for Impact Analytics calculations."""
    if outcome_source not in {"sandbox_only", "synthetic_baseline_and_sandbox"}:
        raise ValueError("outcome_source must be 'sandbox_only' or 'synthetic_baseline_and_sandbox'")

    as_of_dt = _parse_iso_date(as_of_date) or datetime.strptime(DEFAULT_AS_OF_DATE, "%Y-%m-%d")
    win_start_dt = _parse_iso_date(window_start)
    win_end_dt = _parse_iso_date(window_end)

    assign_df = _get_experiment_assignment_df()
    if dealership_id is not None:
        assign_df = assign_df[assign_df["dealership_id"] == int(dealership_id)].copy()

    if assign_df.empty:
        raise ValueError(f"No experiment population found for dealership_id={dealership_id}")

    # Build lookup by customer_id
    assign_by_cid: Dict[int, Dict[str, Any]] = {}
    for _, r in assign_df.iterrows():
        cid = int(r["customer_id"])
        due_dt = _parse_iso_date(str(r["due_date"]))
        obs_dt = _parse_iso_date(str(r["observation_date"]))
        # Maturity check: customer is mature if due_date + maturity_days <= as_of_date (and baseline is_mature == 1)
        mature_by_date = True
        if due_dt is not None:
            mature_by_date = (due_dt + timedelta(days=int(maturity_days))) <= as_of_dt
        is_mature_customer = bool(int(r["is_mature"]) == 1 and mature_by_date)
        assign_by_cid[cid] = {
            "customer_id": cid,
            "vehicle_id": int(r["vehicle_id"]),
            "dealership_id": int(r["dealership_id"]),
            "dealership_name": str(r["dealership_name"]),
            "observation_date": str(r["observation_date"]),
            "obs_dt": obs_dt,
            "due_date": str(r["due_date"]),
            "arm": str(r["arm"]),
            "is_mature": is_mature_customer,
            "segment": str(r["segment"]),
            "opted_out": bool(int(r["opted_out"]) == 1),
            "sms_consent": bool(int(r["sms_consent"]) == 1),
            "email_consent": bool(int(r["email_consent"]) == 1),
            "call_consent": bool(int(r["call_consent"]) == 1),
        }

    vehicle_owners = _load_vehicle_owner_map()
    sb_data = _load_sandbox_outcomes_and_stats(sandbox_db_path)

    raw_outcomes: List[Dict[str, Any]] = list(sb_data["outcomes"])
    if outcome_source == "synthetic_baseline_and_sandbox":
        raw_outcomes.extend(_load_baseline_completed_ros())

    # Match, filter, and deduplicate outcomes
    unmatched_count = 0
    pre_assignment_excluded = 0
    outside_window_excluded = 0
    duplicate_excluded = 0
    immature_outcome_excluded = 0

    matched_stage_counts = {"booked": 0, "attended": 0, "completed": 0, "opted_out": 0}
    matched_cids_any_outcome: set[int] = set()
    completed_by_pair: Dict[Tuple[int, int], Dict[str, Any]] = {}
    sandbox_opt_out_cids: set[int] = set()

    for out in raw_outcomes:
        cid = int(out["customer_id"])
        vid = int(out["vehicle_id"])
        out_dt = _parse_iso_date(out["outcome_date"])
        cust = assign_by_cid.get(cid)

        # If dealership filter is active and outcome belongs to another dealership's customer,
        # or if vehicle doesn't belong to customer -> unmatched (unless dealership filter simply scopes cohort)
        owner = vehicle_owners.get(vid)
        if cust is None:
            # Check if customer exists globally; if not or vehicle mismatch, it's unmatched
            global_store = get_customer_store()
            if cid not in global_store.by_cid or owner != cid:
                unmatched_count += 1
            continue

        if owner != cid or int(out["dealership_id"]) != int(cust["dealership_id"]):
            unmatched_count += 1
            continue

        if out_dt is None:
            unmatched_count += 1
            continue

        # Exclude outcomes occurring before assignment (observation_date)
        if cust["obs_dt"] is not None and out_dt < cust["obs_dt"]:
            pre_assignment_excluded += 1
            continue

        # Respect explicit observation window filters
        if win_start_dt is not None and out_dt < win_start_dt:
            outside_window_excluded += 1
            continue
        if win_end_dt is not None and out_dt > win_end_dt:
            outside_window_excluded += 1
            continue

        # Do not count outcomes beyond as_of_date as mature
        if out_dt > as_of_dt:
            immature_outcome_excluded += 1
            continue

        st = out["outcome_status"]
        matched_cids_any_outcome.add(cid)
        if st in matched_stage_counts:
            matched_stage_counts[st] += 1

        if st == "opted_out" and out["source"] == "sandbox_upload":
            sandbox_opt_out_cids.add(cid)

        # Only 'completed' counts as completion; deduplicate by (customer_id, vehicle_id)
        if st == "completed":
            pair = (cid, vid)
            if pair in completed_by_pair:
                duplicate_excluded += 1
            else:
                completed_by_pair[pair] = out

    # Compute arm populations and mature denominators
    total_eligible = len(assign_by_cid)
    policy_cids = {cid for cid, c in assign_by_cid.items() if c["arm"] == "policy"}
    holdout_cids = {cid for cid, c in assign_by_cid.items() if c["arm"] == "holdout"}

    mature_policy_cids = {cid for cid in policy_cids if assign_by_cid[cid]["is_mature"]}
    mature_holdout_cids = {cid for cid in holdout_cids if assign_by_cid[cid]["is_mature"]}
    immature_customers_count = total_eligible - len(mature_policy_cids) - len(mature_holdout_cids)

    completed_cids = {cid for (cid, _vid) in completed_by_pair.keys()}
    completed_policy_cids = completed_cids & mature_policy_cids
    completed_holdout_cids = completed_cids & mature_holdout_cids

    n_policy = len(policy_cids)
    n_holdout = len(holdout_cids)
    n_mature_policy = len(mature_policy_cids)
    n_mature_holdout = len(mature_holdout_cids)
    n_comp_policy = len(completed_policy_cids)
    n_comp_holdout = len(completed_holdout_cids)

    has_any_matched_outcomes = len(matched_cids_any_outcome) > 0
    matched_mature_policy_cids = matched_cids_any_outcome & mature_policy_cids
    matched_mature_holdout_cids = matched_cids_any_outcome & mature_holdout_cids
    sufficient_data = (
        has_any_matched_outcomes
        and n_mature_policy >= MIN_MATURE_POLICY_FOR_COMPARISON
        and n_mature_holdout >= MIN_MATURE_HOLDOUT_FOR_COMPARISON
        and len(matched_mature_policy_cids) >= MIN_MATURE_POLICY_FOR_COMPARISON
        and len(matched_mature_holdout_cids) >= MIN_MATURE_HOLDOUT_FOR_COMPARISON
    )

    # Rates are only meaningful when outcomes exist and denominators > 0
    if has_any_matched_outcomes and n_mature_policy > 0 and n_mature_holdout > 0:
        policy_rate = n_comp_policy / n_mature_policy
        holdout_rate = n_comp_holdout / n_mature_holdout
        abs_diff = policy_rate - holdout_rate
        policy_rate_pct: Optional[float] = round(100.0 * policy_rate, 2)
        holdout_rate_pct: Optional[float] = round(100.0 * holdout_rate, 2)
        abs_diff_pp: Optional[float] = round(100.0 * abs_diff, 2)
        rel_diff_pct: Optional[float] = (
            round(100.0 * (abs_diff / holdout_rate), 2) if holdout_rate > 0 else None
        )
        inc_completions: Optional[float] = round(abs_diff * n_mature_policy, 1)
    else:
        policy_rate_pct = None
        holdout_rate_pct = None
        abs_diff_pp = None
        rel_diff_pct = None
        inc_completions = None

    # Exploratory two-proportion z-test ONLY when sufficient_data is True and rates are non-degenerate
    stat_note = "Insufficient data for a reliable comparison"
    p_value: Optional[float] = None
    if sufficient_data and n_comp_policy > 0 and n_comp_holdout > 0:
        p1 = n_comp_policy / n_mature_policy
        p0 = n_comp_holdout / n_mature_holdout
        p_pool = (n_comp_policy + n_comp_holdout) / (n_mature_policy + n_mature_holdout)
        se = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n_mature_policy + 1.0 / n_mature_holdout))
        if se > 0:
            z = (p1 - p0) / se
            p_value = round(2.0 * (1.0 - NormalDist().cdf(abs(z))), 4)
            stat_note = (
                f"Exploratory synthetic two-proportion z-test (p={p_value:.4f}; "
                "demonstration only, not proof of causal impact)"
            )
    elif not has_any_matched_outcomes:
        stat_note = "No matched outcomes available in the selected source/window — Insufficient data for a reliable comparison"

    # Weekly dealership breakdown (only for dated completed outcomes)
    weekly_buckets: Dict[Tuple[str, int, str], Dict[str, Any]] = {}
    for (cid, _vid), out in completed_by_pair.items():
        cust = assign_by_cid[cid]
        dt = _parse_iso_date(out["outcome_date"])
        if dt is None:
            continue
        iso_yr, iso_wk, _ = dt.isocalendar()
        week_label = f"{iso_yr}-W{iso_wk:02d}"
        key = (week_label, cust["dealership_id"], cust["dealership_name"])
        if key not in weekly_buckets:
            weekly_buckets[key] = {
                "week": week_label,
                "dealership_id": cust["dealership_id"],
                "dealership_name": cust["dealership_name"],
                "policy_customers": 0,
                "holdout_customers": 0,
                "policy_completions": 0,
                "holdout_completions": 0,
            }
        if cust["arm"] == "policy":
            weekly_buckets[key]["policy_completions"] += 1
        else:
            weekly_buckets[key]["holdout_completions"] += 1

    # Attach dealership mature cohort denominators to each weekly row
    dealer_denoms: Dict[int, Tuple[int, int]] = {}
    for cid, cust in assign_by_cid.items():
        if not cust["is_mature"]:
            continue
        did = cust["dealership_id"]
        p_cnt, h_cnt = dealer_denoms.get(did, (0, 0))
        if cust["arm"] == "policy":
            p_cnt += 1
        else:
            h_cnt += 1
        dealer_denoms[did] = (p_cnt, h_cnt)

    weekly_rows: List[Dict[str, Any]] = []
    for key in sorted(weekly_buckets.keys()):
        b = weekly_buckets[key]
        p_den, h_den = dealer_denoms.get(b["dealership_id"], (0, 0))
        b["policy_customers"] = p_den
        b["holdout_customers"] = h_den
        p_rt = round(100.0 * b["policy_completions"] / p_den, 2) if p_den > 0 else None
        h_rt = round(100.0 * b["holdout_completions"] / h_den, 2) if h_den > 0 else None
        diff_pp = round(p_rt - h_rt, 2) if (p_rt is not None and h_rt is not None) else None
        cov_pct = round(100.0 * (b["policy_completions"] + b["holdout_completions"]) / max(1, p_den + h_den), 2)
        weekly_rows.append({
            **b,
            "policy_completion_rate_pct": p_rt,
            "holdout_completion_rate_pct": h_rt,
            "difference_pp": diff_pp,
            "data_coverage_pct": cov_pct,
        })

    # Net contribution: never invent costs/margins or claim historical ROs as policy-attributed incremental contribution.
    linked_invoices = [float(o["net_paid"]) for o in completed_by_pair.values() if o.get("net_paid") is not None]
    if outcome_source == "synthetic_baseline_and_sandbox" and len(linked_invoices) > 0:
        policy_paid = sum(
            float(o["net_paid"])
            for (cid, _), o in completed_by_pair.items()
            if o.get("net_paid") is not None and assign_by_cid[cid]["arm"] == "policy"
        )
        holdout_paid = sum(
            float(o["net_paid"])
            for (cid, _), o in completed_by_pair.items()
            if o.get("net_paid") is not None and assign_by_cid[cid]["arm"] == "holdout"
        )
        net_contribution = {
            "available": False,
            "attribution_defensible": False,
            "label": "Net contribution: Not measured",
            "descriptive_invoice_context": {
                "available": True,
                "total_linked_invoice_value": round(policy_paid + holdout_paid, 2),
                "policy_descriptive_invoice_total": round(policy_paid, 2),
                "holdout_descriptive_invoice_total": round(holdout_paid, 2),
                "linked_completed_ros_count": len(linked_invoices),
                "note": "Descriptive synthetic invoice context only (historical ROs; not policy-attributed incremental contribution).",
            },
            "policy_linked_invoice_total": round(policy_paid, 2),
            "holdout_linked_invoice_total": round(holdout_paid, 2),
            "linked_completed_ros_count": len(linked_invoices),
            "revenue_source": "payments_invoices.total_paid joined to deduplicated completed repair_orders (is_invoice_erroneous = 0)",
            "cost_assumptions": "Not computed — no live contact cost or margin ledger connected; never inventing costs or margins.",
            "deduplication_logic": "At most one completed RO per (customer_id, vehicle_id) within window.",
            "attribution_window": f"On/after customer observation_date through {as_of_date}",
            "value_type": "Descriptive synthetic invoice context only (not incremental net contribution)",
        }
    else:
        net_contribution = {
            "available": False,
            "attribution_defensible": False,
            "label": "Net contribution: Not measured",
            "descriptive_invoice_context": {
                "available": False,
                "total_linked_invoice_value": None,
                "policy_descriptive_invoice_total": None,
                "holdout_descriptive_invoice_total": None,
                "linked_completed_ros_count": 0,
                "note": "Unavailable in sandbox CSV outcomes (no invoice or transaction amounts uploaded).",
            },
            "policy_linked_invoice_total": None,
            "holdout_linked_invoice_total": None,
            "linked_completed_ros_count": 0,
            "revenue_source": "Unavailable in sandbox CSV outcomes (no invoice or transaction amounts uploaded).",
            "cost_assumptions": "Not computed — avoiding invented monetary figures.",
            "deduplication_logic": "At most one completed outcome per (customer_id, vehicle_id).",
            "attribution_window": f"On/after customer observation_date through {as_of_date}",
            "value_type": "Not measured",
        }

    # Guardrail metrics: strictly isolate sandbox_only opt-outs from global baseline opt-outs
    baseline_opt_outs = sum(1 for c in assign_by_cid.values() if c["opted_out"])
    baseline_opt_rate = round(100.0 * baseline_opt_outs / max(1, total_eligible), 2)
    sandbox_opt_count = len(sandbox_opt_out_cids)
    combined_opt_outs = len({cid for cid, c in assign_by_cid.items() if c["opted_out"]} | sandbox_opt_out_cids)

    if outcome_source == "sandbox_only":
        reported_opt_count: Optional[int] = sandbox_opt_count if has_any_matched_outcomes else None
        reported_opt_denom = len(matched_cids_any_outcome)
        reported_opt_rate: Optional[float] = (
            round(100.0 * sandbox_opt_count / reported_opt_denom, 2) if reported_opt_denom > 0 else None
        )
        reported_opt_status = "observed" if has_any_matched_outcomes else "no_available_data"
        opt_out_source_label = "Sandbox-uploaded outcomes only (denominator: matched sandbox customers)"
    else:
        reported_opt_count = combined_opt_outs
        reported_opt_denom = total_eligible
        reported_opt_rate = round(100.0 * combined_opt_outs / max(1, total_eligible), 2)
        reported_opt_status = "observed"
        opt_out_source_label = "Combined: Baseline synthetic cohort + Sandbox-uploaded opt-outs (denominator: eligible cohort)"

    sleeping_dog_attempts = sum(
        1 for o in sb_data["outcomes"]
        if o["customer_id"] in assign_by_cid
        and assign_by_cid[o["customer_id"]]["segment"] == "Sleeping Dogs"
        and o["outcome_status"] != "opted_out"
    )
    missing_consent_attempts = sum(
        1 for o in sb_data["outcomes"]
        if o["customer_id"] in assign_by_cid
        and o["outcome_status"] != "opted_out"
        and (
            (o["channel"] == "sms" and not assign_by_cid[o["customer_id"]]["sms_consent"])
            or (o["channel"] == "email" and not assign_by_cid[o["customer_id"]]["email_consent"])
            or (o["channel"] == "call" and not assign_by_cid[o["customer_id"]]["call_consent"])
        )
    )

    # Check daily advisor call-cap violations across Contacted (Simulated) worklist items
    advisor_cap_violations = 0
    if sb_data["contacted_cids"]:
        store = get_customer_store()
        cap_counts: Dict[Tuple[int, str], int] = defaultdict(int)
        for cid in sb_data["contacted_cids"]:
            idx = store.by_cid.get(cid)
            if idx is None:
                continue
            r = store.df.iloc[idx]
            if str(r["recommended_action"]) == "advisor_call":
                cap_counts[(int(r["dealership_id"]), str(r["observation_date"]))] += 1
        advisor_cap_violations = sum(1 for cnt in cap_counts.values() if cnt > ADVISOR_DAILY_CAPACITY)

    elig_violations = sleeping_dog_attempts + missing_consent_attempts + advisor_cap_violations

    warnings: List[str] = []
    if not has_any_matched_outcomes:
        warnings.append("No matched outcomes in selected source/window. Upload synthetic outcomes or switch source.")
    if not sufficient_data:
        warnings.append("Insufficient data for a reliable comparison (minimum mature sample thresholds or outcomes not met).")
    if immature_customers_count > 0:
        warnings.append(f"{immature_customers_count} customers have incomplete maturity windows and are excluded from completion denominators.")
    if sb_data["quarantine_count"] > 0:
        warnings.append(f"{sb_data['quarantine_count']} uploaded rows were quarantined and excluded from analytics.")
    if unmatched_count > 0:
        warnings.append(f"{unmatched_count} outcome rows could not be linked to an eligible experiment assignment and were excluded.")
    if elig_violations > 0:
        warnings.append(f"GUARDRAIL ALERT: {elig_violations} eligibility violation(s) detected in sandbox records.")

    has_sandbox_outcomes = len(sb_data["outcomes"]) > 0
    guardrails = {
        "opt_out_count": reported_opt_count,
        "opt_out_denominator": reported_opt_denom,
        "opt_out_rate_pct": reported_opt_rate,
        "opt_out_status": reported_opt_status,
        "opt_out_source_label": opt_out_source_label,
        "baseline_opt_out_count": baseline_opt_outs,
        "sandbox_opt_out_count": sandbox_opt_count,
        "global_baseline_safety_context": {
            "baseline_opt_out_count": baseline_opt_outs,
            "baseline_cohort_size": total_eligible,
            "baseline_opt_out_rate_pct": baseline_opt_rate,
            "label": "Global baseline safety context (pre-pilot synthetic cohort; excluded from sandbox-only totals)",
        },
        "contact_eligibility_violations": {
            "count": elig_violations,
            "status": (
                "violation_detected"
                if elig_violations > 0
                else ("zero_observed" if has_sandbox_outcomes else "no_available_data")
            ),
        },
        "sleeping_dog_attempts": {
            "count": sleeping_dog_attempts if has_sandbox_outcomes else None,
            "status": (
                "violation_detected"
                if sleeping_dog_attempts > 0
                else ("zero_observed" if has_sandbox_outcomes else "no_available_data")
            ),
        },
        "missing_consent_attempts": {
            "count": missing_consent_attempts if has_sandbox_outcomes else None,
            "status": (
                "violation_detected"
                if missing_consent_attempts > 0
                else ("zero_observed" if has_sandbox_outcomes else "no_available_data")
            ),
        },
        "advisor_cap_violations": {
            "count": advisor_cap_violations,
            "cap_per_dealership_day": ADVISOR_DAILY_CAPACITY,
            "status": "violation_detected" if advisor_cap_violations > 0 else "zero_observed",
        },
        "quarantined_outcome_count": {
            "count": sb_data["quarantine_count"],
            "breakdown": sb_data["quarantine_breakdown"],
            "status": "observed" if sb_data["batch_count"] > 0 else "no_available_data",
        },
        "unmatched_outcome_count": {
            "count": unmatched_count,
            "status": "observed" if len(raw_outcomes) > 0 else "no_available_data",
        },
        "live_complaint_rate": {
            "count": None,
            "status": "not_measured",
            "note": "No live dealership complaint feed connected in synthetic sandbox.",
        },
        "data_quality_warnings": warnings,
    }

    obs_min = str(assign_df["observation_date"].min())
    obs_max = str(assign_df["observation_date"].max())

    return {
        "banner": {"title": IMPACT_BANNER_TITLE, "body": IMPACT_BANNER_BODY},
        "filters": {
            "dealership_id": dealership_id,
            "window_start": window_start,
            "window_end": window_end,
            "as_of_date": as_of_date,
            "maturity_days": maturity_days,
            "outcome_source": outcome_source,
        },
        "population": {
            "assignment_source": f"Pilot Design deterministic 90:10 randomisation (seed={ASSIGNMENT_SEED})",
            "selection_rule": "All synthetic customers in the V2 cohort (servicepulse_v2_clean.db), stratified into 90% Policy and 10% Holdout.",
            "total_eligible_population": total_eligible,
            "policy_population": n_policy,
            "holdout_population": n_holdout,
            "mature_policy_population": n_mature_policy,
            "mature_holdout_population": n_mature_holdout,
            "assignment_ratio": f"{round(100.0 * n_policy / max(1, total_eligible), 1)}:{round(100.0 * n_holdout / max(1, total_eligible), 1)}",
            "customers_with_available_outcomes": len(matched_cids_any_outcome),
            "customers_without_mature_outcomes": immature_customers_count,
            "observation_window": f"{obs_min} to {as_of_date} (cohort obs: {obs_min}..{obs_max}, maturity: {maturity_days}d)",
        },
        "kpis": {
            "sufficient_data": sufficient_data,
            "status_message": stat_note,
            "p_value_exploratory": p_value,
            "policy_population": n_policy,
            "holdout_population": n_holdout,
            "mature_policy_population": n_mature_policy,
            "mature_holdout_population": n_mature_holdout,
            "policy_completed_count": n_comp_policy,
            "holdout_completed_count": n_comp_holdout,
            "policy_completion_rate_pct": policy_rate_pct,
            "holdout_completion_rate_pct": holdout_rate_pct,
            "observed_diff_pp": abs_diff_pp,
            "relative_diff_pct": rel_diff_pct,
            "estimated_incremental_completions": inc_completions,
            "matched_outcome_coverage_pct": round(100.0 * len(matched_cids_any_outcome) / max(1, total_eligible), 2),
            "stage_counts_matched": matched_stage_counts,
            "exclusions": {
                "pre_assignment_excluded": pre_assignment_excluded,
                "outside_window_excluded": outside_window_excluded,
                "duplicate_completed_excluded": duplicate_excluded,
                "immature_outcome_excluded": immature_outcome_excluded,
                "unmatched_excluded": unmatched_count,
                "quarantined_excluded": sb_data["quarantine_count"],
            },
        },
        "net_contribution": net_contribution,
        "weekly": weekly_rows,
        "guardrails": guardrails,
    }


def get_impact_summary(**kwargs: Any) -> Dict[str, Any]:
    res = _compute_impact_core(**kwargs)
    return {
        "banner": res["banner"],
        "filters": res["filters"],
        "population": res["population"],
        "kpis": res["kpis"],
        "net_contribution": res["net_contribution"],
    }


def get_impact_weekly(**kwargs: Any) -> Dict[str, Any]:
    res = _compute_impact_core(**kwargs)
    return {
        "banner": res["banner"],
        "filters": res["filters"],
        "sufficient_data": res["kpis"]["sufficient_data"],
        "weekly": res["weekly"],
    }


def get_impact_guardrails(**kwargs: Any) -> Dict[str, Any]:
    res = _compute_impact_core(**kwargs)
    return {
        "banner": res["banner"],
        "filters": res["filters"],
        "guardrails": res["guardrails"],
    }


def get_impact_methodology(outcome_source: str = "sandbox_only") -> Dict[str, Any]:
    src_label = (
        "Sandbox-uploaded CSV outcomes (pilot_sandbox.db)"
        if outcome_source == "sandbox_only"
        else "Combined: Synthetic baseline completed repair_orders (servicepulse_v2_clean.db) + Sandbox-uploaded CSV outcomes (pilot_sandbox.db)"
    )
    items = [
        {
            "kpi_name": "Policy & Holdout Population",
            "data_source": "Deterministic 90:10 assignment (Pilot Design, seed=42) over customers table",
            "calculation": "Count of customers assigned to Policy (90%) and Holdout (10%), filtered by optional dealership_id.",
            "time_window": "Cohort observation dates 2024-10-29 to 2025-06-17",
            "population": "25,000 synthetic customers (or dealership subset)",
            "exclusions": "Immature customers (due_date + maturity_days > as_of_date) excluded from rate denominators.",
            "source_type": "synthetic_baseline",
        },
        {
            "kpi_name": "Policy & Holdout Completion Rates",
            "data_source": src_label,
            "calculation": "Completed customers in arm / Mature customers in arm",
            "time_window": "On or after customer observation_date through as_of_date",
            "population": "Mature Policy and Mature Holdout customers",
            "exclusions": "booked/attended/opted_out not counted as completed; pre-assignment, duplicate (customer_id, vehicle_id), unmatched, and quarantined rows excluded.",
            "source_type": "sandbox_uploaded" if outcome_source == "sandbox_only" else "combined",
        },
        {
            "kpi_name": "Observed Synthetic Completion-Rate Difference & Incremental Completions",
            "data_source": src_label,
            "calculation": "Abs diff = Policy rate - Holdout rate; Incremental = Abs diff * Mature policy population",
            "time_window": "Same as completion rates",
            "population": "Mature Policy vs Mature Holdout",
            "exclusions": "Marked 'Insufficient data' if mature policy < 30, mature holdout < 10, or 0 matched outcomes.",
            "source_type": "sandbox_uploaded" if outcome_source == "sandbox_only" else "combined",
        },
        {
            "kpi_name": "Estimated Net Contribution",
            "data_source": "payments_invoices.total_paid (when synthetic baseline ROs included); Unavailable in sandbox CSV mode",
            "calculation": "Sum of non-erroneous total_paid for deduplicated completed ROs; otherwise 'Not measured'",
            "time_window": "Same as completion rates",
            "population": "Matched completed ROs with valid non-erroneous invoices",
            "exclusions": "is_invoice_erroneous = 1 excluded; never uses churn_prob or predicted wallet share as revenue.",
            "source_type": "synthetic_baseline" if outcome_source == "synthetic_baseline_and_sandbox" else "sandbox_uploaded",
        },
        {
            "kpi_name": "Guardrail Metrics (Opt-Outs, Sleeping Dogs, Consent, Call Cap, Quarantine)",
            "data_source": "servicepulse_v2_clean.db + pilot_sandbox.db (pilot_outcomes, pilot_outcome_quarantine, pilot_worklist_state)",
            "calculation": "Exact counts and rates per guardrail; distinguishes zero_observed, violation_detected, not_measured, and no_available_data.",
            "time_window": "Cumulative sandbox + baseline state",
            "population": "All cohort customers and sandbox records",
            "exclusions": "Never displays unmeasured metrics (e.g. live complaint feed) as 0.",
            "source_type": "combined",
        },
    ]
    return {
        "banner": {"title": IMPACT_BANNER_TITLE, "body": IMPACT_BANNER_BODY},
        "outcome_source": outcome_source,
        "matching_rules": [
            "Match outcomes to experiment assignments using (customer_id, vehicle_id) ownership verified against vehicles table.",
            "Count only outcome_status == 'completed' (or repair_orders.status == 'completed' in combined mode) as completions; booked and attended do NOT count as completed.",
            "Deduplicate completed events per (customer_id, vehicle_id) so one customer/vehicle is never counted twice.",
            "Exclude outcomes dated before the customer's observation_date (pre-assignment).",
            "Exclude immature customers (due_date + maturity_days > as_of_date) from completion denominators rather than treating missing outcomes as failures.",
            "Exclude unmatched and quarantined records from comparisons and report their counts explicitly.",
        ],
        "items": items,
    }
