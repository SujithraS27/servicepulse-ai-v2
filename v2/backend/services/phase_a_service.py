"""Additive Phase A analytics service: KPIs, Contact-Timing, and Signal-to-Action Playbook.

All metrics are computed strictly from existing synthetic V2 data and point-in-time features.
Never modifies model predictions, recommendation decisions, or existing API endpoints.
"""

from __future__ import annotations

from collections import defaultdict
import sqlite3
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from v2.backend.config import ADVISOR_DAILY_CAPACITY, DB_PATH
from v2.backend.services.customer_service import CATEGORY_DUE_INTERVALS, CATEGORY_LABELS, get_customer_store
from v2.backend.services.model_service import ACTION_DISPLAY_NAMES, evaluate_customer_actions
from v2.config import ACTIONS, SERVICE_CATEGORIES

SYNTHETIC_LABEL = "Synthetic data"
DEMO_ONLY_LABEL = "Demo only"
PILOT_NOT_MEASURED = "Pilot metric, not measured"
ILLUSTRATIVE_LABEL = "Synthetic data; illustrates the method"
CUSTOMER_TIMING_LABEL = "Synthetic data; illustrates the method. Not a real customer recommendation."


@lru_cache(maxsize=1)
def get_phase_a_kpis() -> Dict[str, Any]:
    """Compute Phase A KPIs 1-5 from servicepulse_v2_clean.db and customer store."""
    store = get_customer_store()
    df = store.df
    n_cust = int(len(df))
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

        # KPI 2: Declined-work conversion via exact (customer_id, vehicle_id, category) & comp_ts > dec_ts
        dec_row = conn.execute(
            """
            WITH dec AS (
                SELECT sl.line_id, v.customer_id, ro.vehicle_id, sl.category, ro.event_ts AS dec_ts
                FROM service_lines sl
                JOIN repair_orders ro ON ro.ro_id = sl.ro_id
                JOIN vehicles v ON v.vehicle_id = ro.vehicle_id
                WHERE sl.status = 'declined'
            ),
            comp AS (
                SELECT v.customer_id, ro.vehicle_id, sl.category, ro.event_ts AS comp_ts
                FROM service_lines sl
                JOIN repair_orders ro ON ro.ro_id = sl.ro_id
                JOIN vehicles v ON v.vehicle_id = ro.vehicle_id
                WHERE sl.status = 'completed'
            )
            SELECT COUNT(*) AS total_dec,
                   SUM(CASE WHEN EXISTS (
                       SELECT 1 FROM comp c
                       WHERE c.customer_id = d.customer_id
                         AND c.vehicle_id = d.vehicle_id
                         AND c.category = d.category
                         AND julianday(c.comp_ts) > julianday(d.dec_ts)
                         AND julianday(c.comp_ts) - julianday(d.dec_ts) <= 180
                   ) THEN 1 ELSE 0 END) AS conv_180d,
                   SUM(CASE WHEN EXISTS (
                       SELECT 1 FROM comp c
                       WHERE c.customer_id = d.customer_id
                         AND c.vehicle_id = d.vehicle_id
                         AND c.category = d.category
                         AND julianday(c.comp_ts) > julianday(d.dec_ts)
                         AND julianday(c.comp_ts) - julianday(d.dec_ts) <= 365
                   ) THEN 1 ELSE 0 END) AS conv_365d
            FROM dec d
            """
        ).fetchone()

        # KPI 3 & 4: Latest contact preference per customer (deduplicated by latest event_ts, pref_event_id)
        pref_df = pd.read_sql_query(
            """
            SELECT p.customer_id, p.sms_consent, p.email_consent, p.call_consent, p.opted_out
            FROM contact_preference_events p
            INNER JOIN (
                SELECT customer_id, MAX(event_ts || '|' || printf('%010d', pref_event_id)) AS max_key
                FROM contact_preference_events
                GROUP BY customer_id
            ) latest
              ON p.customer_id = latest.customer_id
             AND (p.event_ts || '|' || printf('%010d', p.pref_event_id)) = latest.max_key
            """,
            conn,
        )
        opt_cust_count = int(
            conn.execute("SELECT COUNT(DISTINCT customer_id) FROM contact_preference_events WHERE opted_out = 1").fetchone()[0]
        )
    finally:
        conn.close()

    # KPI 1: Wallet share per vehicle = Categories completed with us / Categories due
    comp_cats_per_veh = np.zeros(n_cust, dtype=int)
    due_cats_per_veh = np.zeros(n_cust, dtype=int)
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

        cat_completed = within_interval
        cat_due = cat_completed | (decl_cnt > 0) | ((~unknown_mask) & is_due)
        comp_cats_per_veh += cat_completed.astype(int)
        due_cats_per_veh += cat_due.astype(int)

    valid_due_mask = due_cats_per_veh > 0
    n_veh_with_due = int(valid_due_mask.sum())
    mean_wallet_share = float(np.mean(comp_cats_per_veh[valid_due_mask] / due_cats_per_veh[valid_due_mask])) if n_veh_with_due > 0 else 0.0
    total_completed_cat_instances = int(comp_cats_per_veh[valid_due_mask].sum())
    total_due_cat_instances = int(due_cats_per_veh[valid_due_mask].sum())

    # KPI 2 stats
    total_dec = int(dec_row[0] or 0)
    conv_180d = int(dec_row[1] or 0)
    conv_365d = int(dec_row[2] or 0)

    # KPI 3 stats
    n_pref_cust = int(len(pref_df))
    channels = []
    for ch_key, col in [("SMS", "sms_consent"), ("Email", "email_consent"), ("Call", "call_consent")]:
        s = pref_df[col]
        granted = int((s == 1).sum())
        denied = int((s == 0).sum())
        unknown = int(s.isna().sum()) + max(0, n_cust - n_pref_cust)
        channels.append({
            "channel": ch_key,
            "granted": granted,
            "denied": denied,
            "unknown": unknown,
            "denominator": n_cust,
            "granted_pct": round(100.0 * granted / max(1, n_cust), 2),
        })

    return {
        "label": SYNTHETIC_LABEL,
        "wallet_share": {
            "label": SYNTHETIC_LABEL,
            "mean_wallet_share_pct": round(100.0 * mean_wallet_share, 2),
            "aggregate_ratio_pct": round(100.0 * total_completed_cat_instances / max(1, total_due_cat_instances), 2),
            "numerator_completed_categories": total_completed_cat_instances,
            "denominator_due_categories": total_due_cat_instances,
            "vehicles_with_due_categories": n_veh_with_due,
            "vehicles_with_zero_or_unknown_due": int(n_cust - n_veh_with_due),
            "definition": "Categories completed with dealership within category interval / Categories due (deduplicated per vehicle_id and category; vehicles with 0 due categories excluded from ratio denominator).",
        },
        "declined_work_conversion": {
            "label": SYNTHETIC_LABEL,
            "total_declined_lines": total_dec,
            "converted_180d": conv_180d,
            "conversion_rate_180d_pct": round(100.0 * conv_180d / max(1, total_dec), 2),
            "converted_365d": conv_365d,
            "conversion_rate_365d_pct": round(100.0 * conv_365d / max(1, total_dec), 2),
            "definition": "Proportion of declined service lines subsequently completed on the exact same (customer_id, vehicle_id, category) within 180d / 365d after dec_ts.",
        },
        "consent_coverage": {
            "label": SYNTHETIC_LABEL,
            "denominator_customers": n_cust,
            "channels": channels,
            "definition": "Latest deduplicated contact_preference_events per customer; missing/NULL values are reported as Unknown and never treated as Granted.",
        },
        "opt_out_rate": {
            "label": SYNTHETIC_LABEL,
            "opted_out_customers": opt_cust_count,
            "denominator_customers": n_cust,
            "opt_out_rate_pct": round(100.0 * opt_cust_count / max(1, n_cust), 2),
            "per_channel_breakdown": PILOT_NOT_MEASURED,
            "definition": "Distinct customers with opted_out = 1 in contact_preference_events divided by 25,000 customers. Per-channel opt-out breakdown is not recorded separately in synthetic schema.",
        },
        "satisfaction_and_complaints": {
            "status": PILOT_NOT_MEASURED,
            "csat": PILOT_NOT_MEASURED,
            "complaint_rate": PILOT_NOT_MEASURED,
        },
    }


@lru_cache(maxsize=4)
def _compute_timing_base_for_db(db_path_str: str) -> Dict[str, Any]:
    """Compute population-level days-to-due buckets and segment lag summaries.

    The standalone <20 MB submission database (`servicepulse_v2_clean.db`) intentionally
    excludes `target_windows` and `reminders` tables to stay self-contained under the size cap.
    When either table is absent, population timing buckets degrade honestly to 0 observations
    marked `Pilot metric, not measured` instead of raising a database error.
    """
    db_posix = db_path_str.replace("\\", "/")
    conn = sqlite3.connect(f"file:{db_posix}?mode=ro", uri=True)
    try:
        present_tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('target_windows', 'reminders')"
            ).fetchall()
        }
        has_timing_tables = present_tables == {"target_windows", "reminders"}
        if has_timing_tables:
            dtd_df = pd.read_sql_query(
                """
                SELECT CAST(ROUND(julianday(tw.due_date) - julianday(r.event_ts)) AS INT) AS dtd,
                       tw.skip AS skip
                FROM target_windows tw
                JOIN reminders r
                  ON r.customer_id = tw.customer_id
                 AND r.vehicle_id = tw.vehicle_id
                 AND julianday(tw.due_date) - julianday(r.event_ts) BETWEEN -30 AND 90
                WHERE tw.is_mature = 1
                """,
                conn,
            )
        else:
            dtd_df = pd.DataFrame(columns=["dtd", "skip"])
    finally:
        conn.close()

    bucket_defs = [
        (">30 days before due", lambda s: s > 30),
        ("15–30 days before due", lambda s: (s >= 15) & (s <= 30)),
        ("8–14 days before due", lambda s: (s >= 8) & (s <= 14)),
        ("1–7 days before due", lambda s: (s >= 1) & (s <= 7)),
        ("Due date or overdue", lambda s: s <= 0),
    ]
    buckets = []
    for label, cond_fn in bucket_defs:
        sub = dtd_df[cond_fn(dtd_df["dtd"])] if len(dtd_df) > 0 else dtd_df
        n_rows = int(len(sub))
        buckets.append({
            "bucket": label,
            "sample_size": n_rows,
            "skip_rate_pct": round(100.0 * float(sub["skip"].mean()), 2) if n_rows > 0 else None,
            "completion_rate_pct": round(100.0 * float((1 - sub["skip"]).mean()), 2) if n_rows > 0 else None,
            "status": SYNTHETIC_LABEL if n_rows > 0 else PILOT_NOT_MEASURED,
        })

    store = get_customer_store()
    df = store.df

    # Feature-store predicted skip risk vs days_to_due (180d standard cadence - days_since_last_service) in [-30, +30]
    dtd_feat = 180.0 - df["days_since_last_service"].to_numpy(dtype=float)
    curve_defs = [
        ("-30 to -21d", -30, -21),
        ("-20 to -11d", -20, -11),
        ("-10 to -1d", -10, -1),
        ("0 to +10d", 0, 10),
        ("+11 to +20d", 11, 20),
        ("+21 to +30d", 21, 30),
    ]
    risk_curve_by_days_to_due = []
    for lbl, lo, hi in curve_defs:
        mask = (~np.isnan(dtd_feat)) & (dtd_feat >= lo) & (dtd_feat <= hi)
        cnt = int(mask.sum())
        risk_curve_by_days_to_due.append({
            "bucket": lbl,
            "sample_size": cnt,
            "predicted_skip_risk_pct": round(100.0 * float(df.loc[mask, "churn_prob"].mean()), 2) if cnt > 0 else None,
            "observed_skip_rate_pct": round(100.0 * float(df.loc[mask, "skip"].mean()), 2) if cnt > 0 else None,
            "status": SYNTHETIC_LABEL if cnt > 0 else PILOT_NOT_MEASURED,
        })

    illustrative_windows = {
        "Persuadables": "14–21 days before due (planned/illustrative; early enough for flexible slot/offer response)",
        "Sure Things": "7–14 days before due (planned/illustrative; standard service reminder)",
        "Lost Causes": "14 days before due (planned/illustrative; standard reminder when NV <= 0)",
        "Sleeping Dogs": "No contact (suppressed by guardrail)",
    }
    segment_rows = []
    for seg in ["Persuadables", "Sure Things", "Lost Causes", "Sleeping Dogs"]:
        sub = df[df["segment"] == seg]
        lag = sub["mean_response_delay_days"].dropna()
        segment_rows.append({
            "segment": seg,
            "customer_count": int(len(sub)),
            "lag_sample_size": int(len(lag)),
            "observed_mean_response_delay_days": round(float(lag.mean()), 2) if len(lag) > 0 else None,
            "illustrative_contact_window": illustrative_windows[seg],
        })

    bucket_note = (
        "Synthetic V2 simulator schedules all reminders 13–14 days before due_date (observation_date = due_date - 14d). "
        "Other days-to-due buckets have 0 observations and are marked 'Pilot metric, not measured'. Observed associations do not prove causal optimal timing."
        if has_timing_tables
        else (
            "Standalone submission DB excludes raw target_windows and reminders tables to stay under 20 MB; "
            "population days-to-due send-window optimization is a planned pilot-phase capability ('Pilot metric, not measured' here). "
            "Per-customer prior booking lag (mean_response_delay_days) remains available when recorded."
        )
    )

    return {
        "population_buckets": buckets,
        "risk_curve_by_days_to_due": risk_curve_by_days_to_due,
        "risk_curve_note": "Computed from point-in-time feature store (180d service cadence minus days_since_last_service across -30..+30 days).",
        "total_reminder_window_pairs": int(len(dtd_df)),
        "population_timing_available": bool(has_timing_tables),
        "bucket_note": bucket_note,
        "segment_windows": segment_rows,
        "segment_label": ILLUSTRATIVE_LABEL,
    }


def _compute_timing_base() -> Dict[str, Any]:
    return _compute_timing_base_for_db(str(DB_PATH))


def get_phase_a_contact_timing(customer_id: Optional[int] = None, db_path=None) -> Dict[str, Any]:
    """Return population-level days-to-due buckets, segment windows, and optional verified lag lookup."""
    base = dict(_compute_timing_base_for_db(str(db_path or DB_PATH)))
    customer_timing = None
    if customer_id is not None:
        store = get_customer_store()
        idx = store.by_cid.get(int(customer_id))
        if idx is not None:
            r = store.df.iloc[idx]
            lag_val = r.get("mean_response_delay_days")
            has_lag = lag_val is not None and not pd.isna(lag_val)
            customer_timing = {
                "customer_id": int(r["customer_id"]),
                "segment": str(r["segment"]),
                "has_verified_lag_feature": bool(has_lag),
                "mean_response_delay_days": round(float(lag_val), 2) if has_lag else None,
                "best_contact_window": str(r.get("best_contact_window", "")),
                "best_contact_date": str(r.get("best_contact_date", "")),
                "best_contact_source": str(r.get("best_contact_lag_source", "")),
                "label": CUSTOMER_TIMING_LABEL if has_lag else PILOT_NOT_MEASURED,
                "note": (
                    f"Prior mean reminder-to-booking lag is {float(lag_val):.1f} days (feature: mean_response_delay_days)."
                    if has_lag
                    else "No prior reminder-to-booking lag recorded for this customer."
                ),
            }
    base["customer_timing"] = customer_timing
    return base


SIGNAL_DEFINITIONS: List[Dict[str, str]] = [
    {
        "signal_key": "price_surprise",
        "signal_label": "Price surprise",
        "features": "completed_line_price_surprise_rate",
        "rule": "completed_line_price_surprise_rate > 0",
        "playbook_action": "advisor_call",
        "associated_action": "Manager Call (Advisor Escalation Call)",
        "deck_note": "Manager/Advisor call for prior quoted-vs-final price surprise.",
    },
    {
        "signal_key": "long_delay",
        "signal_label": "Service delay",
        "features": "ro_delay_rate, dealership_avg_delay_14d",
        "rule": "ro_delay_rate >= 0.50 or dealership_avg_delay_14d >= 0.40",
        "playbook_action": "advisor_call",
        "associated_action": "Manager Call (Advisor Escalation Call)",
        "deck_note": "Manager/Advisor call for prior RO delay or high dealership bay delay.",
    },
    {
        "signal_key": "repeat_canceller",
        "signal_label": "Repeat cancellations",
        "features": "cancellation_rate, historical_no_show_rate",
        "rule": "cancellation_rate >= 0.25 or historical_no_show_rate >= 0.25",
        "playbook_action": "proof_flex_slot",
        "associated_action": "One-Tap Rescheduling (Proof + Flexible Slot)",
        "deck_note": "One-tap / flexible-slot rescheduling for repeat cancellers/no-shows.",
    },
    {
        "signal_key": "convenience_sensitive",
        "signal_label": "Convenience-sensitive",
        "features": "reschedule_rate",
        "rule": "reschedule_rate > 0",
        "playbook_action": "proof_flex_slot",
        "associated_action": "One-Tap Rescheduling (Proof + Flexible Slot)",
        "deck_note": "Flexible slot outreach for customers with prior reschedules.",
    },
    {
        "signal_key": "price_sensitive",
        "signal_label": "Price-sensitive",
        "features": "price_sensitivity_proxy, discount_dependency_rate",
        "rule": "price_sensitivity_proxy >= 0.20 or discount_dependency_rate >= 0.50",
        "playbook_action": "discount",
        "associated_action": "Targeted Re-Offer ($25 Discount)",
        "deck_note": "Targeted $25 discount for price-sensitive/discount-dependent customers.",
    },
    {
        "signal_key": "declined_job_still_due",
        "signal_label": "Declined work still due",
        "features": "declined_job_value_total",
        "rule": "declined_job_value_total > 0",
        "playbook_action": "discount",
        "associated_action": "Re-offer with inspection photos (Roadmap — no inspection photos available; $25 Discount fallback)",
        "deck_note": "Targeted re-offer on declined lines; inspection photos not stored in synthetic V2 DB (roadmap placeholder).",
    },
    {
        "signal_key": "likely_serviced_elsewhere",
        "signal_label": "Potentially serviced elsewhere (Low confidence)",
        "features": "wallet_gap_state (6–48m intervals)",
        "rule": "Due category in 'Potentially serviced elsewhere' state (Low confidence inference)",
        "playbook_action": "proof_flex_slot",
        "associated_action": "Advisor pre-brief with proof (no accusation)",
        "deck_note": "Low-confidence inference from missing dealership history only — never state as an accusation to the customer.",
    },
]


@lru_cache(maxsize=1)
def _load_likely_elsewhere_map() -> Dict[int, str]:
    """Identify customers with due categories in 'Potentially serviced elsewhere' state (Low confidence)."""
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

    cats_by_idx: Dict[int, List[str]] = defaultdict(list)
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
        lbl = CATEGORY_LABELS.get(cat, cat)
        for idx in np.where(pot_else)[0]:
            cats_by_idx[int(idx)].append(lbl)

    return {int(cids[idx]): ", ".join(lbls) for idx, lbls in cats_by_idx.items()}


def evaluate_row_playbook_signal(
    row: pd.Series,
    likely_elsewhere_cats: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """Evaluate the highest-priority supported signal using point-in-time features only."""
    def _num(col: str) -> Optional[float]:
        v = row.get(col)
        if v is None or pd.isna(v):
            return None
        return float(v)

    ps = _num("completed_line_price_surprise_rate")
    if ps is not None and ps > 0.0:
        return {
            "signal_key": "price_surprise",
            "signal_label": "Price surprise",
            "evidence": f"completed_line_price_surprise_rate={ps:.2f}",
            "playbook_action": "advisor_call",
        }

    rd = _num("ro_delay_rate")
    dd = _num("dealership_avg_delay_14d")
    if (rd is not None and rd >= 0.50) or (dd is not None and dd >= 0.40):
        ev = []
        if rd is not None and rd >= 0.50:
            ev.append(f"ro_delay_rate={rd:.2f}")
        if dd is not None and dd >= 0.40:
            ev.append(f"dealership_avg_delay_14d={dd:.2f}")
        return {
            "signal_key": "long_delay",
            "signal_label": "Long delay",
            "evidence": ", ".join(ev),
            "playbook_action": "advisor_call",
        }

    cr = _num("cancellation_rate")
    ns = _num("historical_no_show_rate")
    if (cr is not None and cr >= 0.25) or (ns is not None and ns >= 0.25):
        ev = []
        if cr is not None and cr >= 0.25:
            ev.append(f"cancellation_rate={cr:.2f}")
        if ns is not None and ns >= 0.25:
            ev.append(f"historical_no_show_rate={ns:.2f}")
        return {
            "signal_key": "repeat_canceller",
            "signal_label": "Repeat canceller",
            "evidence": ", ".join(ev),
            "playbook_action": "proof_flex_slot",
        }

    rr = _num("reschedule_rate")
    if rr is not None and rr > 0.0:
        return {
            "signal_key": "convenience_sensitive",
            "signal_label": "Convenience-sensitive",
            "evidence": f"reschedule_rate={rr:.2f}",
            "playbook_action": "proof_flex_slot",
        }

    psp = _num("price_sensitivity_proxy")
    ddr = _num("discount_dependency_rate")
    if (psp is not None and psp >= 0.20) or (ddr is not None and ddr >= 0.50):
        ev = []
        if psp is not None and psp >= 0.20:
            ev.append(f"price_sensitivity_proxy={psp:.2f}")
        if ddr is not None and ddr >= 0.50:
            ev.append(f"discount_dependency_rate={ddr:.2f}")
        return {
            "signal_key": "price_sensitive",
            "signal_label": "Price-sensitive",
            "evidence": ", ".join(ev),
            "playbook_action": "discount",
        }

    dj = _num("declined_job_value_total")
    if dj is not None and dj > 0.0:
        return {
            "signal_key": "declined_job_still_due",
            "signal_label": "Declined job still due",
            "evidence": f"declined_job_value_total=${dj:.0f}",
            "playbook_action": "discount",
        }

    if likely_elsewhere_cats:
        return {
            "signal_key": "likely_serviced_elsewhere",
            "signal_label": "Potentially serviced elsewhere (Low confidence)",
            "evidence": f"Inference from missing dealer history: {likely_elsewhere_cats} (not an accusation)",
            "playbook_action": "proof_flex_slot",
        }

    return None


SHORT_ACTION_NAMES: Dict[str, str] = {
    "none": "No Action",
    "reminder": "Reminder",
    "proof_flex_slot": "Proof+Slot",
    "discount": "Discount",
    "advisor_call": "Call",
}


def _fmt_usd(val: float) -> str:
    return f"-${abs(val):.2f}" if val < 0 else f"${val:.2f}"


def _explain_precedence(row: pd.Series, pb_act: str) -> str:
    """Compute the true per-row decision precedence reason from existing store fields."""
    nv_act = str(row["recommended_action"])
    seg = str(row["segment"])
    opt_out = bool((row.get("opted_out") or 0) == 1)
    call_c = bool((row.get("call_consent") or 0) == 1)
    rem_slots = int(row.get("advisor_slots_at_decision", 20))

    if pb_act == nv_act:
        return "Playbook aligns with net-value engine."
    if opt_out:
        return "Retained 'No Action': customer opted out."
    if seg == "Sleeping Dogs" or nv_act == "none":
        return "Retained 'No Action': Sleeping Dog suppression."

    nv_chosen = float(row.get(f"nv_{nv_act}", row.get("estimated_incremental_net_value", 0.0)))
    nv_pb = float(row.get(f"nv_{pb_act}", 0.0))
    chosen_lbl = SHORT_ACTION_NAMES.get(nv_act, nv_act)
    pb_lbl = SHORT_ACTION_NAMES.get(pb_act, pb_act)

    if pb_act == "advisor_call":
        if not call_c:
            return f"Advisor Call blocked: no call consent (selected {chosen_lbl} {_fmt_usd(nv_chosen)})"
        if rem_slots <= 0:
            return f"Advisor Call blocked: 20/day capacity reached (selected {chosen_lbl} {_fmt_usd(nv_chosen)})"
        return f"Net value: {chosen_lbl} {_fmt_usd(nv_chosen)} vs Call {_fmt_usd(nv_pb)}"

    sms_c = bool((row.get("sms_consent") or 0) == 1)
    email_c = bool((row.get("email_consent") or 0) == 1)
    if pb_act in ("proof_flex_slot", "discount") and not (sms_c or email_c):
        return f"{pb_lbl} blocked: no SMS/Email consent (selected {chosen_lbl} {_fmt_usd(nv_chosen)})"
    if nv_act == "reminder" and nv_pb <= 0.0:
        return f"NV <= 0 fallback: {chosen_lbl} $0.00 vs {pb_lbl} {_fmt_usd(nv_pb)}"
    return f"Net value: {chosen_lbl} {_fmt_usd(nv_chosen)} vs {pb_lbl} {_fmt_usd(nv_pb)}"


@lru_cache(maxsize=1)
def _build_playbook_index() -> List[Dict[str, Any]]:
    store = get_customer_store()
    df = store.df.sort_values("estimated_incremental_net_value", ascending=False, kind="mergesort")
    elsewhere_map = _load_likely_elsewhere_map()
    rows: List[Dict[str, Any]] = []
    for _, r in df.iterrows():
        cid = int(r["customer_id"])
        sig = evaluate_row_playbook_signal(r, likely_elsewhere_cats=elsewhere_map.get(cid))
        if sig is None:
            continue
        nv_act = str(r["recommended_action"])
        pb_act = sig["playbook_action"]
        seg = str(r["segment"])
        reason = _explain_precedence(r, pb_act)

        rows.append({
            "customer_id": int(r["customer_id"]),
            "customer_name": str(r["name"] or f"Customer #{int(r['customer_id'])}"),
            "segment": seg,
            "signal_key": sig["signal_key"],
            "supporting_signal": sig["signal_label"],
            "evidence": sig["evidence"],
            "playbook_action": pb_act,
            "display_playbook_action": ACTION_DISPLAY_NAMES.get(pb_act, pb_act),
            "net_value_decision": nv_act,
            "display_net_value_decision": ACTION_DISPLAY_NAMES.get(nv_act, nv_act),
            "agrees_with_net_value": bool(pb_act == nv_act),
            "precedence_reason": reason,
        })
    return rows


def get_phase_a_playbook(
    *,
    signal: Optional[str] = None,
    page: int = 1,
    page_size: int = 15,
) -> Dict[str, Any]:
    """Return explanatory Signal-to-Action Playbook rows without overriding net-value decisions."""
    all_rows = _build_playbook_index()
    counts: Dict[str, int] = {}
    for r in all_rows:
        counts[r["signal_key"]] = counts.get(r["signal_key"], 0) + 1

    filtered = all_rows if (not signal or signal == "all") else [r for r in all_rows if r["signal_key"] == signal]
    total = len(filtered)
    start = (page - 1) * page_size
    page_rows = filtered[start : start + page_size]

    overridden_total = sum(1 for r in all_rows if not bool(r["agrees_with_net_value"]))
    overridden_share_pct = round(100.0 * overridden_total / max(1, len(all_rows)), 1)
    page_overridden_count = sum(1 for r in page_rows if not bool(r["agrees_with_net_value"]))

    return {
        "label": ILLUSTRATIVE_LABEL,
        "precedence_note": "Explanatory layer only. Consent/opt-out, Sleeping Dog suppression, 20/day advisor capacity, and the uplift net-value engine strictly govern final decisions.",
        "signal_definitions": SIGNAL_DEFINITIONS,
        "signal_counts": counts,
        "total_tagged": total,
        "total_all_tagged": len(all_rows),
        "overridden_count": overridden_total,
        "overridden_share_pct": overridden_share_pct,
        "page_overridden_count": page_overridden_count,
        "page": page,
        "page_size": page_size,
        "items": page_rows,
    }


@lru_cache(maxsize=1)
def get_playbook_signal_map() -> Dict[int, Dict[str, Any]]:
    """Map customer_id -> primary explanatory playbook signal record."""
    return {int(r["customer_id"]): r for r in _build_playbook_index()}


def evaluate_rule_based_action(
    row: Any,
    signal_info: Optional[Dict[str, Any]],
    *,
    advisor_slots_remaining: Optional[int] = None,
) -> Tuple[str, float, str]:
    """Select an illustrative deterministic signal-to-action recommendation obeying all hard guardrails.

    Hard guardrails preserved:
    1. Opted-out -> none
    2. Sleeping Dogs -> none
    3. Channel consent enforcement (call_consent for advisor_call; sms_consent/email_consent for digital offers)
    4. Advisor 20/day capacity cap overflow -> plain reminder (if digital consent) or none
    5. NV <= 0 on targeted paid/high-touch offers -> downgrade to plain reminder (if digital consent) or none
    """
    opt_o = bool((row.get("opted_out") or 0) == 1)
    if opt_o:
        return "none", 0.0, "Rule-based guardrail: customer opted out"
    seg = str(row.get("segment", ""))
    if seg == "Sleeping Dogs":
        return "none", 0.0, "Rule-based guardrail: suppressed predicted Sleeping Dog"

    sms_c = bool((row.get("sms_consent") or 0) == 1)
    email_c = bool((row.get("email_consent") or 0) == 1)
    call_c = bool((row.get("call_consent") or 0) == 1)
    has_digital = sms_c or email_c

    def _nv_for(act_name: str) -> float:
        if act_name == "none":
            return 0.0
        key = f"nv_{act_name}"
        val = row.get(key)
        if val is not None and not pd.isna(val):
            return float(val)
        p_b_map = {a: float(row[f"p_book_{a}"]) for a in ACTIONS}
        _, comps = evaluate_customer_actions(p_b_map, sms_c, email_c, call_c, opt_o, is_sleeping_dog=False)
        return float(next(c["expected_net_incremental_value"] for c in comps if c["action"] == act_name))

    pb_act = str(signal_info["playbook_action"]) if signal_info else "reminder"
    sig_label = str(signal_info["supporting_signal"]) if signal_info else "No priority signal (default Reminder)"

    def _fallback_reminder(reason_prefix: str) -> Tuple[str, float, str]:
        if has_digital:
            return "reminder", _nv_for("reminder"), f"{reason_prefix} -> Plain Reminder"
        return "none", 0.0, f"{reason_prefix} -> Blocked: no SMS/Email consent"

    # Enforce consent and capacity before evaluating NV guardrail
    if pb_act == "advisor_call":
        if not call_c:
            return _fallback_reminder(f"Rule [{sig_label}]: Call blocked (no call consent)")
        if advisor_slots_remaining is not None and advisor_slots_remaining <= 0:
            return _fallback_reminder(f"Rule [{sig_label}]: Call blocked (20/day advisor cap)")
    elif pb_act in ("proof_flex_slot", "discount", "reminder") and not has_digital:
        return "none", 0.0, f"Rule [{sig_label}]: Blocked (no SMS/Email consent)"

    sel_nv = _nv_for(pb_act)

    # Hard rule: NV <= 0 on targeted/paid offers downgrades to Plain Reminder
    if pb_act != "reminder" and sel_nv <= 0.0:
        return _fallback_reminder(
            f"Rule [{sig_label}]: {ACTION_DISPLAY_NAMES[pb_act]} NV <= $0 ({_fmt_usd(sel_nv)})"
        )

    return pb_act, sel_nv, f"Rule-based [{sig_label}] -> {ACTION_DISPLAY_NAMES[pb_act]}"


@lru_cache(maxsize=1)
def get_rule_based_recommendations_df() -> pd.DataFrame:
    """Compute cached customer-level rule-based decisions enforcing global 20/day advisor capacity."""
    store = get_customer_store()
    df = store.df.copy()
    sig_map = get_playbook_signal_map()
    cols_needed = [
        "customer_id",
        "dealership_id",
        "observation_date",
        "opted_out",
        "segment",
        "sms_consent",
        "email_consent",
        "call_consent",
        *[f"nv_{a}" for a in ACTIONS if a != "none" and f"nv_{a}" in df.columns],
    ]
    records = df[cols_needed].to_dict("records")

    pre_nvs: List[float] = []
    for rec in records:
        sig = sig_map.get(int(rec["customer_id"]))
        _, nv, _ = evaluate_rule_based_action(rec, sig)
        pre_nvs.append(nv)

    advisor_used: Dict[Tuple[int, str], int] = defaultdict(int)
    n_rows = len(records)
    final_actions = [""] * n_rows
    final_nvs = [0.0] * n_rows
    final_reasons = [""] * n_rows
    signal_keys = ["none"] * n_rows
    fallback_reminders = [False] * n_rows

    for pos in np.argsort(-np.asarray(pre_nvs, dtype=float), kind="mergesort"):
        p_idx = int(pos)
        rec = records[p_idx]
        sig = sig_map.get(int(rec["customer_id"]))
        cap_key = (int(rec["dealership_id"]), str(rec["observation_date"]))
        rem_slots = max(0, ADVISOR_DAILY_CAPACITY - advisor_used[cap_key])
        act, nv, reason = evaluate_rule_based_action(rec, sig, advisor_slots_remaining=rem_slots)
        if act == "advisor_call":
            advisor_used[cap_key] += 1
        final_actions[p_idx] = act
        final_nvs[p_idx] = nv
        final_reasons[p_idx] = reason
        if sig is not None:
            signal_keys[p_idx] = str(sig["signal_key"])
            if str(sig["playbook_action"]) != "reminder" and act == "reminder":
                fallback_reminders[p_idx] = True

    df["rule_action"] = final_actions
    df["rule_net_value"] = np.round(final_nvs, 2)
    df["rule_reason"] = final_reasons
    df["rule_signal_key"] = signal_keys
    df["rule_fallback_reminder"] = fallback_reminders
    return df
