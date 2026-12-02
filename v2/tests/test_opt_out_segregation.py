"""Opt-out segregation regression test.

Verifies that the impact analytics service correctly separates
baseline opt-outs (from the synthetic cohort) from sandbox-uploaded
opt-outs when operating in sandbox_only mode.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from v2.backend.services.pilot_impact_service import (
    _get_experiment_assignment_df,
    get_impact_guardrails,
)
from v2.backend.services.pilot_outcome_service import ensure_outcome_sandbox_tables


def test_opt_out_segregation(tmp_path: Path):
    """Baseline opt-outs must not appear in sandbox-only opt-out totals."""
    sb = tmp_path / "sb.db"

    # Count baseline opt-outs from experiment assignment
    df = _get_experiment_assignment_df()
    baseline_opt_outs = int((df["opted_out"] == 1).sum())
    assert baseline_opt_outs > 0, "Expected some baseline opt-outs"

    # Insert exactly one sandbox opt-out for a non-opted-out customer
    non_opted = df[df["opted_out"] == 0].iloc[0]
    ensure_outcome_sandbox_tables(sb)
    conn = sqlite3.connect(str(sb))
    try:
        conn.execute(
            """
            INSERT INTO pilot_outcomes
                (batch_id, customer_id, vehicle_id, outcome_date, outcome_status,
                 channel, dealership_id, advisor_id, notes, dedup_key, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '', ?, '2025-07-01T00:00:00Z')
            """,
            (
                "OPT-OUT-TEST",
                int(non_opted["customer_id"]),
                int(non_opted["vehicle_id"]),
                "2025-07-05",
                "opted_out",
                "sms",
                int(non_opted["dealership_id"]),
                "opt_out_seg_test",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    # Verify sandbox_only mode
    g = get_impact_guardrails(outcome_source="sandbox_only", sandbox_db_path=sb)["guardrails"]

    # Sandbox opt-out count must be exactly 1
    assert g["sandbox_opt_out_count"] == 1, (
        f"Expected 1 sandbox opt-out, got {g['sandbox_opt_out_count']}"
    )

    # In sandbox_only mode, reported opt_out_count should be sandbox count (1), not combined
    assert g["opt_out_count"] == 1, (
        f"Expected sandbox-only reported opt_out_count=1, got {g['opt_out_count']}"
    )

    # Baseline opt-outs must be reported separately
    assert g["baseline_opt_out_count"] == baseline_opt_outs, (
        f"Expected baseline_opt_out_count={baseline_opt_outs}, "
        f"got {g['baseline_opt_out_count']}"
    )

    # Global baseline safety context must have the baseline count
    ctx = g["global_baseline_safety_context"]
    assert ctx["baseline_opt_out_count"] == baseline_opt_outs
    assert ctx["baseline_cohort_size"] == 25000

    # The source label must indicate sandbox-only
    assert "sandbox" in g["opt_out_source_label"].lower()
