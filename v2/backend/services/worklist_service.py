"""Additive CSV worklist export for Win-Back Recommendations.

Strictly preserves all Sleeping Dog, opt-out, channel-consent, eligibility,
and 20-call/day advisor capacity guardrails without modifying existing endpoints.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from collections import defaultdict
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from v2.backend.config import ADVISOR_DAILY_CAPACITY, DB_PATH
from v2.backend.services.customer_service import (
    CATEGORY_DUE_INTERVALS,
    CATEGORY_LABELS,
    get_customer_store,
)
from v2.backend.services.frequency_cap_service import (
    get_effective_action_with_frequency_cap,
    get_frequency_cap_settings,
    load_recent_channel_contacts,
)
from v2.backend.services.model_service import evaluate_customer_actions
from v2.config import ACTIONS, SERVICE_CATEGORIES


@lru_cache(maxsize=1)
def _load_never_offered_map() -> Dict[int, str]:
    """Compute per-customer 'Never offered' wallet-gap category labels (read-only)."""
    store = get_customer_store()
    df = store.df
    n_cust = len(df)
    cids = df["customer_id"].astype(int).to_numpy()
    veh_ids = df["vehicle_id"].astype(int).to_numpy()
    obs_dt = pd.to_datetime(df["observation_date"])
    veh_age = df["vehicle_age"].to_numpy(dtype=float)
    odo = df["odometer_imputed"].to_numpy(dtype=float)
    unknown_mask = np.isnan(veh_age) & np.isnan(odo)

    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        cat_view = pd.read_sql_query(
            """
            SELECT ro.vehicle_id, sl.category,
                   MAX(CASE WHEN sl.status = 'completed' THEN ro.event_ts END) AS last_completed_ts,
                   SUM(CASE WHEN sl.status = 'completed' THEN 1 ELSE 0 END) AS completed_count,
                   SUM(CASE WHEN sl.status = 'declined' THEN 1 ELSE 0 END) AS declined_count
            FROM service_lines sl
            JOIN repair_orders ro ON ro.ro_id = sl.ro_id
            GROUP BY ro.vehicle_id, sl.category
            """,
            conn,
        )
    finally:
        conn.close()

    never_cats_by_idx: Dict[int, List[str]] = defaultdict(list)
    for cat in SERVICE_CATEGORIES:
        mile_thresh, month_thresh = CATEGORY_DUE_INTERVALS[cat]
        sub_v = cat_view[cat_view["category"] == cat].set_index("vehicle_id")
        last_ts = sub_v["last_completed_ts"].reindex(veh_ids).to_numpy()
        comp_cnt = sub_v["completed_count"].reindex(veh_ids).fillna(0).to_numpy(dtype=int)
        decl_cnt = sub_v["declined_count"].reindex(veh_ids).fillna(0).to_numpy(dtype=int)

        last_dt = pd.to_datetime(last_ts, errors="coerce")
        days_since = (obs_dt - last_dt).dt.days.to_numpy()
        within_interval = (comp_cnt > 0) & (~np.isnan(days_since)) & (days_since <= int(round(month_thresh * 30.4375)))

        is_due = np.zeros(n_cust, dtype=bool)
        is_due |= (~np.isnan(veh_age)) & ((veh_age * 12.0) >= month_thresh)
        if mile_thresh is not None:
            is_due |= (~np.isnan(odo)) & (odo >= mile_thresh)

        completed = within_interval
        declined = (~completed) & (decl_cnt > 0)
        unknown = (~completed) & (~declined) & unknown_mask
        pot_else = (~completed) & (~declined) & (~unknown) & is_due
        never_off = (~completed) & (~declined) & (~unknown) & (~pot_else)

        label = CATEGORY_LABELS.get(cat, cat)
        for idx in np.where(never_off)[0]:
            never_cats_by_idx[int(idx)].append(label)

    out: Dict[int, str] = {}
    for idx, labels in never_cats_by_idx.items():
        out[int(cids[idx])] = f"Never offered → Manager (review tag only; no task created: {', '.join(labels)})"
    return out


def iter_eligible_worklist_rows(
    action: Optional[str] = None,
    risk_category: Optional[str] = None,
    segment: Optional[str] = None,
    max_contacts_30d: Optional[int] = None,
    min_gap_days: Optional[int] = None,
    mode: str = "uplift",
    outcomes_db_path=None,
) -> List[Dict[str, object]]:
    """Collect eligible, consent-compliant outreach rows honoring 20/day advisor capacity & frequency caps."""
    from v2.backend.services.phase_a_service import get_rule_based_recommendations_df

    sel_mode = "rule_based" if str(mode or "uplift").strip().lower() == "rule_based" else "uplift"
    act_col = "rule_action" if sel_mode == "rule_based" else "recommended_action"
    nv_col = "rule_net_value" if sel_mode == "rule_based" else "estimated_incremental_net_value"

    if sel_mode == "rule_based":
        df = get_rule_based_recommendations_df().sort_values(nv_col, ascending=False, kind="mergesort")
    else:
        store = get_customer_store()
        df = store.df.sort_values(nv_col, ascending=False, kind="mergesort")

    cap_cfg = get_frequency_cap_settings(outcomes_db_path)
    eff_max = cap_cfg["max_contacts_30d"] if max_contacts_30d is None else int(max_contacts_30d)
    eff_gap = cap_cfg["min_gap_days"] if min_gap_days is None else int(min_gap_days)
    events_map = load_recent_channel_contacts(outcomes_db_path)

    never_map = _load_never_offered_map()
    advisor_counts: Dict[Tuple[int, str], int] = defaultdict(int)

    action_filter = action.strip() if action and action.strip().lower() != "all" else None
    risk_filter = risk_category.strip().lower() if risk_category and risk_category.strip().lower() != "all" else None
    segment_filter = segment.strip().lower() if segment and segment.strip().lower() != "all" else None

    rows: List[Dict[str, object]] = []
    for _, r in df.iterrows():
        act = str(r[act_col])
        if act == "none" or act not in ACTIONS:
            continue
        seg = str(r["segment"])
        if seg == "Sleeping Dogs":
            continue

        opt_o = bool((r.get("opted_out") or 0) == 1)
        if opt_o:
            continue

        sms_c = bool((r.get("sms_consent") or 0) == 1)
        email_c = bool((r.get("email_consent") or 0) == 1)
        call_c = bool((r.get("call_consent") or 0) == 1)
        consent_channels = ", ".join([k for k, v in [("SMS", sms_c), ("Email", email_c), ("Call", call_c)] if v])
        if not consent_channels:
            continue

        p_b_map = {a: float(r[f"p_book_{a}"]) for a in ACTIONS}
        _, comps = evaluate_customer_actions(p_b_map, sms_c, email_c, call_c, opt_o, is_sleeping_dog=False)
        comp = next((c for c in comps if c["action"] == act), None)
        if comp is None or not bool(comp["eligible"]):
            continue

        eff_act, active_ch, cap_reason = get_effective_action_with_frequency_cap(
            r, events_map, max_contacts_30d=eff_max, min_gap_days=eff_gap, action_override=act
        )
        if cap_reason is not None or eff_act == "none":
            continue

        if act == "advisor_call":
            cap_key = (int(r["dealership_id"]), str(r["observation_date"]))
            if advisor_counts[cap_key] >= ADVISOR_DAILY_CAPACITY:
                continue
            advisor_counts[cap_key] += 1

        risk_cat = str(r["risk_category"])
        if action_filter and act != action_filter:
            continue
        if risk_filter and risk_cat.lower() != risk_filter:
            continue
        if segment_filter and seg.lower() != segment_filter:
            continue

        cid = int(r["customer_id"])
        vid = int(r["vehicle_id"])
        sim_nv = round(float(r[nv_col]), 2)
        eligibility_status = (
            "Eligible (Consent verified; <=20/day advisor cap; frequency cap OK)"
            if act == "advisor_call"
            else "Eligible (Consent, guardrail & frequency cap verified)"
        )
        primary_ch = active_ch.upper() if active_ch in ("sms", "call") else ("Email" if active_ch == "email" else consent_channels.split(", ")[0])
        if act == "advisor_call":
            primary_ch = "Call"

        rows.append({
            "customer_id": cid,
            "vehicle_id": vid,
            "segment": seg,
            "risk_category": risk_cat,
            "action": act,
            "due_date": str(r["due_date"])[:10],
            "consent_channels": consent_channels,
            "primary_channel": primary_ch,
            "simulated_net_value": sim_nv,
            "eligibility_status": eligibility_status,
            "never_offered_manager_review": never_map.get(cid, ""),
            "best_contact_window": str(r.get("best_contact_window", "")),
            "selection_mode": sel_mode,
        })
    return rows


def get_recommendations_worklist_csv(
    action: Optional[str] = None,
    risk_category: Optional[str] = None,
    segment: Optional[str] = None,
    max_contacts_30d: Optional[int] = None,
    min_gap_days: Optional[int] = None,
    mode: str = "uplift",
    outcomes_db_path=None,
) -> str:
    """Build RFC-4180 CSV worklist for eligible, consent-compliant contact actions only.

    Daily advisor capacity (20/day/dealership-date) and per-channel frequency caps are enforced
    across the full Net-Value-sorted queue before optional filter slicing.
    """
    rows = iter_eligible_worklist_rows(
        action=action,
        risk_category=risk_category,
        segment=segment,
        max_contacts_30d=max_contacts_30d,
        min_gap_days=min_gap_days,
        mode=mode,
        outcomes_db_path=outcomes_db_path,
    )
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "customer_id",
        "vehicle_id",
        "segment",
        "risk_category",
        "action",
        "consent_channels",
        "simulated_net_value",
        "eligibility_status",
        "never_offered_manager_review",
        "best_contact_window",
        "selection_mode",
    ])
    for row in rows:
        writer.writerow([
            row["customer_id"],
            row["vehicle_id"],
            row["segment"],
            row["risk_category"],
            row["action"],
            row["consent_channels"],
            f"{float(row['simulated_net_value']):.2f}",
            row["eligibility_status"],
            row["never_offered_manager_review"],
            row["best_contact_window"],
            row["selection_mode"],
        ])
    return buf.getvalue()
