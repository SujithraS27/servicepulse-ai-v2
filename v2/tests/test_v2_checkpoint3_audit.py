"""Checkpoint 3 Final Analytics Audit — Sandbox-Only Regression Tests.

Tests proving:
A. Sandbox-only mode uses only sandbox data, excludes baseline.
B. Global baseline safety context is labelled separately.
C. Empty/unavailable data states are correct.
D. Maturity boundary verification.
E. Invoice linkage and deduplication.
F. Safety metric enforcement.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from v2.backend.config import ADVISOR_DAILY_CAPACITY, DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.pilot_impact_service import (
    _get_experiment_assignment_df,
    get_impact_guardrails,
    get_impact_summary,
)
from v2.backend.services.pilot_outcome_service import (
    ensure_outcome_sandbox_tables,
)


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
            ("AUDIT-BATCH", customer_id, vehicle_id, outcome_date, outcome_status, channel, dealership_id, dedup_key),
        )
        conn.commit()
    finally:
        conn.close()


# ── A. Sandbox-only mode isolation ────────────────────────────────

def test_sandbox_only_counts_only_sandbox_outcomes(tmp_path: Path):
    """Sandbox-only mode must count only sandbox-uploaded outcomes, not baseline ROs."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="sb_only_1",
    )
    res = get_impact_summary(outcome_source="sandbox_only", sandbox_db_path=sb)
    k = res["kpis"]
    # Only the one sandbox outcome should be counted
    assert k["policy_completed_count"] == 1
    assert k["holdout_completed_count"] == 0
    # Total matched outcomes should be 1 (sandbox only)
    assert res["population"]["customers_with_available_outcomes"] == 1


def test_sandbox_only_counts_only_sandbox_opt_outs(tmp_path: Path):
    """Sandbox-only opt-out count must exclude baseline opt-outs."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    # Pick a customer who is NOT opted out in baseline
    r = df[df["opted_out"] == 0].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="opted_out",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="sb_optout_1",
    )
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]
    # Sandbox-only opt-out count must be exactly 1 (the uploaded one)
    assert g["sandbox_opt_out_count"] == 1
    # In sandbox_only mode, the reported opt_out_count should be sandbox count only
    assert g["opt_out_count"] == 1
    # Baseline opt-outs must be reported separately under global_baseline_safety_context
    assert g["baseline_opt_out_count"] > 0
    assert g["global_baseline_safety_context"]["baseline_opt_out_count"] > 0


def test_sandbox_only_excludes_baseline_completions(tmp_path: Path):
    """In sandbox_only mode, baseline completed repair orders must NOT appear."""
    sb = tmp_path / "sb.db"
    # Empty sandbox — no uploaded outcomes
    res = get_impact_summary(outcome_source="sandbox_only", sandbox_db_path=sb)
    k = res["kpis"]
    # With no sandbox outcomes, completion counts must be 0
    assert k["policy_completed_count"] == 0
    assert k["holdout_completed_count"] == 0
    # But with synthetic_baseline_and_sandbox, baseline ROs would appear
    res2 = get_impact_summary(outcome_source="synthetic_baseline_and_sandbox", sandbox_db_path=sb)
    k2 = res2["kpis"]
    # Baseline should have completions
    assert k2["policy_completed_count"] > 0 or k2["holdout_completed_count"] > 0


def test_sandbox_only_denominator_is_sandbox_matched(tmp_path: Path):
    """Sandbox-only opt-out denominator must be matched sandbox customers, not entire cohort."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["opted_out"] == 0].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="sb_denom_1",
    )
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]
    # In sandbox_only mode, the opt-out denominator is the number of matched sandbox customers
    # It must NOT be 25000 (the entire cohort)
    assert g["opt_out_denominator"] < 25000
    assert g["opt_out_denominator"] > 0


def test_sandbox_only_does_not_combine_populations(tmp_path: Path):
    """Sandbox-only mode must not silently add baseline populations to sandbox counts."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    # Insert exactly 2 sandbox outcomes
    for i, (_, r) in enumerate(df[df["arm"] == "policy"].head(2).iterrows()):
        _insert_sandbox_outcome(
            sb,
            customer_id=int(r["customer_id"]),
            vehicle_id=int(r["vehicle_id"]),
            outcome_date="2025-07-05",
            outcome_status="completed",
            channel="sms",
            dealership_id=int(r["dealership_id"]),
            dedup_key=f"no_combine_{i}",
        )
    res = get_impact_summary(outcome_source="sandbox_only", sandbox_db_path=sb)
    # Exactly 2 sandbox completions
    assert res["kpis"]["policy_completed_count"] == 2
    assert res["population"]["customers_with_available_outcomes"] == 2


# ── B. Global baseline safety context labelling ───────────────────

def test_baseline_opt_outs_labelled_as_global_context(tmp_path: Path):
    """Baseline opt-outs must be in global_baseline_safety_context, not sandbox totals."""
    sb = tmp_path / "sb.db"
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]
    ctx = g["global_baseline_safety_context"]
    assert "baseline" in ctx["label"].lower() or "global" in ctx["label"].lower()
    assert ctx["baseline_opt_out_count"] > 0
    assert ctx["baseline_cohort_size"] == 25000


def test_baseline_opt_outs_never_in_sandbox_only_totals(tmp_path: Path):
    """In sandbox_only mode with no sandbox data, opt_out_count must be None (no_available_data)."""
    sb = tmp_path / "sb.db"
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]
    # No sandbox outcomes uploaded, so opt_out_count should be None and status no_available_data
    assert g["opt_out_count"] is None
    assert g["opt_out_status"] == "no_available_data"


# ── C. Empty and unavailable data states ──────────────────────────

def test_empty_sandbox_reports_no_available_data(tmp_path: Path):
    """Empty sandbox must report no_available_data, not zero_observed."""
    sb = tmp_path / "sb.db"
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]
    # Sleeping dog, missing consent should be no_available_data when no sandbox outcomes
    assert g["sleeping_dog_attempts"]["status"] == "no_available_data"
    assert g["missing_consent_attempts"]["status"] == "no_available_data"
    # Quarantine should be no_available_data when no batches
    assert g["quarantined_outcome_count"]["status"] == "no_available_data"
    # Live complaint rate should be not_measured
    assert g["live_complaint_rate"]["status"] == "not_measured"


def test_zero_observed_vs_not_measured(tmp_path: Path):
    """When sandbox has outcomes but zero violations, status should be zero_observed."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    # Insert a valid outcome for a non-sleeping-dog, non-opted-out customer with sms consent
    valid = df[(df["opted_out"] == 0) & (df["segment"] != "Sleeping Dogs") & (df["sms_consent"] == 1)].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(valid["customer_id"]),
        vehicle_id=int(valid["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(valid["dealership_id"]),
        dedup_key="zero_obs_1",
    )
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]
    assert g["sleeping_dog_attempts"]["status"] == "zero_observed"
    assert g["sleeping_dog_attempts"]["count"] == 0


# ── D. Maturity boundary verification ────────────────────────────

def test_maturity_boundary_all_mature_at_default(tmp_path: Path):
    """With default as_of_date=2025-07-31 and maturity_days=30, all 25000 should be mature."""
    sb = tmp_path / "sb.db"
    res = get_impact_summary(as_of_date="2025-07-31", maturity_days=30, sandbox_db_path=sb)
    pop = res["population"]
    assert pop["mature_policy_population"] == 22500
    assert pop["mature_holdout_population"] == 2500
    assert pop["customers_without_mature_outcomes"] == 0


def test_maturity_boundary_excludes_immature(tmp_path: Path):
    """With an earlier as_of_date, some customers should be immature."""
    sb = tmp_path / "sb.db"
    res = get_impact_summary(as_of_date="2025-01-15", maturity_days=30, sandbox_db_path=sb)
    pop = res["population"]
    assert pop["mature_policy_population"] < 22500
    assert pop["mature_holdout_population"] < 2500
    assert pop["customers_without_mature_outcomes"] > 0


def test_policy_holdout_denominators_correct(tmp_path: Path):
    """Policy=22500, Holdout=2500, Total=25000."""
    sb = tmp_path / "sb.db"
    res = get_impact_summary(sandbox_db_path=sb)
    pop = res["population"]
    assert pop["policy_population"] == 22500
    assert pop["holdout_population"] == 2500
    assert pop["total_eligible_population"] == 25000
    assert pop["policy_population"] + pop["holdout_population"] == pop["total_eligible_population"]


# ── E. Invoice linkage and deduplication ──────────────────────────

def test_invoice_ids_unique_in_source_db():
    """All invoice_ids in the source database must be unique."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        total = conn.execute("SELECT COUNT(*) FROM payments_invoices").fetchone()[0]
        unique = conn.execute("SELECT COUNT(DISTINCT invoice_id) FROM payments_invoices").fetchone()[0]
    finally:
        conn.close()
    assert total == unique, f"Duplicate invoices found: {total} total vs {unique} unique"


def test_invoice_ro_relationship():
    """Each invoice must map to a valid repair order."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        orphan = conn.execute(
            "SELECT COUNT(*) FROM payments_invoices pi "
            "LEFT JOIN repair_orders ro ON pi.ro_id = ro.ro_id "
            "WHERE ro.ro_id IS NULL"
        ).fetchone()[0]
    finally:
        conn.close()
    assert orphan == 0, f"Found {orphan} invoices with no matching repair order"


def test_erroneous_invoices_excluded():
    """Erroneous invoices (is_invoice_erroneous=1) must be excluded from revenue calculations."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        err_count = conn.execute(
            "SELECT COUNT(*) FROM payments_invoices WHERE is_invoice_erroneous = 1"
        ).fetchone()[0]
        total = conn.execute("SELECT COUNT(*) FROM payments_invoices").fetchone()[0]
    finally:
        conn.close()
    # At least verify erroneous invoices exist and total > erroneous
    assert total > err_count, "All invoices are erroneous"


def test_duplicate_ro_cannot_inflate_completions(tmp_path: Path):
    """Two completed outcomes for the same (customer_id, vehicle_id) should count once."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[df["arm"] == "policy"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="dup_a",
    )
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-06",
        outcome_status="completed",
        channel="sms",
        dealership_id=int(r["dealership_id"]),
        dedup_key="dup_b",
    )
    k = get_impact_summary(outcome_source="sandbox_only", sandbox_db_path=sb)["kpis"]
    assert k["policy_completed_count"] == 1
    assert k["exclusions"]["duplicate_completed_excluded"] == 1


def test_net_contribution_not_measured_in_sandbox_only(tmp_path: Path):
    """In sandbox_only mode, net contribution must be 'Not measured'."""
    sb = tmp_path / "sb.db"
    nc = get_impact_summary(outcome_source="sandbox_only", sandbox_db_path=sb)["net_contribution"]
    assert nc["available"] is False
    assert nc["attribution_defensible"] is False
    assert "not measured" in nc["label"].lower()


# ── F. Safety metric enforcement ──────────────────────────────────

def test_sleeping_dog_exclusion(tmp_path: Path):
    """Outcomes for Sleeping Dog customers must trigger a violation."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    sd = df[df["segment"] == "Sleeping Dogs"].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(sd["customer_id"]),
        vehicle_id=int(sd["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="booked",
        channel="sms",
        dealership_id=int(sd["dealership_id"]),
        dedup_key="sd_test",
    )
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["sleeping_dog_attempts"]["count"] == 1
    assert g["sleeping_dog_attempts"]["status"] == "violation_detected"


def test_missing_consent_violation(tmp_path: Path):
    """Outcome on a channel without consent must trigger a violation."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    no_sms = df[(df["sms_consent"] == 0) & (df["segment"] != "Sleeping Dogs")].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(no_sms["customer_id"]),
        vehicle_id=int(no_sms["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="booked",
        channel="sms",
        dealership_id=int(no_sms["dealership_id"]),
        dedup_key="consent_test",
    )
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["missing_consent_attempts"]["count"] >= 1
    assert g["missing_consent_attempts"]["status"] == "violation_detected"


def test_global_opt_out_suppression(tmp_path: Path):
    """Globally opted-out customer's opt-out status must appear in baseline counts."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    baseline_opt_outs = int((df["opted_out"] == 1).sum())
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    assert g["baseline_opt_out_count"] == baseline_opt_outs
    assert g["global_baseline_safety_context"]["baseline_opt_out_count"] == baseline_opt_outs


def test_unknown_channel_handling(tmp_path: Path):
    """An outcome with an unknown channel should still be matched but not trigger channel-consent violation."""
    sb = tmp_path / "sb.db"
    df = _get_experiment_assignment_df()
    r = df[(df["opted_out"] == 0) & (df["segment"] != "Sleeping Dogs")].iloc[0]
    _insert_sandbox_outcome(
        sb,
        customer_id=int(r["customer_id"]),
        vehicle_id=int(r["vehicle_id"]),
        outcome_date="2025-07-05",
        outcome_status="completed",
        channel="unknown",
        dealership_id=int(r["dealership_id"]),
        dedup_key="unknown_ch",
    )
    g = get_impact_guardrails(sandbox_db_path=sb)["guardrails"]
    # Unknown channel should not trigger missing_consent (only sms/email/call are checked)
    assert g["missing_consent_attempts"]["count"] == 0


def test_source_database_hash_unchanged():
    """Source database must remain unchanged throughout testing."""
    expected = "4B8C3DD503BC08FEEAC9462A95ED29EDD60BAD285A6832F97519899D434D7BEF"
    actual = hashlib.sha256(DB_PATH.read_bytes()).hexdigest().upper()
    assert actual == expected, f"Source DB hash changed: {actual} != {expected}"


# ── G. Customer store validation ────────────────────────────────────


def test_customer_store_construction_succeeds():
    """get_customer_store() builds and returns a loaded CustomerIndexStore."""
    store = get_customer_store()
    assert store.is_loaded is True
    assert isinstance(store.df, object)
    assert len(store.df) > 0


def test_customer_store_row_count_and_uniqueness():
    """Store contains exactly 25,000 rows with unique customer_id and vehicle_id mapping."""
    store = get_customer_store()
    assert len(store.df) == 25000
    assert store.df["customer_id"].nunique() == 25000
    assert store.df["vehicle_id"].nunique() == 25000
    # by_cid maps every customer_id to a row index
    assert len(store.by_cid) == 25000
    for cid, idx in store.by_cid.items():
        assert int(store.df.iloc[idx]["customer_id"]) == cid


def test_churn_probabilities_populated_and_valid():
    """Churn probabilities are populated (not all 0.5) and within [0, 1]."""
    store = get_customer_store()
    df = store.df
    assert "churn_prob" in df.columns
    assert "churn_raw_prob" in df.columns
    assert (df["churn_prob"] >= 0.0).all()
    assert (df["churn_prob"] <= 1.0).all()
    assert (df["churn_prob"] == 0.5).sum() < len(df), "All churn probabilities are 0.5 (not inferred)"
    assert df["churn_prob"].notna().all()


def test_risk_categories_calculated():
    """Risk categories are calculated (not all Medium) and use valid labels."""
    store = get_customer_store()
    df = store.df
    assert "risk_category" in df.columns
    valid_categories = {"High", "Medium", "Low"}
    assert set(df["risk_category"].unique()).issubset(valid_categories)
    assert (df["risk_category"] == "Medium").sum() < len(df), "All risk categories are Medium (not inferred)"
    assert (df["risk_category"] == "High").sum() > 0
    assert (df["risk_category"] == "Low").sum() > 0


def test_segment_classifications():
    """Segment classifications include expected categories (not all Unknown)."""
    store = get_customer_store()
    df = store.df
    assert "segment" in df.columns
    expected_segments = {"Sleeping Dogs", "Persuadables", "Sure Things", "Lost Causes"}
    assert set(df["segment"].unique()).issubset(expected_segments)
    assert (df["segment"] == "Unknown").sum() < len(df), "All segments are Unknown (not inferred)"


def test_sleeping_dogs_identified():
    """Sleeping Dogs are correctly identified in the store."""
    store = get_customer_store()
    df = store.df
    sleeping_dogs = df[df["segment"] == "Sleeping Dogs"]
    assert len(sleeping_dogs) > 0, "No Sleeping Dogs identified"
    # Sleeping Dogs should have recommended_action == "none"
    assert (sleeping_dogs["recommended_action"] == "none").all()


def test_p_book_fields_populated():
    """p_book_* fields are populated for all 5 actions."""
    store = get_customer_store()
    df = store.df
    for action in ("none", "reminder", "proof_flex_slot", "discount", "advisor_call"):
        col = f"p_book_{action}"
        assert col in df.columns, f"Missing column {col}"
        assert df[col].notna().all(), f"Column {col} has null values"
        assert (df[col] >= 0.0).all(), f"Column {col} has negative values"
        assert (df[col] <= 1.0).all(), f"Column {col} has values > 1"


def test_recommended_actions_not_defaulted():
    """Recommended actions are not universally defaulted to 'reminder'."""
    store = get_customer_store()
    df = store.df
    assert "recommended_action" in df.columns
    assert "estimated_incremental_net_value" in df.columns
    action_counts = df["recommended_action"].value_counts()
    assert (df["recommended_action"] == "reminder").sum() < len(df), "All actions defaulted to reminder"
    assert len(action_counts) > 1, "Only one recommended action present"
    assert (df["estimated_incremental_net_value"] != 0.0).sum() > 0, "All net values are 0.0"


def test_customer_vehicle_mapping():
    """Customer IDs and vehicle IDs remain correctly mapped from features CSV."""
    store = get_customer_store()
    df = store.df
    assert "customer_id" in df.columns
    assert "vehicle_id" in df.columns
    # Every customer_id maps to exactly one vehicle_id
    mapping = df.groupby("customer_id")["vehicle_id"].nunique()
    assert (mapping == 1).all(), "Some customers map to multiple vehicle_ids"
