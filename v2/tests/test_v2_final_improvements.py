"""Regression tests for final submission improvements (risk bands, leakage distinction, playbook & timing guards)."""

from __future__ import annotations

from v2.backend.routers.customers import get_customer_profile
from v2.backend.database import SessionLocal
from v2.backend.services.analytics_service import (
    get_churn_intelligence,
    get_executive_overview,
    get_recommendations_queue,
    get_wallet_gap_summary,
)
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.integrations_service import (
    list_worklist_tasks,
    record_outcome_and_evaluate,
    score_batch,
)
from v2.backend.services.model_service import classify_risk
from v2.backend.services.phase_a_service import get_phase_a_contact_timing, get_phase_a_playbook
from v2.backend.services.pilot_service import get_pilot_design_summary
from v2.backend.routers.analytics import demo_inspection_photo


def test_risk_band_deck_thresholds_boundary_and_counts():
    # Exact deck boundaries without overlaps or gaps: <30%, 30%-65% inclusive, >65%
    assert classify_risk(0.0) == "Low"
    assert classify_risk(0.2999) == "Low"
    assert classify_risk(0.30) == "Medium"
    assert classify_risk(0.45) == "Medium"
    assert classify_risk(0.65) == "Medium"
    assert classify_risk(0.6501) == "High"

    store = get_customer_store()
    df = store.df
    assert int((df["risk_category"] == "Low").sum()) == int((df["churn_prob"] < 0.30).sum())
    assert int((df["risk_category"] == "Medium").sum()) == int(((df["churn_prob"] >= 0.30) & (df["churn_prob"] <= 0.65)).sum())
    assert int((df["risk_category"] == "High").sum()) == int((df["churn_prob"] > 0.65).sum())

    ci = get_churn_intelligence()
    by_tier = {t["tier"]: t for t in ci["risk_tiers"]}
    assert by_tier["High"]["threshold_label"] == ">65%"
    assert by_tier["Medium"]["threshold_label"] == "30–65%"
    assert by_tier["Low"]["threshold_label"] == "<30%"


def test_overview_180d_gap_flag_distinct_from_wallet_gap():
    ov = get_executive_overview()
    wg = get_wallet_gap_summary()
    ov_cats = {c["category"]: c for c in ov["service_category_leakage"]}
    wg_cats = {c["category"]: c for c in wg["categories"]}
    assert set(ov_cats.keys()) == set(wg_cats.keys())
    # Fixed 180-day gap flag counts differ substantially from interval-based Potentially Elsewhere on multi-year intervals
    assert ov_cats["belts_hoses"]["gap_customers"] > wg_cats["belts_hoses"]["potentially_serviced_elsewhere"]


def test_customer_profile_includes_non_overriding_playbook_signal():
    pb = get_phase_a_playbook(signal="declined_job_still_due", page=1, page_size=5)
    assert len(pb["items"]) > 0
    cid = pb["items"][0]["customer_id"]
    db = SessionLocal()
    try:
        prof = get_customer_profile(customer_id=cid, db=db)
        assert prof.playbook_signal is not None
        assert prof.playbook_signal["has_signal"] is True
        assert prof.playbook_signal["signal_key"] == "declined_job_still_due"
        assert "Roadmap" in prof.playbook_signal["associated_action"]
        assert prof.playbook_signal["precedence_reason"] is not None
        assert "Net-value engine selected" not in prof.playbook_signal["precedence_reason"]
        assert prof.playbook_signal["inspection_photo_note"] is not None
    finally:
        db.close()


def test_recommendations_queue_supports_risk_and_segment_filters():
    q = get_recommendations_queue(action="advisor_call", risk_category="High", page=1, page_size=10)
    assert q["total"] > 0
    for it in q["items"]:
        assert it["recommended_action"] == "advisor_call"
        assert it["risk_category"] == "High"
        assert it["vehicle_id"] > 0


def test_playbook_precedence_reason_reflects_actual_blocker_or_net_value():
    pb = get_phase_a_playbook(page=1, page_size=200)
    reasons = [it["precedence_reason"] for it in pb["items"]]
    assert all("Net-value engine selected" not in r for r in reasons)
    assert any(r.startswith("Advisor Call blocked:") or r.startswith("Net value:") or r.startswith("Playbook aligns") for r in reasons)

    ps = get_phase_a_playbook(signal="price_surprise", page=1, page_size=200)
    ps_reasons = [it["precedence_reason"] for it in ps["items"]]
    assert any("no call consent" in r or "20/day capacity reached" in r or r.startswith("Net value:") or r.startswith("Playbook aligns") for r in ps_reasons)


def test_pilot_design_benchmarks_include_single_dealership_mde():
    pilot = get_pilot_design_summary()
    bench = pilot["benchmarks"]
    assert bench["n_dealerships"] == 5
    assert bench["per_dealership_n"] == 5000
    assert bench["plus_3pp"]["total_n"] == 22224
    assert 6.0 <= bench["single_dealer_achievable_mde_pp"] <= 6.8


def test_overview_skip_rate_and_declined_photo_placeholder():
    ov = get_executive_overview()
    assert 0.65 <= ov["kpis"]["simulated_skip_rate"] <= 0.75

    pb = get_phase_a_playbook(signal="declined_job_still_due", page=1, page_size=5)
    cid = pb["items"][0]["customer_id"]
    db = SessionLocal()
    try:
        prof = get_customer_profile(customer_id=cid, db=db)
        assert prof.best_contact_window is not None
        assert prof.best_contact_window["recommended_send_date"]
        if prof.declined_jobs:
            url = prof.declined_jobs[0].inspection_photo_url
            assert url is not None and url.startswith("/api/v2/demo/inspection-photo/")
    finally:
        db.close()

    svg_resp = demo_inspection_photo("brakes")
    assert svg_resp.status_code == 200
    assert "DEMO PLACEHOLDER" in svg_resp.body.decode("utf-8")


def test_integrations_batch_crm_tasks_and_writable_outcomes(tmp_path):
    batch_by_ids = score_batch(customer_ids=[2312, 10])
    assert batch_by_ids["count"] == 2
    assert batch_by_ids["provider_status"] == "mocked: not connected to a provider"

    batch_due = score_batch(due_within_days=14, limit=5)
    assert batch_due["count"] > 0

    tasks = list_worklist_tasks(page=1, page_size=20)
    assert tasks["total"] > 0
    assert tasks["provider_status"] == "mocked: not connected to a provider"
    sample = tasks["items"][0]
    for key in ("task_id", "customer_id", "action", "due_date", "channel", "reason", "assigned_role"):
        assert key in sample
    assert any(it["assigned_role"] == "manager" for it in tasks["items"])

    out_db = tmp_path / "pilot_outcomes_test.db"
    r1 = record_outcome_and_evaluate(
        customer_id=2312, action="proof_flex_slot", outcome="completed", ts="2025-06-20T12:00:00Z", outcomes_db_path=out_db
    )
    r2 = record_outcome_and_evaluate(
        customer_id=10, action="reminder", outcome="no_response", ts="2025-06-21T12:00:00Z", outcomes_db_path=out_db
    )
    assert r1 is not None and r1["recorded"] is True and r1["main_db_read_only"] is True
    assert r2 is not None and r2["closed_loop_evaluation"]["total_logged"] == 2
    assert r2["closed_loop_evaluation"]["holdout_comparison"] is not None


def test_contact_timing_risk_curve_and_likely_elsewhere_playbook():
    timing = get_phase_a_contact_timing(customer_id=2312)
    curve = timing.get("risk_curve_by_days_to_due") or []
    assert len(curve) == 6
    assert all(b["sample_size"] > 0 and b["predicted_skip_risk_pct"] is not None for b in curve)
    assert timing["customer_timing"]["best_contact_window"] != ""

    pb = get_phase_a_playbook(signal="likely_serviced_elsewhere", page=1, page_size=10)
    assert pb["total_tagged"] > 0
    assert pb["items"][0]["playbook_action"] == "proof_flex_slot"
    assert "not an accusation" in pb["items"][0]["evidence"]
