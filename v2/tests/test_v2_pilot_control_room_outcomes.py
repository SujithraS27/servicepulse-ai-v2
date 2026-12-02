"""20+ tests for Pilot Control Room — Checkpoint 2: Outcome Upload."""

from __future__ import annotations

import csv
import hashlib
import io
import sqlite3
from pathlib import Path

import pytest

from v2.backend.config import DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.pilot_outcome_service import (
    _load_vehicle_owner_map,
    get_outcome_batch_detail,
    get_outcome_import_history,
    get_sample_outcomes_csv,
    import_outcomes_csv,
    validate_outcomes_csv,
)
from v2.backend.services.pilot_worklist_service import _load_advisors_by_id, get_pilot_worklist


def _first_valid_row():
    store = get_customer_store()
    df = store.df
    row = df[
        (df["recommended_action"] != "none")
        & (df["segment"] != "Sleeping Dogs")
        & (df["opted_out"] == 0)
        & (df["sms_consent"] == 1)
    ].iloc[0]
    cid = int(row["customer_id"])
    vid = int(row["vehicle_id"])
    did = int(row["dealership_id"])
    advisors = _load_advisors_by_id()
    adv_id = next(a["advisor_id"] for a in advisors.values() if a["dealership_id"] == did)
    other_adv_id = next(a["advisor_id"] for a in advisors.values() if a["dealership_id"] != did)
    return cid, vid, did, adv_id, other_adv_id


def _csv_from_rows(rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["customer_id", "vehicle_id", "outcome_date", "outcome_status", "channel", "dealership_id", "advisor_id", "notes"])
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def test_1_valid_csv_validation(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=False)
    res = validate_outcomes_csv(sample, filename="sample.csv", sandbox_db_path=sb)
    assert res["total_rows"] == 4
    assert res["valid_count"] == 4
    assert res["quarantined_count"] == 0


def test_2_missing_required_fields(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, adv_id, _ = _first_valid_row()
    csv_txt = _csv_from_rows([[cid, vid, "", "booked", "sms", did, adv_id, "missing date"]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["valid_count"] == 0
    assert res["quarantined_count"] == 1
    assert "missing_required_fields" in res["quarantined_records"][0]["reason"]


def test_3_invalid_dates(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, adv_id, _ = _first_valid_row()
    csv_txt = _csv_from_rows([[cid, vid, "2025-13-45", "booked", "sms", did, adv_id, ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "invalid_date" in res["quarantined_records"][0]["reason"]


def test_4_invalid_outcome_status(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, adv_id, _ = _first_valid_row()
    csv_txt = _csv_from_rows([[cid, vid, "2025-07-10", "converted_magic", "sms", did, adv_id, ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "unknown_outcome_status" in res["quarantined_records"][0]["reason"]


def test_5_invalid_channel(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, adv_id, _ = _first_valid_row()
    csv_txt = _csv_from_rows([[cid, vid, "2025-07-10", "booked", "pigeon", did, adv_id, ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "invalid_channel" in res["quarantined_records"][0]["reason"]


def test_6_unknown_customer(tmp_path: Path):
    sb = tmp_path / "sb.db"
    csv_txt = _csv_from_rows([[9999999, 9999999, "2025-07-10", "booked", "sms", 1, "", ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "unknown_customer_id" in res["quarantined_records"][0]["reason"]


def test_7_customer_vehicle_mismatch(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, adv_id, _ = _first_valid_row()
    vmap = _load_vehicle_owner_map()
    other_vid = next(v for v, owner in vmap.items() if owner != cid)
    csv_txt = _csv_from_rows([[cid, other_vid, "2025-07-10", "booked", "sms", did, adv_id, ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "customer_vehicle_mismatch" in res["quarantined_records"][0]["reason"]


def test_8_customer_dealership_mismatch(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, _, _ = _first_valid_row()
    other_did = 2 if did != 2 else 3
    csv_txt = _csv_from_rows([[cid, vid, "2025-07-10", "booked", "sms", other_did, "", ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "customer_dealership_mismatch" in res["quarantined_records"][0]["reason"]


def test_9_invalid_advisor_assignment(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, _, other_adv_id = _first_valid_row()
    csv_txt = _csv_from_rows([[cid, vid, "2025-07-10", "booked", "sms", did, other_adv_id, ""]])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["quarantined_count"] == 1
    assert "advisor_dealership_mismatch" in res["quarantined_records"][0]["reason"]


def test_10_duplicate_rows_within_file(tmp_path: Path):
    sb = tmp_path / "sb.db"
    cid, vid, did, adv_id, _ = _first_valid_row()
    row = [cid, vid, "2025-07-10", "booked", "sms", did, adv_id, ""]
    res = validate_outcomes_csv(_csv_from_rows([row, row]), sandbox_db_path=sb)
    assert res["valid_count"] == 1
    assert res["quarantined_count"] == 1
    assert "duplicate_in_file" in res["quarantined_records"][0]["reason"]


def test_11_duplicate_imports_across_batches(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=False)
    imp1 = import_outcomes_csv(sample, filename="b1.csv", sandbox_db_path=sb)
    assert imp1["accepted_count"] == 4
    imp2 = import_outcomes_csv(sample.rstrip("\n") + " \n", filename="b2.csv", sandbox_db_path=sb)
    assert imp2["accepted_count"] == 0
    assert imp2["quarantined_count"] == 4


def test_12_quarantine_persistence(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=True)
    imp = import_outcomes_csv(sample, filename="mixed.csv", sandbox_db_path=sb)
    assert imp["accepted_count"] == 4
    assert imp["quarantined_count"] == 2
    detail = get_outcome_batch_detail(imp["batch_id"], sandbox_db_path=sb)
    assert detail is not None
    assert len(detail["quarantined_records"]) == 2


def test_13_validation_does_not_write_accepted_outcomes(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=False)
    validate_outcomes_csv(sample, sandbox_db_path=sb)
    conn = sqlite3.connect(str(sb))
    cnt = conn.execute("SELECT COUNT(*) FROM pilot_outcomes").fetchone()[0]
    bcnt = conn.execute("SELECT COUNT(*) FROM pilot_import_batches").fetchone()[0]
    conn.close()
    assert cnt == 0 and bcnt == 0


def test_14_successful_import(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=False)
    imp = import_outcomes_csv(sample, filename="clean.csv", sandbox_db_path=sb)
    assert imp["status"] == "committed"
    assert imp["accepted_count"] == 4
    assert imp["sandbox_only"] is True
    conn = sqlite3.connect(str(sb))
    cnt = conn.execute("SELECT COUNT(*) FROM pilot_outcomes").fetchone()[0]
    conn.close()
    assert cnt == 4


def test_15_import_transaction_rollback_on_failure(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=False)
    with pytest.raises(RuntimeError, match="Simulated transaction failure"):
        import_outcomes_csv(sample, filename="fail.csv", sandbox_db_path=sb, _force_fail_after_insert=True)
    conn = sqlite3.connect(str(sb))
    cnt = conn.execute("SELECT COUNT(*) FROM pilot_outcomes").fetchone()[0]
    bcnt = conn.execute("SELECT COUNT(*) FROM pilot_import_batches").fetchone()[0]
    conn.close()
    assert cnt == 0 and bcnt == 0


def test_16_kpi_preview_correctness(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=False)
    val = validate_outcomes_csv(sample, sandbox_db_path=sb)
    kp = val["kpi_preview"]
    up = kp["uploaded_synthetic_outcomes"]
    assert up["valid_record_count"] == 4
    assert up["booked_count"] == 1
    assert up["attended_count"] == 1
    assert up["completed_count"] == 1
    assert up["opted_out_count"] == 1


def test_17_import_history_correctness(tmp_path: Path):
    sb = tmp_path / "sb.db"
    sample = get_sample_outcomes_csv(include_invalid=True)
    imp = import_outcomes_csv(sample, filename="hist.csv", sandbox_db_path=sb)
    hist = get_outcome_import_history(sandbox_db_path=sb)
    assert len(hist["batches"]) == 1
    assert hist["batches"][0]["batch_id"] == imp["batch_id"]
    assert hist["batches"][0]["filename"] == "hist.csv"
    assert hist["batches"][0]["accepted_count"] == 4
    assert hist["batches"][0]["quarantined_count"] == 2


def test_18_original_source_db_remains_unchanged(tmp_path: Path):
    sb = tmp_path / "sb.db"
    h_before = hashlib.sha256(DB_PATH.read_bytes()).hexdigest()
    import_outcomes_csv(get_sample_outcomes_csv(include_invalid=True), sandbox_db_path=sb)
    h_after = hashlib.sha256(DB_PATH.read_bytes()).hexdigest()
    assert h_before == h_after


def test_19_existing_advisor_worklist_still_works(tmp_path: Path):
    sb = tmp_path / "sb.db"
    wl_before = get_pilot_worklist(view_mode="eligible", page=1, page_size=5, sandbox_db_path=sb)
    assert wl_before["summary"]["eligible_contact_count"] == 22122
    import_outcomes_csv(get_sample_outcomes_csv(include_invalid=False), sandbox_db_path=sb)
    wl = get_pilot_worklist(view_mode="eligible", page=1, page_size=5, sandbox_db_path=sb)
    # Sample CSV includes 1 opted_out row, so sandbox opt-out suppression reduces eligible count by 1
    assert wl["summary"]["eligible_contact_count"] == 22121


def test_20_consent_optout_sleeping_dog_quarantined_on_upload(tmp_path: Path):
    sb = tmp_path / "sb.db"
    store = get_customer_store()
    df = store.df
    sd = df[df["segment"] == "Sleeping Dogs"].iloc[0]
    opt = df[df["opted_out"] == 1].iloc[0]
    csv_txt = _csv_from_rows([
        [int(sd["customer_id"]), int(sd["vehicle_id"]), "2025-07-10", "booked", "sms", int(sd["dealership_id"]), "", ""],
        [int(opt["customer_id"]), int(opt["vehicle_id"]), "2025-07-10", "booked", "sms", int(opt["dealership_id"]), "", ""],
    ])
    res = validate_outcomes_csv(csv_txt, sandbox_db_path=sb)
    assert res["valid_count"] == 0
    assert res["quarantined_count"] == 2
    assert "sleeping_dog_violation" in res["quarantined_records"][0]["reason"]
    assert "opt_out_violation" in res["quarantined_records"][1]["reason"]


def test_21_sandbox_optout_blocks_worklist_preserving_other_channels(tmp_path):
    from v2.backend.services.pilot_worklist_service import _evaluate_customer_eligibility, update_pilot_worklist_item

    sb = tmp_path / "sb.db"
    store = get_customer_store()
    df = store.df
    # Find an eligible customer whose recommended_action is advisor_call (requires call_consent)
    call_cand = df[
        (df["recommended_action"] == "advisor_call")
        & (df["segment"] != "Sleeping Dogs")
        & (df["opted_out"] == 0)
        & (df["call_consent"] == 1)
    ].iloc[0]
    cid = int(call_cand["customer_id"])
    vid = int(call_cand["vehicle_id"])
    did = int(call_cand["dealership_id"])

    assert _evaluate_customer_eligibility(cid, sandbox_db_path=sb)["contact_allowed"] is True

    # Import channel-specific call opt-out in sandbox
    csv_txt = _csv_from_rows([[cid, vid, "2025-07-11", "opted_out", "call", did, "", "opt out call"]])
    imp = import_outcomes_csv(csv_txt, filename="opt_call.csv", sandbox_db_path=sb)
    assert imp["accepted_count"] == 1

    # Recommended advisor_call action is now blocked in worklist & status update rejected
    elig_after = _evaluate_customer_eligibility(cid, sandbox_db_path=sb)
    assert elig_after["contact_allowed"] is False
    assert "Sandbox Call opt-out" in elig_after["block_reason"]
    with pytest.raises(PermissionError):
        update_pilot_worklist_item(customer_id=cid, workflow_status="Contacted (Simulated)", sandbox_db_path=sb)

    # Other channels (SMS/Email) remain preserved in consent_channels
    if int(call_cand["sms_consent"]) == 1:
        assert "SMS" in elig_after["consent_channels"]
    if int(call_cand["email_consent"]) == 1:
        assert "Email" in elig_after["consent_channels"]
    assert "Call" not in elig_after["consent_channels"]


def test_22_import_idempotency_prevents_double_click_or_retry_duplicates(tmp_path):
    sb = tmp_path / "sb.db"
    csv_txt = get_sample_outcomes_csv(include_invalid=True)
    first = import_outcomes_csv(csv_txt, filename="same.csv", sandbox_db_path=sb)
    second = import_outcomes_csv(csv_txt, filename="same.csv", sandbox_db_path=sb)
    assert second["batch_id"] == first["batch_id"]
    assert second.get("idempotent_replay") is True
    hist = get_outcome_import_history(sandbox_db_path=sb)
    assert len(hist["batches"]) == 1
    val_reupload = validate_outcomes_csv(csv_txt, filename="same.csv", sandbox_db_path=sb)
    assert val_reupload["already_imported_file"] is True
    assert val_reupload["previous_batch_id"] == first["batch_id"]
