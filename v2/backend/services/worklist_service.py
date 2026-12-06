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
) -> List[Dict[str, object]]:
    """Collect eligible, consent-compliant outreach rows honoring 20/day advisor capacity globally."""
    store = get_customer_store()
    df = store.df.sort_values("estimated_incremental_net_value", ascending=False, kind="mergesort")

    never_map = _load_never_offered_map()
    advisor_counts: Dict[Tuple[int, str], int] = defaultdict(int)

    action_filter = action.strip() if action and action.strip().lower() != "all" else None
    risk_filter = risk_category.strip().lower() if risk_category and risk_category.strip().lower() != "all" else None
    segment_filter = segment.strip().lower() if segment and segment.strip().lower() != "all" else None

    rows: List[Dict[str, object]] = []
    for _, r in df.iterrows():
        act = str(r["recommended_action"])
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
        sim_nv = round(float(r["estimated_incremental_net_value"]), 2)
        eligibility_status = (
            "Eligible (Consent verified; <=20/day advisor cap)"
            if act == "advisor_call"
            else "Eligible (Consent & guardrail verified)"
        )
        pref_enc = int(r.get("preferred_channel_encoded", 0) or 0)
        pref_map = {1: "SMS", 2: "Email", 3: "Call"}
        primary_ch = pref_map.get(pref_enc)
        if primary_ch not in consent_channels:
            primary_ch = consent_channels.split(", ")[0]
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
        })
    return rows


def get_recommendations_worklist_csv(
    action: Optional[str] = None,
    risk_category: Optional[str] = None,
    segment: Optional[str] = None,
) -> str:
    """Build RFC-4180 CSV worklist for eligible, consent-compliant contact actions only.

    Daily advisor capacity (20/day/dealership-date) is enforced across the full Net-Value-sorted
    queue before optional filter slicing so filtered exports never bypass capacity limits.
    """
    rows = iter_eligible_worklist_rows(action=action, risk_category=risk_category, segment=segment)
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
        ])
    return buf.getvalue()
