"""Automated tests for Phase A KPIs, Contact-Timing View, and Signal-to-Action Playbook."""

from __future__ import annotations

import pandas as pd

from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.phase_a_service import (
    PILOT_NOT_MEASURED,
    evaluate_row_playbook_signal,
    get_phase_a_contact_timing,
    get_phase_a_kpis,
    get_phase_a_playbook,
)


def test_phase_a_kpis_calculations_and_pilot_labels():
    k = get_phase_a_kpis()
    ws = k["wallet_share"]
    assert ws["label"] == "Synthetic data"
    assert ws["numerator_completed_categories"] == 55881
    assert ws["denominator_due_categories"] == 141128
    assert ws["vehicles_with_due_categories"] + ws["vehicles_with_zero_or_unknown_due"] == 25000

    dc = k["declined_work_conversion"]
    assert dc["total_declined_lines"] == 5264
    assert dc["converted_180d"] == 475
    assert dc["converted_365d"] == 1051

    cc = k["consent_coverage"]
    assert cc["denominator_customers"] == 25000
    for ch in cc["channels"]:
        assert ch["granted"] + ch["denied"] + ch["unknown"] == 25000

    oo = k["opt_out_rate"]
    assert oo["opted_out_customers"] == 534
    assert oo["denominator_customers"] == 25000
    assert oo["per_channel_breakdown"] == PILOT_NOT_MEASURED

    sat = k["satisfaction_and_complaints"]
    assert sat["status"] == PILOT_NOT_MEASURED
    assert sat["csat"] == PILOT_NOT_MEASURED
    assert sat["complaint_rate"] == PILOT_NOT_MEASURED


def test_phase_a_contact_timing_buckets_determinism_and_missing_lag(tmp_path):
    t1 = get_phase_a_contact_timing(customer_id=2312)
    t2 = get_phase_a_contact_timing(customer_id=2312)
    assert t1 == t2
    assert len(t1["population_buckets"]) == 5
    by_b = {b["bucket"]: b for b in t1["population_buckets"]}
    if t1.get("population_timing_available"):
        assert by_b["8–14 days before due"]["sample_size"] > 0
    else:
        for b in t1["population_buckets"]:
            assert b["sample_size"] == 0
            assert b["status"] == PILOT_NOT_MEASURED
    assert by_b[">30 days before due"]["sample_size"] == 0
    assert by_b[">30 days before due"]["status"] == PILOT_NOT_MEASURED
    assert t1["customer_timing"]["has_verified_lag_feature"] is True

    # Also verify relational days-to-due bucketing when target_windows + reminders tables exist
    import sqlite3

    rel_db = tmp_path / "timing_rel.db"
    conn = sqlite3.connect(rel_db)
    conn.execute("CREATE TABLE target_windows (customer_id INT, vehicle_id INT, due_date TEXT, skip INT, is_mature INT)")
    conn.execute("CREATE TABLE reminders (customer_id INT, vehicle_id INT, event_ts TEXT)")
    conn.executemany(
        "INSERT INTO target_windows VALUES (?, ?, ?, ?, ?)",
        [
            (1, 10, "2025-05-20", 0, 1),  # dtd 10 -> 8-14 days
            (2, 20, "2025-05-20", 1, 1),  # dtd 3 -> 1-7 days
        ],
    )
    conn.executemany(
        "INSERT INTO reminders VALUES (?, ?, ?)",
        [(1, 10, "2025-05-10"), (2, 20, "2025-05-17")],
    )
    conn.commit()
    conn.close()
    t_rel = get_phase_a_contact_timing(customer_id=2312, db_path=rel_db)
    assert t_rel["population_timing_available"] is True
    rel_b = {b["bucket"]: b for b in t_rel["population_buckets"]}
    assert rel_b["8–14 days before due"]["sample_size"] == 1
    assert rel_b["8–14 days before due"]["skip_rate_pct"] == 0.0
    assert rel_b["1–7 days before due"]["sample_size"] == 1
    assert rel_b["1–7 days before due"]["skip_rate_pct"] == 100.0

    # Find a customer with missing mean_response_delay_days and verify Pilot metric, not measured
    store = get_customer_store()
    null_cids = store.df.loc[store.df["mean_response_delay_days"].isna(), "customer_id"]
    if len(null_cids) > 0:
        t_null = get_phase_a_contact_timing(customer_id=int(null_cids.iloc[0]))
        assert t_null["customer_timing"]["has_verified_lag_feature"] is False
        assert t_null["customer_timing"]["label"] == PILOT_NOT_MEASURED


def test_phase_a_playbook_signals_missing_values_and_precedence():
    # Missing values should never trigger a tag
    empty_row = pd.Series({
        "completed_line_price_surprise_rate": None,
        "ro_delay_rate": None,
        "dealership_avg_delay_14d": None,
        "cancellation_rate": None,
        "historical_no_show_rate": None,
        "reschedule_rate": None,
        "price_sensitivity_proxy": None,
        "discount_dependency_rate": None,
        "declined_job_value_total": None,
    })
    assert evaluate_row_playbook_signal(empty_row) is None

    # Traceable signal evidence
    ps_row = empty_row.copy()
    ps_row["completed_line_price_surprise_rate"] = 0.25
    sig = evaluate_row_playbook_signal(ps_row)
    assert sig is not None and sig["signal_key"] == "price_surprise" and "0.25" in sig["evidence"]

    # Deterministic playbook and net-value precedence over Sleeping Dogs / opt-outs
    pb1 = get_phase_a_playbook(page=1, page_size=15)
    pb2 = get_phase_a_playbook(page=1, page_size=15)
    assert pb1 == pb2
    assert set(pb1["signal_counts"].keys()) == {
        "price_surprise",
        "long_delay",
        "repeat_canceller",
        "convenience_sensitive",
        "price_sensitive",
        "declined_job_still_due",
        "likely_serviced_elsewhere",
    }

    # Verify Sleeping Dogs & opted-out customers in store retain 'none' even when playbook tags them
    store = get_customer_store()
    sd_or_opt = store.df[(store.df["segment"] == "Sleeping Dogs") | (store.df["opted_out"] == 1)]
    assert (sd_or_opt["recommended_action"] == "none").all()
