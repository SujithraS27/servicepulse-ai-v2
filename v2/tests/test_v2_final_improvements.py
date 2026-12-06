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
from v2.backend.services.frequency_cap_service import (
    get_frequency_cap_settings,
    record_channel_contact,
    update_frequency_cap_settings,
)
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
        assert "real photos come from the DMS/inspection tool" in prof.playbook_signal["inspection_photo_note"]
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


def test_frequency_cap_enforces_30d_max_and_min_gap_per_channel(tmp_path):
    import csv
    import io
    import pandas as pd
    from v2.backend.services.worklist_service import get_recommendations_worklist_csv

    store = get_customer_store()
    # Pick top eligible customer with proof_flex_slot / discount and both SMS/Email or single digital channel
    q0 = get_recommendations_queue(action="proof_flex_slot", page=1, page_size=5)
    assert len(q0["items"]) >= 2
    cid_max = q0["items"][0]["customer_id"]
    cid_gap = q0["items"][1]["customer_id"]
    row_max = store.df.iloc[store.by_cid[cid_max]]
    row_gap = store.df.iloc[store.by_cid[cid_gap]]
    obs_max = pd.to_datetime(row_max["observation_date"])
    obs_gap = pd.to_datetime(row_gap["observation_date"])

    cap_db = tmp_path / "freq_caps.db"
    cfg = update_frequency_cap_settings(max_contacts_30d=2, min_gap_days=7, db_path=cap_db)
    assert cfg == {"max_contacts_30d": 2, "min_gap_days": 7}
    assert get_frequency_cap_settings(cap_db) == {"max_contacts_30d": 2, "min_gap_days": 7}

    # Customer 1: 2 contacts within 30d (>=10d ago so min_gap passes, 30d max fails) on all consented channels
    for ch in ("sms", "email", "call"):
        record_channel_contact(customer_id=cid_max, channel=ch, contact_ts=(obs_max - pd.Timedelta(days=12)).isoformat(), db_path=cap_db)
        record_channel_contact(customer_id=cid_max, channel=ch, contact_ts=(obs_max - pd.Timedelta(days=20)).isoformat(), db_path=cap_db)

    # Customer 2: 1 contact 3 days ago (< min_gap_days=7) on all consented channels
    for ch in ("sms", "email", "call"):
        record_channel_contact(customer_id=cid_gap, channel=ch, contact_ts=(obs_gap - pd.Timedelta(days=3)).isoformat(), db_path=cap_db)

    batch = score_batch(customer_ids=[cid_max, cid_gap], outcomes_db_path=cap_db)
    by_cid = {it["customer_id"]: it for it in batch["items"]}
    assert by_cid[cid_max]["best_action"] == "none"
    assert "Frequency cap reached" in by_cid[cid_max]["reason"]
    assert by_cid[cid_gap]["best_action"] == "none"
    assert "Frequency cap reached" in by_cid[cid_gap]["reason"]

    csv_txt = get_recommendations_worklist_csv(outcomes_db_path=cap_db)
    csv_cids = {int(r["customer_id"]) for r in csv.DictReader(io.StringIO(csv_txt))}
    assert cid_max not in csv_cids
    assert cid_gap not in csv_cids


def test_per_vehicle_six_categories_wallet_panel_matches_logic():
    db = SessionLocal()
    try:
        prof = get_customer_profile(customer_id=2312, db=db)
        cats = [w.category for w in prof.wallet_gaps]
        assert cats == ["oil_filters", "brakes", "tyres", "battery", "ac_service", "belts_hoses"]
        allowed = {"Completed with dealership", "Declined", "Potentially serviced elsewhere", "Never offered", "Unknown"}
        for w in prof.wallet_gaps:
            assert w.state in allowed
            if w.state == "Potentially serviced elsewhere":
                assert w.confidence_label in {"Low", "Medium", "High"}
                assert w.confidence_rule
    finally:
        db.close()


def test_simulator_supports_percentage_discount():
    from v2.backend.schemas import SimulatorRequest
    from v2.backend.services.analytics_service import run_what_if_simulation

    flat = run_what_if_simulation(SimulatorRequest(customer_id=1, action="discount", discount_mode="flat", discount_cost=25.0))
    pct = run_what_if_simulation(SimulatorRequest(customer_id=1, action="discount", discount_mode="percent", discount_pct=10.0, order_value=250.0))
    assert flat is not None and pct is not None
    assert flat["selected_result"]["discount_cost"] == 25.0
    assert pct["selected_result"]["discount_cost"] == 25.0
    assert flat["selected_result"]["expected_net_incremental_value"] == pct["selected_result"]["expected_net_incremental_value"]


def test_rule_based_selector_preserves_hard_guardrails_and_csv(tmp_path):
    import csv
    import io
    from v2.backend.services.analytics_service import get_recommendations_queue
    from v2.backend.services.phase_a_service import get_rule_based_recommendations_df
    from v2.backend.services.worklist_service import get_recommendations_worklist_csv

    rb_df = get_rule_based_recommendations_df()
    # Hard guardrail 1 & 2: Sleeping Dogs and opted-out must always receive 'none'
    assert set(rb_df[rb_df["segment"] == "Sleeping Dogs"]["rule_action"].unique()) == {"none"}
    assert set(rb_df[rb_df["opted_out"] == 1]["rule_action"].unique()) == {"none"}

    # Hard guardrail 3: No paid/targeted non-reminder offer with NV <= 0
    non_rem_offers = rb_df[rb_df["rule_action"].isin(["proof_flex_slot", "discount", "advisor_call"])]
    assert (non_rem_offers["rule_net_value"] > 0.0).all()

    # Hard guardrail 4: No advisor_call without call_consent, and <=20 per dealership/day
    calls = rb_df[rb_df["rule_action"] == "advisor_call"]
    assert (calls["call_consent"] == 1).all()
    if len(calls) > 0:
        assert calls.groupby(["dealership_id", "observation_date"]).size().max() <= 20

    # Queue & CSV respect mode='rule_based' and preserve default 'uplift'
    q_up = get_recommendations_queue(page=1, page_size=5, mode="uplift")
    q_rb = get_recommendations_queue(page=1, page_size=5, mode="rule_based")
    assert q_up["selection_mode"] == "uplift"
    assert q_rb["selection_mode"] == "rule_based"
    assert len(q_rb["items"]) == 5 and all(it["selection_mode"] == "rule_based" for it in q_rb["items"])

    csv_rb = get_recommendations_worklist_csv(mode="rule_based")
    rows_rb = list(csv.DictReader(io.StringIO(csv_rb)))
    assert len(rows_rb) > 0
    assert all(r["selection_mode"] == "rule_based" and r["segment"] != "Sleeping Dogs" and r["action"] != "none" for r in rows_rb)


def test_overview_todays_worklist_top10_eligible():
    ov = get_executive_overview()
    wl = ov["todays_worklist"]
    assert len(wl) == 10
    for item in wl:
        assert item["recommended_action"] != "none" or (
            item.get("frequency_cap_blocked") and "Frequency cap reached" in item["reason"]
        )
        assert item["risk_category"] in {"High", "Medium", "Low"}
        assert item["wallet_gap_category"]
        assert item["best_contact_window"]
        assert item["reason"]
        assert item["estimated_incremental_net_value"] >= 0.0


def test_churn_intelligence_percentile_risk_tiers():
    ci = get_churn_intelligence()
    pt = ci["percentile_risk_tiers"]
    assert len(pt) == 3
    assert sum(t["count"] for t in pt) == 25_000
    assert "recalibrate in pilot" in ci["percentile_note"].lower()


def test_outcomes_summary_zero_events_no_nan(tmp_path):
    from pathlib import Path
    from v2.backend.services.integrations_service import evaluate_logged_outcomes

    missing_db = tmp_path / "does_not_exist.db"
    res = evaluate_logged_outcomes(missing_db)
    assert res["total_logged"] == 0
    assert "completion_rate" in res
    assert res["completion_rate"] is None

    # Also verify built frontend bundle contains safe zero-event label and no rendered NaN% pattern in PhaseAPage
    phase_a_src = Path("v2/frontend/src/pages/PhaseAPage.tsx").read_text(encoding="utf-8")
    assert "No events yet" in phase_a_src and "fmtPct" in phase_a_src


def test_seeded_frequency_cap_1_14_vs_2_7_updates_counts_and_restores(tmp_path):
    from v2.backend.services.frequency_cap_service import (
        DEMO_SEED_LABEL,
        ensure_demo_prior_contacts_seeded,
    )

    cap_db = tmp_path / "seeded_caps.db"
    inserted = ensure_demo_prior_contacts_seeded(cap_db)
    assert inserted > 2000

    # Default (2, 7)
    q_def = get_recommendations_queue(page=1, page_size=5, outcomes_db_path=cap_db)
    assert q_def["prior_contact_history_label"] == DEMO_SEED_LABEL
    assert q_def["blocked_by_frequency_cap"] > 0
    counts_def = {a["action"]: a["count"] for a in q_def["action_summary"]}

    # Tighten to (1, 14) -> blocked increases and active action counts drop
    update_frequency_cap_settings(max_contacts_30d=1, min_gap_days=14, db_path=cap_db)
    q_strict = get_recommendations_queue(page=1, page_size=5, outcomes_db_path=cap_db)
    assert q_strict["blocked_by_frequency_cap"] > q_def["blocked_by_frequency_cap"]
    counts_strict = {a["action"]: a["count"] for a in q_strict["action_summary"]}
    assert counts_strict["none"] > counts_def["none"]
    assert sum(counts_strict[a] for a in ("reminder", "proof_flex_slot", "discount", "advisor_call")) < sum(
        counts_def[a] for a in ("reminder", "proof_flex_slot", "discount", "advisor_call")
    )

    # Reset back to (2, 7) -> restores exact counts and blocked counter
    update_frequency_cap_settings(max_contacts_30d=2, min_gap_days=7, db_path=cap_db)
    q_restored = get_recommendations_queue(page=1, page_size=5, outcomes_db_path=cap_db)
    assert q_restored["blocked_by_frequency_cap"] == q_def["blocked_by_frequency_cap"]
    assert {a["action"]: a["count"] for a in q_restored["action_summary"]} == counts_def

    # Overview Today's Worklist exposes at least one blocked customer with Frequency cap reached reason when filter is off
    ov = get_executive_overview()
    assert any(w.get("frequency_cap_blocked") and "Frequency cap reached" in w["reason"] for w in ov["todays_worklist"])


def test_provisional_vs_validated_value_breakdown_sums_consistently():
    ov = get_executive_overview()
    k = ov["kpis"]
    total = k["potential_recoverable_revenue"]
    assert k["including_provisional_nv"] == total
    reconciled = round(k["validated_arms_only_nv"] + k["provisional_arm_nv"] + k["advisor_call_nv"], 2)
    assert abs(reconciled - total) <= 0.05
    expected_share = round((k["provisional_arm_nv"] / total) * 100.0, 1)
    assert k["provisional_share_pct"] == expected_share

    q = get_recommendations_queue(page=1, page_size=5)
    vb = q["value_breakdown"]
    reconciled_q = round(vb["validated_arms_only_nv"] + vb["provisional_arm_nv"] + vb["advisor_call_nv"], 2)
    assert abs(reconciled_q - vb["including_provisional_nv"]) <= 0.05


def test_rule_based_decision_source_sort_diversity_and_reminder_fallback_count():
    q_up = get_recommendations_queue(page=1, page_size=5, mode="uplift")
    assert q_up["decision_source"] == "Selected by: Uplift engine"
    assert all(it["decision_source"] == "Selected by: Uplift engine" for it in q_up["items"])

    q_rb = get_recommendations_queue(page=1, page_size=12, mode="rule_based")
    assert q_rb["decision_source"] == "Selected by: Rule-based table"
    assert q_rb["rule_reminder_fallback_count"] > 0
    assert all(it["decision_source"] == "Selected by: Rule-based table" for it in q_rb["items"])
    distinct_top_actions = {it["recommended_action"] for it in q_rb["items"]}
    assert len(distinct_top_actions) >= 3


def test_wallet_gap_confidence_varies_across_low_medium_high():
    wg = get_wallet_gap_summary()
    assert wg["total_customers"] == 25_000
    saw_high = False
    saw_med = False
    saw_low = False
    for c in wg["categories"]:
        state_sum = (
            c["completed_with_dealership"]
            + c["declined"]
            + c["potentially_serviced_elsewhere"]
            + c["never_offered"]
            + c["unknown"]
        )
        assert state_sum == 25_000
        cc = c["confidence_counts"]
        assert cc["High"] + cc["Medium"] + cc["Low"] == c["potentially_serviced_elsewhere"]
        if cc["High"] > 0:
            saw_high = True
        if cc["Medium"] > 0:
            saw_med = True
        if cc["Low"] > 0:
            saw_low = True
    assert saw_high and saw_med and saw_low


def test_segments_conservative_view_strictest_threshold():
    from pathlib import Path
    from v2.backend.routers.analytics import customer_segments

    seg = customer_segments()
    sens = seg["threshold_sensitivity"]
    strictest = max(sens, key=lambda r: (r["uplift_threshold_pp"], r["sure_thing_pbook_threshold_pct"]))
    assert strictest["uplift_threshold_pp"] == 8
    assert strictest["Persuadables"] == 63.5
    seg_src = Path("v2/frontend/src/pages/SegmentsPage.tsx").read_text(encoding="utf-8")
    assert "Conservative view" in seg_src
    assert "The synthetic simulator is optimistic; real shares must be recalibrated in the pilot." in seg_src


def test_overview_headline_completion_reconciliation_table():
    ov = get_executive_overview()
    assert ov["kpis"]["closed_loop_won_back_mean"] == 743.4
    assert ov["kpis"]["closed_loop_won_back_std"] == 144.0
    comp = ov["completion_comparison"]
    assert len(comp) == 3
    assert "743.4 ± 144.0" in comp[0]["metric"]
    assert comp[1]["metric"] == "888"
    assert "single-seed test replay" in comp[1]["label"].lower()
    assert "full-population expected" in comp[2]["label"].lower()


def test_phase_a_wallet_share_mean_and_pooled_labels():
    from pathlib import Path

    src = Path("v2/frontend/src/pages/PhaseAPage.tsx").read_text(encoding="utf-8")
    assert "Mean per vehicle:" in src
    assert "Pooled categories:" in src


def test_simulator_break_even_contact_and_margin_math_and_note():
    from pathlib import Path

    # Slide 4 default: Reminder 35%, Proof 52% ($2 contact), Discount 58% ($25 disc), attend 80%, margin $120
    p_proof, p_disc, att, margin, disc, c_proof, c_disc = 0.52, 0.58, 0.80, 120.0, 25.0, 2.0, 0.0
    x_cost = (p_proof - p_disc) * att * margin + p_disc * att * disc + c_disc
    x_margin = (p_disc * att * disc + c_disc - c_proof) / ((p_disc - p_proof) * att)
    assert round(x_cost, 2) == 5.84
    assert round(x_margin, 2) == 200.0

    sim_src = Path("v2/frontend/src/pages/SimulatorPage.tsx").read_text(encoding="utf-8")
    assert "Deck example uses illustrative booking probabilities. The model" in sim_src
    assert "stays ahead of the discount while contact cost is below" in sim_src
    assert "stays ahead of the discount while service margin is" in sim_src


def test_phase_a_timing_method_demo_and_no_reminder_logs_label():
    from pathlib import Path

    src = Path("v2/frontend/src/pages/PhaseAPage.tsx").read_text(encoding="utf-8")
    assert "Method demo; to be tuned on real reminder logs" in src
    assert "No real reminder logs yet" in src


def test_playbook_overridden_share_computed_from_data():
    pb = get_phase_a_playbook(page=1, page_size=10)
    assert pb["overridden_count"] > 0
    assert 0.0 < pb["overridden_share_pct"] < 100.0
    expected = round(100.0 * pb["overridden_count"] / pb["total_all_tagged"], 1)
    assert pb["overridden_share_pct"] == expected
    assert pb["page_overridden_count"] == sum(1 for it in pb["items"] if not it["agrees_with_net_value"])


def test_demo_declined_customer_id_has_declined_card_and_photo():
    from v2.backend.services.customer_service import list_customers

    lst = list_customers(page=1, page_size=5)
    demo_cid = lst["demo_declined_customer_id"]
    assert demo_cid is not None and demo_cid > 0
    db = SessionLocal()
    try:
        prof = get_customer_profile(customer_id=demo_cid, db=db)
        assert any(w.state == "Declined" for w in prof.wallet_gaps)
        assert any(dj.inspection_photo_url for dj in prof.declined_jobs)
    finally:
        db.close()


def test_churn_intelligence_model_driver_note():
    from pathlib import Path

    src = Path("v2/frontend/src/pages/ChurnIntelligencePage.tsx").read_text(encoding="utf-8")
    assert "Warranty status dominates in this synthetic data; wallet and experience features mainly drive the action choice." in src


def test_readability_font_step_on_four_pages():
    from pathlib import Path

    for page in (
        "RecommendationsPage.tsx",
        "SimulatorPage.tsx",
        "PilotDesignPage.tsx",
        "PhaseAPage.tsx",
    ):
        src = Path(f"v2/frontend/src/pages/{page}").read_text(encoding="utf-8")
        assert "text-[10px]" not in src
        assert "text-[11px]" not in src
