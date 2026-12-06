"""Tests for the additive Win-Back CSV worklist export."""

from __future__ import annotations

import csv
import io

from v2.backend.services.worklist_service import get_recommendations_worklist_csv
from v2.config import ACTIONS


def test_worklist_csv_columns_and_guardrails():
    csv_text = get_recommendations_worklist_csv()
    reader = csv.DictReader(io.StringIO(csv_text))
    assert reader.fieldnames == [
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
    ]
    rows = list(reader)
    # 22,165 non-'none' recommendations minus 43 rows lacking active channel consent = 22,122
    assert len(rows) == 22122
    assert all(r["selection_mode"] == "uplift" for r in rows)
    advisor_count = 0
    saw_manager_tag = False
    for r in rows:
        assert r["best_contact_window"] != ""
        assert int(r["vehicle_id"]) > 0
        assert r["risk_category"] in {"High", "Medium", "Low"}
        assert r["action"] in ACTIONS and r["action"] != "none"
        assert r["segment"] != "Sleeping Dogs"
        assert r["consent_channels"] != "" and r["consent_channels"] != "None"
        assert r["eligibility_status"].startswith("Eligible")
        if r["action"] == "advisor_call":
            advisor_count += 1
            assert "Call" in r["consent_channels"]
        if r["never_offered_manager_review"]:
            saw_manager_tag = True
            assert r["never_offered_manager_review"].startswith("Never offered → Manager")
            assert "no task created" in r["never_offered_manager_review"]
    assert advisor_count == 114
    assert saw_manager_tag is True


def test_worklist_csv_action_and_empty_filters():
    csv_text = get_recommendations_worklist_csv(action="advisor_call")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 114
    assert all(r["action"] == "advisor_call" for r in rows)

    high_text = get_recommendations_worklist_csv(action="advisor_call", risk_category="High")
    high_rows = list(csv.DictReader(io.StringIO(high_text)))
    assert len(high_rows) <= 114 and all(r["risk_category"] == "High" for r in high_rows)

    # Suppressed action / Sleeping Dogs filters must gracefully yield headers with 0 outreach rows
    empty_sd = list(csv.DictReader(io.StringIO(get_recommendations_worklist_csv(segment="Sleeping Dogs"))))
    empty_none = list(csv.DictReader(io.StringIO(get_recommendations_worklist_csv(action="none"))))
    assert empty_sd == []
    assert empty_none == []
