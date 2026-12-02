"""Sandboxed Pilot Control Room — Checkpoint 2: Outcome Upload service.

Validates uploaded CSV rows server-side, quarantines invalid/duplicate/consent-violating
rows, computes a synthetic KPI impact preview, and commits accepted rows atomically
into `pilot_sandbox.db` (`pilot_outcomes`, `pilot_outcome_quarantine`, `pilot_import_batches`).
Never modifies `servicepulse_v2_clean.db` or existing model/recommendation tables.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from v2.backend.config import DB_PATH
from v2.backend.services.customer_service import get_customer_store
from v2.backend.services.pilot_worklist_service import _load_advisors_by_id, get_sandbox_db_path

VALID_OUTCOME_STATUSES = {"booked", "attended", "completed", "opted_out"}
VALID_CHANNELS = {"sms", "email", "call", "unknown"}
REQUIRED_FIELDS = ("customer_id", "vehicle_id", "outcome_date", "outcome_status", "dealership_id")

OUTCOME_DISCLOSURE = (
    "DEMO ONLY · SYNTHETIC DATA — This workflow simulates pilot outcome collection. "
    "No real CRM/DMS integration or customer outcomes are connected."
)


def ensure_outcome_sandbox_tables(db_path: Optional[Path] = None) -> Path:
    """Create Checkpoint 2 sandbox tables in pilot_sandbox.db if absent."""
    path = db_path or get_sandbox_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pilot_import_batches (
                batch_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                file_sha256 TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                total_rows INTEGER NOT NULL,
                accepted_count INTEGER NOT NULL,
                quarantined_count INTEGER NOT NULL,
                status TEXT NOT NULL,
                is_synthetic_demo INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pilot_outcomes (
                outcome_id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                customer_id INTEGER NOT NULL,
                vehicle_id INTEGER NOT NULL,
                outcome_date TEXT NOT NULL,
                outcome_status TEXT NOT NULL,
                channel TEXT NOT NULL,
                dealership_id INTEGER NOT NULL,
                advisor_id INTEGER NULL,
                notes TEXT NOT NULL DEFAULT '',
                dedup_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pilot_outcome_quarantine (
                quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                row_number INTEGER NOT NULL,
                record_identifier TEXT NOT NULL,
                validation_error TEXT NOT NULL,
                reason TEXT NOT NULL,
                raw_row_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_pilot_import_batches_sha256 ON pilot_import_batches(file_sha256)"
        )
        conn.commit()
    finally:
        conn.close()
    return path


@lru_cache(maxsize=1)
def _load_vehicle_owner_map() -> Dict[int, int]:
    """Map vehicle_id -> customer_id from read-only servicepulse_v2_clean.db."""
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT vehicle_id, customer_id FROM vehicles").fetchall()
    finally:
        conn.close()
    return {int(r[0]): int(r[1]) for r in rows}


def get_sample_outcomes_csv(*, include_invalid: bool = False) -> str:
    """Build a deterministic synthetic sample CSV from real synthetic customer/vehicle IDs."""
    store = get_customer_store()
    df = store.df
    elig = df[
        (df["recommended_action"] != "none")
        & (df["segment"] != "Sleeping Dogs")
        & (df["opted_out"] == 0)
        & ((df["sms_consent"] == 1) | (df["email_consent"] == 1) | (df["call_consent"] == 1))
    ].head(4)

    advisors = _load_advisors_by_id()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "customer_id",
        "vehicle_id",
        "outcome_date",
        "outcome_status",
        "channel",
        "dealership_id",
        "advisor_id",
        "notes",
    ])
    statuses = ["booked", "attended", "completed", "opted_out"]
    for i, (_, r) in enumerate(elig.iterrows()):
        cid = int(r["customer_id"])
        vid = int(r["vehicle_id"])
        did = int(r["dealership_id"])
        adv_id = next((a["advisor_id"] for a in advisors.values() if a["dealership_id"] == did), "")
        if bool((r.get("sms_consent") or 0) == 1):
            ch = "sms"
        elif bool((r.get("email_consent") or 0) == 1):
            ch = "email"
        elif bool((r.get("call_consent") or 0) == 1):
            ch = "call"
        else:
            ch = "unknown"
        st = statuses[i % len(statuses)]
        writer.writerow([cid, vid, f"2025-07-0{i + 1}", st, ch, did, adv_id, "Synthetic sample outcome (demo only)"])

    if include_invalid and len(elig) > 0:
        r0 = elig.iloc[0]
        writer.writerow([int(r0["customer_id"]), int(r0["vehicle_id"]), "not-a-date", "completed", "sms", int(r0["dealership_id"]), "", "Synthetic invalid date test row"])
        writer.writerow([9999999, 9999999, "2025-07-05", "booked", "sms", 1, "", "Synthetic unknown customer test row"])

    return buf.getvalue()


def _parse_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def _is_valid_iso_date(val: str) -> bool:
    s = val.strip()
    if len(s) != 10:
        return False
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _load_existing_dedup_keys(db_path: Path) -> set[str]:
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        rows = conn.execute("SELECT dedup_key FROM pilot_outcomes").fetchall()
    finally:
        conn.close()
    return {str(r[0]) for r in rows}


def _compute_kpi_preview(
    accepted_rows: List[Dict[str, Any]],
    quarantined_count: int,
    total_rows: int,
    db_path: Path,
) -> Dict[str, Any]:
    """Compute synthetic KPI impact preview without claiming measured revenue or causal uplift."""
    store = get_customer_store()
    n_customers = int(len(store.df))
    base_opt_outs = int((store.df["opted_out"] == 1).sum())

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        prior_total = int(conn.execute("SELECT COUNT(*) FROM pilot_outcomes").fetchone()[0])
        prior_opt_cids = {
            int(r[0])
            for r in conn.execute("SELECT DISTINCT customer_id FROM pilot_outcomes WHERE outcome_status = 'opted_out'").fetchall()
        }
    finally:
        conn.close()

    dist = {st: 0 for st in sorted(VALID_OUTCOME_STATUSES)}
    new_opt_cids: set[int] = set()
    for row in accepted_rows:
        st = row["outcome_status"]
        dist[st] = dist.get(st, 0) + 1
        if st == "opted_out":
            new_opt_cids.add(int(row["customer_id"]))

    base_opt_cids = set(store.df.loc[store.df["opted_out"] == 1, "customer_id"].astype(int).tolist())
    projected_opt_cids = base_opt_cids | prior_opt_cids | new_opt_cids
    projected_opt_rate = round(100.0 * len(projected_opt_cids) / max(1, n_customers), 2)

    return {
        "preview_disclaimer": "Synthetic / Demo Preview — Not measured business impact; no revenue or causal uplift calculated.",
        "existing_baseline": {
            "total_customers": n_customers,
            "baseline_opted_out_customers": base_opt_outs,
            "baseline_opt_out_rate_pct": round(100.0 * base_opt_outs / max(1, n_customers), 2),
            "prior_sandbox_outcomes_count": prior_total,
        },
        "uploaded_synthetic_outcomes": {
            "total_uploaded_rows": total_rows,
            "valid_record_count": len(accepted_rows),
            "quarantined_record_count": quarantined_count,
            "booked_count": dist["booked"],
            "attended_count": dist["attended"],
            "completed_count": dist["completed"],
            "opted_out_count": dist["opted_out"],
            "outcome_distribution": dist,
        },
        "projected_sandbox_totals": {
            "projected_sandbox_outcomes_count": prior_total + len(accepted_rows),
            "projected_opted_out_customers": len(projected_opt_cids),
            "projected_opt_out_rate_pct": projected_opt_rate,
        },
    }


def validate_outcomes_csv(
    csv_text: str,
    *,
    filename: str = "uploaded_outcomes.csv",
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate uploaded CSV rows server-side without writing any accepted rows."""
    path = ensure_outcome_sandbox_tables(sandbox_db_path)
    text = (csv_text or "").strip()
    if not text:
        raise ValueError("Uploaded CSV content is empty.")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV header row is missing.")

    norm_fields = [f.strip() for f in reader.fieldnames if f]
    missing_headers = [c for c in REQUIRED_FIELDS if c not in norm_fields]
    if missing_headers:
        raise ValueError(f"Missing required CSV column(s): {', '.join(missing_headers)}")

    store = get_customer_store()
    vehicle_owners = _load_vehicle_owner_map()
    advisors = _load_advisors_by_id()
    existing_dedup = _load_existing_dedup_keys(path)

    file_hash = hashlib.sha256(csv_text.encode("utf-8")).hexdigest().upper()
    conn_chk = sqlite3.connect(str(path), timeout=15.0)
    try:
        prev_batch_row = conn_chk.execute(
            "SELECT batch_id FROM pilot_import_batches WHERE file_sha256 = ? LIMIT 1",
            (file_hash,),
        ).fetchone()
        sb_opt_rows = conn_chk.execute(
            "SELECT customer_id, LOWER(COALESCE(channel, 'unknown')) FROM pilot_outcomes WHERE outcome_status = 'opted_out'"
        ).fetchall()
    finally:
        conn_chk.close()
    previous_batch_id = str(prev_batch_row[0]) if prev_batch_row else None
    sandbox_opt_outs: Dict[int, set[str]] = {}
    for s_cid, s_ch in sb_opt_rows:
        sandbox_opt_outs.setdefault(int(s_cid), set()).add(str(s_ch or "unknown").strip().lower() or "unknown")

    seen_in_file: set[str] = set()
    accepted_rows: List[Dict[str, Any]] = []
    quarantined_rows: List[Dict[str, Any]] = []

    raw_rows = list(reader)
    if len(raw_rows) == 0:
        raise ValueError("CSV contains a header but zero data rows.")

    for idx, raw in enumerate(raw_rows, start=2):
        clean_raw = {str(k).strip(): ("" if v is None else str(v).strip()) for k, v in raw.items() if k is not None}
        cid_raw = clean_raw.get("customer_id", "")
        rec_id = cid_raw or f"row_{idx}"

        errors: List[str] = []
        missing_vals = [f for f in REQUIRED_FIELDS if not clean_raw.get(f, "")]
        if missing_vals:
            errors.append(f"missing_required_fields: {', '.join(missing_vals)}")

        cid = _parse_int(cid_raw)
        vid = _parse_int(clean_raw.get("vehicle_id"))
        did = _parse_int(clean_raw.get("dealership_id"))
        adv_raw = clean_raw.get("advisor_id", "")
        adv_id = _parse_int(adv_raw) if adv_raw else None

        if cid_raw and cid is None:
            errors.append("invalid_integer: customer_id")
        if clean_raw.get("vehicle_id") and vid is None:
            errors.append("invalid_integer: vehicle_id")
        if clean_raw.get("dealership_id") and did is None:
            errors.append("invalid_integer: dealership_id")
        if adv_raw and adv_id is None:
            errors.append("invalid_integer: advisor_id")

        out_date = clean_raw.get("outcome_date", "")
        if out_date and not _is_valid_iso_date(out_date):
            errors.append(f"invalid_date: {out_date}")

        out_status = clean_raw.get("outcome_status", "").lower()
        if out_status and out_status not in VALID_OUTCOME_STATUSES:
            errors.append(f"unknown_outcome_status: {out_status}")

        channel = (clean_raw.get("channel") or "unknown").lower()
        if channel not in VALID_CHANNELS:
            errors.append(f"invalid_channel: {channel}")

        if cid is not None:
            cust_idx = store.by_cid.get(cid)
            if cust_idx is None:
                errors.append(f"unknown_customer_id: {cid}")
            else:
                cust_row = store.df.iloc[cust_idx]
                if vid is not None:
                    owner = vehicle_owners.get(vid)
                    if owner is None or owner != cid:
                        errors.append(f"customer_vehicle_mismatch: vehicle {vid} does not belong to customer {cid}")
                cust_did = int(cust_row["dealership_id"])
                if did is not None and did != cust_did:
                    errors.append(f"customer_dealership_mismatch: customer {cid} belongs to dealership {cust_did}, not {did}")

                # Consent & opt-out checks for non-opt-out outreach outcomes
                if out_status in VALID_OUTCOME_STATUSES and out_status != "opted_out":
                    if bool((cust_row.get("opted_out") or 0) == 1):
                        errors.append("opt_out_violation: customer is opted_out")
                    sb_chans = sandbox_opt_outs.get(cid, set())
                    if "unknown" in sb_chans:
                        errors.append("opt_out_violation: customer opted out in sandbox")
                    elif channel in sb_chans:
                        errors.append(f"opt_out_violation: customer opted out of {channel} in sandbox")
                    if str(cust_row["segment"]) == "Sleeping Dogs":
                        errors.append("sleeping_dog_violation: customer is in Sleeping Dogs suppression")
                    if channel == "sms" and not bool((cust_row.get("sms_consent") or 0) == 1):
                        errors.append("consent_violation: missing SMS consent")
                    elif channel == "email" and not bool((cust_row.get("email_consent") or 0) == 1):
                        errors.append("consent_violation: missing Email consent")
                    elif channel == "call" and not bool((cust_row.get("call_consent") or 0) == 1):
                        errors.append("consent_violation: missing Call consent")

        if adv_id is not None:
            adv_info = advisors.get(adv_id)
            if adv_info is None:
                errors.append(f"unknown_advisor_id: {adv_id}")
            elif did is not None and int(adv_info["dealership_id"]) != did:
                errors.append(f"advisor_dealership_mismatch: advisor {adv_id} belongs to dealership {adv_info['dealership_id']}, not {did}")

        dedup_key = f"{cid}|{vid}|{out_date}|{out_status}"
        if not errors:
            if dedup_key in seen_in_file:
                errors.append("duplicate_in_file: identical (customer_id, vehicle_id, outcome_date, outcome_status)")
            elif dedup_key in existing_dedup:
                errors.append("duplicate_existing_outcome: already imported in sandbox")

        if errors:
            quarantined_rows.append({
                "row_number": idx,
                "record_identifier": rec_id,
                "validation_error": errors[0],
                "reason": "; ".join(errors),
                "raw_row": clean_raw,
            })
        else:
            seen_in_file.add(dedup_key)
            accepted_rows.append({
                "row_number": idx,
                "customer_id": cid,
                "vehicle_id": vid,
                "outcome_date": out_date,
                "outcome_status": out_status,
                "channel": channel,
                "dealership_id": did,
                "advisor_id": adv_id,
                "notes": clean_raw.get("notes", "")[:300],
                "dedup_key": dedup_key,
            })

    kpi_preview = _compute_kpi_preview(accepted_rows, len(quarantined_rows), len(raw_rows), path)
    return {
        "disclosure": OUTCOME_DISCLOSURE,
        "filename": Path(filename).name,
        "already_imported_file": previous_batch_id is not None,
        "previous_batch_id": previous_batch_id,
        "total_rows": len(raw_rows),
        "valid_count": len(accepted_rows),
        "quarantined_count": len(quarantined_rows),
        "valid_records_preview": accepted_rows[:25],
        "accepted_records": accepted_rows,
        "quarantined_records": quarantined_rows,
        "kpi_preview": kpi_preview,
    }


def import_outcomes_csv(
    csv_text: str,
    *,
    filename: str = "uploaded_outcomes.csv",
    sandbox_db_path: Optional[Path] = None,
    _force_fail_after_insert: bool = False,
) -> Dict[str, Any]:
    """Revalidate CSV server-side and atomically commit accepted + quarantined rows to pilot_sandbox.db."""
    validation = validate_outcomes_csv(csv_text, filename=filename, sandbox_db_path=sandbox_db_path)
    path = ensure_outcome_sandbox_tables(sandbox_db_path)

    accepted = validation["accepted_records"]
    quarantined = validation["quarantined_records"]
    safe_name = Path(filename).name
    file_hash = hashlib.sha256(csv_text.encode("utf-8")).hexdigest().upper()
    now_iso = datetime.now(timezone.utc).isoformat()
    batch_id = f"BATCH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    status = "committed" if len(accepted) > 0 else "quarantined_only"

    conn = sqlite3.connect(str(path), isolation_level=None, timeout=15.0)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing_batch = conn.execute(
            """
            SELECT batch_id, filename, imported_at, total_rows, accepted_count, quarantined_count, status
            FROM pilot_import_batches
            WHERE file_sha256 = ?
            LIMIT 1
            """,
            (file_hash,),
        ).fetchone()
        if existing_batch is not None:
            conn.execute("ROLLBACK")
            return {
                "disclosure": OUTCOME_DISCLOSURE,
                "batch_id": str(existing_batch[0]),
                "filename": str(existing_batch[1]),
                "imported_at": str(existing_batch[2]),
                "total_rows": int(existing_batch[3]),
                "accepted_count": 0,
                "quarantined_count": 0,
                "original_accepted_count": int(existing_batch[4]),
                "original_quarantined_count": int(existing_batch[5]),
                "status": "idempotent_replay",
                "sandbox_only": True,
                "idempotent_replay": True,
                "kpi_preview": validation["kpi_preview"],
            }
        conn.execute(
            """
            INSERT INTO pilot_import_batches
                (batch_id, filename, file_sha256, imported_at, total_rows, accepted_count, quarantined_count, status, is_synthetic_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (batch_id, safe_name, file_hash, now_iso, validation["total_rows"], len(accepted), len(quarantined), status),
        )
        for row in accepted:
            conn.execute(
                """
                INSERT INTO pilot_outcomes
                    (batch_id, customer_id, vehicle_id, outcome_date, outcome_status, channel, dealership_id, advisor_id, notes, dedup_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    row["customer_id"],
                    row["vehicle_id"],
                    row["outcome_date"],
                    row["outcome_status"],
                    row["channel"],
                    row["dealership_id"],
                    row["advisor_id"],
                    row["notes"],
                    row["dedup_key"],
                    now_iso,
                ),
            )
        if _force_fail_after_insert:
            raise RuntimeError("Simulated transaction failure for rollback verification")
        for q in quarantined:
            conn.execute(
                """
                INSERT INTO pilot_outcome_quarantine
                    (batch_id, row_number, record_identifier, validation_error, reason, raw_row_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    q["row_number"],
                    q["record_identifier"],
                    q["validation_error"],
                    q["reason"],
                    json.dumps(q["raw_row"]),
                    now_iso,
                ),
            )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    return {
        "disclosure": OUTCOME_DISCLOSURE,
        "batch_id": batch_id,
        "filename": safe_name,
        "imported_at": now_iso,
        "status": status,
        "total_rows": validation["total_rows"],
        "accepted_count": len(accepted),
        "quarantined_count": len(quarantined),
        "sandbox_only": True,
        "kpi_preview": validation["kpi_preview"],
    }


def get_outcome_import_history(sandbox_db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return prior sandbox import batches without exposing filesystem paths."""
    path = ensure_outcome_sandbox_tables(sandbox_db_path)
    conn = sqlite3.connect(str(path), timeout=15.0)
    try:
        rows = conn.execute(
            """
            SELECT batch_id, filename, imported_at, total_rows, accepted_count, quarantined_count, status, is_synthetic_demo
            FROM pilot_import_batches
            ORDER BY imported_at DESC
            """
        ).fetchall()
    finally:
        conn.close()
    batches = [
        {
            "batch_id": str(r[0]),
            "filename": str(r[1]),
            "imported_at": str(r[2]),
            "total_rows": int(r[3]),
            "accepted_count": int(r[4]),
            "quarantined_count": int(r[5]),
            "status": str(r[6]),
            "is_synthetic_demo": bool(r[7]),
        }
        for r in rows
    ]
    return {"disclosure": OUTCOME_DISCLOSURE, "batches": batches}


def get_outcome_batch_detail(batch_id: str, sandbox_db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Return batch metadata and quarantined validation report for a specific batch_id."""
    path = ensure_outcome_sandbox_tables(sandbox_db_path)
    conn = sqlite3.connect(str(path), timeout=15.0)
    try:
        b_row = conn.execute(
            """
            SELECT batch_id, filename, file_sha256, imported_at, total_rows, accepted_count, quarantined_count, status
            FROM pilot_import_batches
            WHERE batch_id = ?
            """,
            (batch_id,),
        ).fetchone()
        if b_row is None:
            return None
        q_rows = conn.execute(
            """
            SELECT row_number, record_identifier, validation_error, reason
            FROM pilot_outcome_quarantine
            WHERE batch_id = ?
            ORDER BY row_number
            """,
            (batch_id,),
        ).fetchall()
    finally:
        conn.close()

    return {
        "batch_id": str(b_row[0]),
        "filename": str(b_row[1]),
        "file_sha256": str(b_row[2]),
        "imported_at": str(b_row[3]),
        "total_rows": int(b_row[4]),
        "accepted_count": int(b_row[5]),
        "quarantined_count": int(b_row[6]),
        "status": str(b_row[7]),
        "quarantined_records": [
            {
                "row_number": int(q[0]),
                "record_identifier": str(q[1]),
                "validation_error": str(q[2]),
                "reason": str(q[3]),
            }
            for q in q_rows
        ],
    }


def reset_outcomes_sandbox(sandbox_db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Clear only sandboxed outcome tables; never touches servicepulse_v2_clean.db."""
    path = ensure_outcome_sandbox_tables(sandbox_db_path)
    conn = sqlite3.connect(str(path), timeout=15.0)
    try:
        c1 = conn.execute("DELETE FROM pilot_outcomes").rowcount
        c2 = conn.execute("DELETE FROM pilot_outcome_quarantine").rowcount
        c3 = conn.execute("DELETE FROM pilot_import_batches").rowcount
        conn.commit()
    finally:
        conn.close()
    return {
        "reset": True,
        "cleared_outcomes": int(c1 or 0),
        "cleared_quarantine": int(c2 or 0),
        "cleared_batches": int(c3 or 0),
        "sandbox_only": True,
    }
