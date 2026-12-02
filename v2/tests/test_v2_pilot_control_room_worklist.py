"""Tests for Pilot Control Room — Checkpoint 1: Advisor Worklist & Guardrails."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from v2.backend.config import DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.pilot_worklist_service import (
    get_pilot_worklist,
    reset_pilot_worklist_sandbox,
    update_pilot_worklist_item,
)


def test_worklist_guardrails_and_non_contact_manager_review(tmp_path: Path):
    sb_db = tmp_path / "sandbox.db"
    res = get_pilot_worklist(view_mode="eligible", page=1, page_size=15, sandbox_db_path=sb_db)
    assert res["summary"]["eligible_contact_count"] == 22122
    # 1,354 recommended_action=='none' + 8 non-consented reminder-fallback rows with never-offered gaps = 1,362
    assert res["summary"]["non_contact_never_offered_review_count"] == 1362
    assert res["summary"]["unassigned_count"] == 22122

    for item in res["items"]:
        assert item["contact_allowed"] is True
        assert item["recommended_action"] != "none"
        assert item["segment"] != "Sleeping Dogs"
        assert item["consent_channels"] != "None"
        assert item["assigned_advisor_name"] == "Unassigned"

    # Non-contact manager review exposes never-offered ineligible rows as Blocked (Review Only)
    nc = get_pilot_worklist(view_mode="non_contact_review", page=1, page_size=15, sandbox_db_path=sb_db)
    assert nc["total"] == 1362
    for item in nc["items"]:
        assert item["contact_allowed"] is False
        assert item["workflow_status"] == "Blocked (Review Only)"
        assert item["never_offered_manager_review"].startswith("Never offered → Manager")


def test_server_side_rejects_sleeping_dogs_optout_missing_consent_and_cross_dealer(tmp_path: Path):
    sb_db = tmp_path / "sandbox.db"
    store = get_customer_store()
    df = store.df

    # 1. Sleeping Dog rejected
    sd_cid = int(df.loc[df["segment"] == "Sleeping Dogs", "customer_id"].iloc[0])
    with pytest.raises(PermissionError, match="Sleeping Dog"):
        update_pilot_worklist_item(customer_id=sd_cid, workflow_status="In Review", sandbox_db_path=sb_db)

    # 2. Opted-out rejected
    opt_cid = int(df.loc[df["opted_out"] == 1, "customer_id"].iloc[0])
    with pytest.raises(PermissionError, match="opted out"):
        update_pilot_worklist_item(customer_id=opt_cid, workflow_status="In Review", sandbox_db_path=sb_db)

    # 3. Missing consent 'none' / reminder rejected
    no_con = df[(df["sms_consent"] == 0) & (df["email_consent"] == 0) & (df["call_consent"] == 0) & (df["opted_out"] == 0)]
    if len(no_con) > 0:
        nc_cid = int(no_con["customer_id"].iloc[0])
        with pytest.raises(PermissionError):
            update_pilot_worklist_item(customer_id=nc_cid, workflow_status="In Review", sandbox_db_path=sb_db)

    # 4. Cross-dealership advisor assignment rejected
    elig = get_pilot_worklist(view_mode="eligible", page=1, page_size=5, sandbox_db_path=sb_db)
    target = elig["items"][0]
    other_adv = next(a for a in elig["advisors"] if a["dealership_id"] != target["dealership_id"])
    with pytest.raises(ValueError, match="Dealership ownership"):
        update_pilot_worklist_item(
            customer_id=target["customer_id"],
            workflow_status="In Review",
            assigned_advisor_id=other_adv["advisor_id"],
            sandbox_db_path=sb_db,
        )

    # 5. Same-dealership advisor assignment succeeds in sandbox DB without touching original DB
    orig_hash_before = hashlib.sha256(DB_PATH.read_bytes()).hexdigest()
    same_adv = next(a for a in elig["advisors"] if a["dealership_id"] == target["dealership_id"])
    upd = update_pilot_worklist_item(
        customer_id=target["customer_id"],
        workflow_status="Contacted (Simulated)",
        assigned_advisor_id=same_adv["advisor_id"],
        advisor_note="Demo follow-up",
        sandbox_db_path=sb_db,
    )
    assert upd["workflow_status"] == "Contacted (Simulated)"
    assert upd["sandbox_only"] is True

    # Sandbox DB contains only pilot_worklist_state table
    conn = sqlite3.connect(str(sb_db))
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    conn.close()
    assert tables == ["pilot_worklist_state"]

    # Reset clears sandbox only, original DB untouched
    rst = reset_pilot_worklist_sandbox(sandbox_db_path=sb_db)
    assert rst["cleared_rows"] == 1
    orig_hash_after = hashlib.sha256(DB_PATH.read_bytes()).hexdigest()
    assert orig_hash_before == orig_hash_after
