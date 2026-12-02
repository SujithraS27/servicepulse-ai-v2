"""Tests for Pilot Control Room â€” Checkpoint 3: Pilot Impact Analytics."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from v2.backend.config import ADVISOR_DAILY_CAPACITY, DB_PATH
from v2.backend.main import app
from v2.backend.services.pilot_impact_service import (
    _get_experiment_assignment_df,
    get_impact_guardrails,
    get_impact_methodology,
    get_impact_summary,
    get_impact_weekly,
)
from v2.backend.services.pilot_outcome_service import (
    ensure_outcome_sandbox_tables,
    get_sample_outcomes_csv,
    import_outcomes_csv,
)
from v2.backend.services.pilot_service import get_pilot_design_summary
from v2.backend.services.pilot_worklist_service import get_pilot_worklist


def _insert_sandbox_outcome(
    sb: Path,
    *,
    customer_id: int,
    vehicle_id: int,
    outcome_date: str,
    outcome_status: str,
    channel: str,
    dealership_id: int,
    dedup_key: str,
) -> None:
    ensure_outcome_sandbox_tables(sb)
    conn = sqlite3.connect(str(sb))
    try:
        conn.execute(
            """
            INSERT INTO pilot_outcomes
                (batch_id, customer_id, vehicle_id, outcome_date, outcome_status, channel, dealership_id, advisor_id, notes, dedup_key, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '', ?, '2025-07-01T00:00:00Z')
            """,
            ("TEST-BATCH", customer_id, vehicle_id, outcome_date, outcome_status, channel, dealership_id, dedup_key),
        )
        conn.commit()
    finally:
        conn.close()


def test_01_policy_and_holdout_population_counts(tmp_path: Path):
    sb = tmp_path / "sb.db"
    res = get_impact_summary(sandbox_db_path=sb)
    pop = res["population"]
    assert pop["total_eligible_population"] == 25000
    assert pop["policy_population"] == 22500
    assert pop["holdout_population"] == 2500
    assert pop["assignment_ratio"] == "90.0:10.0"


def test_02_correct_assignment_source(tmp_path: Path):
    sb = tmp_path / "sb.db"
    design = get_pilot_design_summary(seed=42)
    impact = get_impact_summary(sandbox_db_path=sb)
    assert "seed=42" in impact["population"]["assignment_source"]
    assert impact["population"]["policy_population"] == design["randomisation_preview"]["treatment_n"]
    assert impact["population"]["holdout_population"] == design["randomisation_preview"]["holdout_n"]


def test_03_to_06_rates_diff_and_incremental_completions(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    pol = df[df["arm"] == "policy"].head(40)
    hld = df[df["arm"] == "holdout"].head(15)

    for i, (_, r) in enumerate(pol.iterrows()):
        st = "completed" if i < 20 else "booked"
        _insert_sandbox_outcome(
            sb,
            customer_id=int(r["customer_id"]),
            vehicle_id=int(r["vehicle_id"]),
            outcome_date="2025-07-05",
            outcome_status=st,
            channel="sms",
            dealership_id=int(r["dealership_id"]),
            dedup_key=f"p_{i}",
        )
    for i, (_, r) in enumerate(hld.iterrows()):
        st = "completed" if i < 5 else "attended"
        _insert_sandbox_outcome(
            sb,
            customer_id=int(r["customer_id"]),
            vehicle_id=int(r["vehicle_id"]),
            outcome_date="2025-07-05",
            outcome_status=st,
            channel="email",
            dealership_id=int(r["dealership_id"]),
            dedup_key=f"h_{i}",
        )

    res = get_impact_summary(sandbox_db_path=sb)
    k = res["kpis"]
    assert k["policy_completed_count"] == 20
    assert k["holdout_completed_count"] == 5
    exp_pol_rate = round(100.0 * 20 / 22500, 2)
    exp_hld_rate = round(100.0 * 5 / 2500, 2)
    assert k["policy_completion_rate_pct"] == exp_pol_rate
    assert k["holdout_completion_rate_pct"] == exp_hld_rate
    exp_diff_pp = round(100.0 * ((20 / 22500) - (5 / 2500)), 2)
    assert k["observed_diff_pp"] == exp_diff_pp
    exp_inc = round(((20 / 22500) - (5 / 2500)) * 22500, 1)
    assert k["estimated_incremental_completions"] == exp_inc


def test_07_booked_is_not_counted_as_completed(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="booked",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="booked_only",
    )
    k = get_impact_summary(sandbox_db_path=sb)["kpis"]
    assert k["policy_completed_count"] == 0
    assert k["stage_counts_matched"]["booked"] == 1


def test_08_attended_is_not_counted_as_completed(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "holdout"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="attended",
        channel="email",
        dealership_id=int(r["dealership_id"]),
        dedup_key="attended_only",
    )
    k = get_impact_summary(sandbox_db_path=sb)["kpis"]
    assert k["holdout_completed_count"] == 0
    assert k["stage_counts_matched"]["attended"] == 1


def test_09_completed_outcomes_matched_correctly(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-06",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="comp_1",
    )
    k = get_impact_summary(sandbox_db_path=sb)["kpis"]
    assert k["policy_completed_count"] == 1
    assert k["stage_counts_matched"]["completed"] == 1


def test_10_duplicate_outcome_exclusion(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-06",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="dup_1",
    )
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-07",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="dup_2",
    )
    k = get_impact_summary(sandbox_db_path=sb)["kpis"]
    assert k["policy_completed_count"] == 1
    assert k["exclusions"]["duplicate_completed_excluded"] == 1


def test_11_pre_assignment_outcome_exclusion(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2020-01-01",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="pre_assign",
    )
    k = get_impact_summary(sandbox_db_path=sb)["kpis"]
    assert k["policy_completed_count"] == 0
    assert k["exclusions"]["pre_assignment_excluded"] == 1


def test_12_immature_outcome_handling(tmp_path: Path):
    sb = tmp_path / "sb.db"
    # Earlier as_of_date makes later due_date + 30d cohorts immature
    res = get_impact_summary(as_of_date="2025-01-15", maturity_days=30, sandbox_db_path=sb)
    pop = res["population"]
    assert pop["customers_without_mature_outcomes"] > 0
    assert pop["mature_policy_population"] < pop["policy_population"]


def test_13_observation_window_handling(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-20",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="win_test",
    )
    k = get_impact_summary(
        window_start="2025-07-01",
        window_end="2025-07-10",
        sandbox_db_path=sb,
    )["kpis"]
    assert k["policy_completed_count"] == 0
    assert k["exclusions"]["outside_window_excluded"] == 1


def test_14_unmatched_outcome_reporting(tmp_path: Path):
    sb = tmp_path / "sb.db"
    _insert_sandbox_outcome(
        sb,
        customer_id=9999999,
        vehicle_id=9999999,
        outcome_date="2025-07-05",
        outcome_status="completed",
        channel="sms",
        dealership_id=1,
        dedup_key="unmatched_1",
    )
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["unmatched_outcome_count"]["count"] == 1


def test_15_opt_out_guardrail_calculation(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["opted_out"] == 0].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="opted_out",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="opt_sb_1",
    )
    g = get_impact_guardrails(sandbox_db_path=sb, outcome_source="synthetic_baseline_and_sandbox")["guardrails"]
    assert g["sandbox_opt_out_count"] == 1
    assert g["opt_out_count"] == g["baseline_opt_out_count"] + 1


def test_16_to_18_missing_consent_sleeping_dog_and_advisor_cap_guardrails(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    sd = df[df["segment"] == "Sleeping Dogs"].iloc[0]
    no_sms = df[(df["sms_consent"] == 0) & (df["segment"] != "Sleeping Dogs")].iloc[0]

    _insert_sandbox_outcome(
        sb,
        customer_id=int(sd["customer_id"]),
        vehicle_id=int(sd["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="booked",
        channel="sms",
        dealership_id=int(sd["dealership_id"]),
        dedup_key="sd_attempt",
    )
    _insert_sandbox_outcome(
        sb,
        customer_id=int(no_sms["customer_id"]),
        vehicle_id=int(no_sms["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="booked",
        channel="sms",
        dealership_id=int(no_sms["dealership_id"]),
        dedup_key="no_sms_attempt",
    )
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["sleeping_dog_attempts"]["count"] == 1
    assert g["sleeping_dog_attempts"]["status"] == "violation_detected"
    assert g["missing_consent_attempts"]["count"] >= 1
    assert g["advisor_cap_violations"]["count"] == 0
    assert g["advisor_cap_violations"]["cap_per_dealership_day"] == ADVISOR_DAILY_CAPACITY
    assert g["advisor_cap_violations"]["status"] == "zero_observed"


def test_19_quarantine_count_reporting(tmp_path: Path):
    sb = tmp_path / "sb.db"
    import_outcomes_csv(get_sample_outcomes_csv(include_invalid=True), filename="mix.csv", sandbox_db_path=sb)
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["quarantined_outcome_count"]["count"] == 2
    assert g["quarantined_outcome_count"]["status"] == "observed"


def test_20_insufficient_data_state(tmp_path: Path):
    sb = tmp_path / "sb.db"
    res = get_impact_summary(sandbox_db_path=sb)
    k = res["kpis"]
    assert k["sufficient_data"] is False
    assert "Insufficient data" in k["status_message"]
    assert k["policy_completion_rate_pct"] is None
    assert k["holdout_completion_rate_pct"] is None


def test_21_missing_data_handling(tmp_path: Path):
    sb = tmp_path / "sb.db"
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["live_complaint_rate"]["count"] is None
    assert g["live_complaint_rate"]["status"] == "not_measured"
    assert g["quarantined_outcome_count"]["status"] == "no_available_data"


def test_22_dealership_filtering(tmp_path: Path):
    sb = tmp_path / "sb.db"
    res = get_impact_summary(dealership_id=1, sandbox_db_path=sb)
    pop = res["population"]
    assert 0 < pop["total_eligible_population"] < 25000
    assert pop["policy_population"] + pop["holdout_population"] == pop["total_eligible_population"]


def test_23_weekly_aggregation(tmp_path: Path):
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-03",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="wk_1",
    )
    wk = get_impact_weekly(sandbox_db_path=sb)
    assert len(wk["weekly"]) == 1
    assert wk["weekly"][0]["week"] == "2025-W27"
    assert wk["weekly"][0]["policy_completions"] == 1


def test_24_net_contribution_unavailable_state(tmp_path: Path):
    sb = tmp_path / "sb.db"
    nc = get_impact_summary(outcome_source="sandbox_only", sandbox_db_path=sb)["net_contribution"]
    assert nc["available"] is False
    assert nc["label"] == "Net contribution: Not measured"


def test_25_original_database_remains_unchanged(tmp_path: Path):
    sb = tmp_path / "sb.db"
    expected_sha = "4B8C3DD503BC08FEEAC9462A95ED29EDD60BAD285A6832F97519899D434D7BEF"
    get_impact_summary(outcome_source="synthetic_baseline_and_sandbox", sandbox_db_path=sb)
    actual_sha = hashlib.sha256(DB_PATH.read_bytes()).hexdigest().upper()
    assert actual_sha == expected_sha


def test_26_to_28_regressions_and_api_endpoints(tmp_path: Path, monkeypatch):
    sb = tmp_path / "sb.db"
    monkeypatch.setenv("SP_V2_PILOT_SANDBOX_DB", str(sb))
    wl = get_pilot_worklist(view_mode="eligible", page=1, page_size=5, sandbox_db_path=sb)
    assert wl["summary"]["eligible_contact_count"] == 22122

    imp = import_outcomes_csv(get_sample_outcomes_csv(include_invalid=True), sandbox_db_path=sb)
    assert imp["accepted_count"] == 4

    client = TestClient(app)
    assert client.get("/api/v2/health").status_code == 200
    assert client.get("/api/v2/pilot-control-room/impact/summary").status_code == 200
    assert client.get("/api/v2/pilot-control-room/impact/weekly").status_code == 200
    assert client.get("/api/v2/pilot-control-room/impact/guardrails").status_code == 200
    r_meth = client.get("/api/v2/pilot-control-room/impact/methodology")
    assert r_meth.status_code == 200
    assert len(r_meth.json()["items"]) >= 4
    assert len(get_impact_methodology()["matching_rules"]) >= 5
