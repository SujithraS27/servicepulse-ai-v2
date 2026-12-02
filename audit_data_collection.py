"""
Checkpoint 3 Final Analytics Audit — Master Script
Runs all verification steps and records evidence.
"""
import sqlite3
import hashlib
import pathlib
import json
import sys
import os

WORKSPACE = pathlib.Path(r'D:\servicepulse-ai-v2-pilot-control-room')
DB_PATH = WORKSPACE / 'v2' / 'db' / 'processed' / 'servicepulse_v2_clean.db'
CHURN_MODEL = WORKSPACE / 'v2' / 'artifacts' / 'models' / 'churn_bundle_seed42.joblib'
TLEARNER_MODEL = WORKSPACE / 'v2' / 'artifacts' / 'models' / 't_learner_seed42.joblib'
EVIDENCE_DIR = WORKSPACE / 'audit_evidence'
SCREENSHOTS_DIR = EVIDENCE_DIR / 'screenshots'

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest().upper()

def main():
    print("=" * 60)
    print("STEP 1: Protected artifact hashes")
    print("=" * 60)
    
    for label, path in [
        ("Source DB", DB_PATH),
        ("Churn model", CHURN_MODEL),
        ("T-learner model", TLEARNER_MODEL),
    ]:
        if path.exists():
            h = sha256_file(path)
            sz = path.stat().st_size
            print(f"  {label}: {path}")
            print(f"    Size: {sz} bytes")
            print(f"    SHA-256: {h}")
        else:
            print(f"  {label}: NOT FOUND at {path}")
    
    print()
    print("=" * 60)
    print("STEP 2: Database schema inspection")
    print("=" * 60)
    
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()
    
    # List all tables
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [r[0] for r in cur.fetchall()]
    print(f"  Tables: {tables}")
    
    # Key table schemas
    for tbl in ['customers', 'contact_preference_events', 'target_windows', 
                'repair_orders', 'payments_invoices', 'service_lines',
                'appointments', 'reminders', 'reminder_responses']:
        cur.execute(f"PRAGMA table_info({tbl})")
        cols = [(r[1], r[2]) for r in cur.fetchall()]
        print(f"\n  {tbl} columns:")
        for name, typ in cols:
            print(f"    {name} ({typ})")
    
    print()
    print("=" * 60)
    print("STEP 3: Population counts")
    print("=" * 60)
    
    cur.execute("SELECT COUNT(*) FROM customers")
    total_customers = cur.fetchone()[0]
    print(f"  Total customers: {total_customers}")
    
    # Target windows
    cur.execute("SELECT COUNT(*) FROM target_windows")
    total_tw = cur.fetchone()[0]
    print(f"  Total target_windows: {total_tw}")
    
    cur.execute("SELECT COUNT(*) FROM target_windows WHERE is_mature = 1")
    mature_tw = cur.fetchone()[0]
    print(f"  Mature target_windows: {mature_tw}")
    
    cur.execute("SELECT COUNT(*) FROM target_windows WHERE is_mature = 0")
    immature_tw = cur.fetchone()[0]
    print(f"  Immature target_windows: {immature_tw}")
    
    # Split counts
    cur.execute("SELECT split, COUNT(*) FROM target_windows GROUP BY split")
    splits = cur.fetchall()
    print(f"  Splits: {splits}")
    
    cur.execute("SELECT split, COUNT(*) FROM target_windows WHERE is_mature = 1 GROUP BY split")
    mature_splits = cur.fetchall()
    print(f"  Mature splits: {mature_splits}")
    
    # Due date range
    cur.execute("SELECT MIN(due_date), MAX(due_date) FROM target_windows")
    due_range = cur.fetchone()
    print(f"  Due date range: {due_range[0]} to {due_range[1]}")
    
    # Observation date
    cur.execute("SELECT MIN(observation_date), MAX(observation_date) FROM target_windows")
    obs_range = cur.fetchone()
    print(f"  Observation date range: {obs_range[0]} to {obs_range[1]}")
    
    # Maturity boundary check: all due_date + 30 days <= 2025-07-31?
    cur.execute("""
        SELECT COUNT(*) FROM target_windows 
        WHERE date(due_date, '+30 days') > '2025-07-31'
    """)
    immature_by_calc = cur.fetchone()[0]
    print(f"  Records where due_date+30d > 2025-07-31: {immature_by_calc}")
    
    print()
    print("=" * 60)
    print("STEP 4: Opt-out analysis")
    print("=" * 60)
    
    # Contact preference events
    cur.execute("SELECT COUNT(*) FROM contact_preference_events")
    total_cpe = cur.fetchone()[0]
    print(f"  Total contact_preference_events: {total_cpe}")
    
    cur.execute("SELECT COUNT(*) FROM contact_preference_events WHERE opted_out = 1")
    opted_out_count = cur.fetchone()[0]
    print(f"  opted_out = 1: {opted_out_count}")
    
    cur.execute("SELECT COUNT(DISTINCT customer_id) FROM contact_preference_events WHERE opted_out = 1")
    opted_out_customers = cur.fetchone()[0]
    print(f"  Distinct customers with opted_out = 1: {opted_out_customers}")
    
    # Check for latest opt-out status per customer
    cur.execute("""
        SELECT COUNT(*) FROM (
            SELECT customer_id, opted_out,
                   ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY event_ts DESC) as rn
            FROM contact_preference_events
        ) WHERE rn = 1 AND opted_out = 1
    """)
    latest_opted_out = cur.fetchone()[0]
    print(f"  Customers whose latest preference is opted_out: {latest_opted_out}")
    
    # Sleeping Dog (skip=1)
    cur.execute("SELECT COUNT(*) FROM target_windows WHERE skip = 1")
    sleeping_dogs = cur.fetchone()[0]
    print(f"  Sleeping Dog (skip=1): {sleeping_dogs}")
    
    # Missing consent analysis
    cur.execute("""
        SELECT COUNT(DISTINCT c.customer_id)
        FROM customers c
        LEFT JOIN (
            SELECT customer_id, sms_consent, email_consent, call_consent, opted_out,
                   ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY event_ts DESC) as rn
            FROM contact_preference_events
        ) cp ON c.customer_id = cp.customer_id AND cp.rn = 1
        WHERE cp.customer_id IS NULL
    """)
    no_consent_record = cur.fetchone()[0]
    print(f"  Customers with no consent record: {no_consent_record}")
    
    cur.execute("""
        SELECT COUNT(*) FROM (
            SELECT customer_id, sms_consent, email_consent, call_consent,
                   ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY event_ts DESC) as rn
            FROM contact_preference_events
        ) WHERE rn = 1 AND sms_consent = 0 AND email_consent = 0 AND call_consent = 0
    """)
    all_channels_blocked = cur.fetchone()[0]
    print(f"  Customers with all channels blocked: {all_channels_blocked}")
    
    print()
    print("=" * 60)
    print("STEP 5: Completion and outcome analysis")
    print("=" * 60)
    
    # Completions by split
    cur.execute("""
        SELECT split, 
               COUNT(*) as total,
               SUM(CASE WHEN booked = 1 THEN 1 ELSE 0 END) as booked,
               SUM(CASE WHEN attended = 1 THEN 1 ELSE 0 END) as attended
        FROM target_windows 
        WHERE is_mature = 1
        GROUP BY split
    """)
    for row in cur.fetchall():
        print(f"  Split={row[0]}: total={row[1]}, booked={row[2]}, attended={row[3]}")
    
    # Completion rates
    cur.execute("""
        SELECT split,
               CAST(SUM(CASE WHEN attended = 1 THEN 1 ELSE 0 END) AS REAL) / COUNT(*) as completion_rate
        FROM target_windows 
        WHERE is_mature = 1
        GROUP BY split
    """)
    rates = {}
    for row in cur.fetchall():
        rates[row[0]] = row[1]
        print(f"  Completion rate ({row[0]}): {row[1]:.6f}")
    
    if 'policy' in rates and 'holdout' in rates:
        lift = rates['policy'] - rates['holdout']
        print(f"  Completion rate lift: {lift:.6f}")
        cur.execute("SELECT COUNT(*) FROM target_windows WHERE is_mature = 1 AND split = 'policy'")
        policy_n = cur.fetchone()[0]
        incremental = lift * policy_n
        print(f"  Estimated incremental completions: {incremental:.2f}")
        print(f"    = ({rates['policy']:.6f} - {rates['holdout']:.6f}) x {policy_n}")
    
    print()
    print("=" * 60)
    print("STEP 6: Invoice and repair-order analysis")
    print("=" * 60)
    
    # Invoice uniqueness
    cur.execute("SELECT COUNT(*) FROM payments_invoices")
    total_invoices = cur.fetchone()[0]
    cur.execute("SELECT COUNT(DISTINCT invoice_id) FROM payments_invoices")
    unique_invoices = cur.fetchone()[0]
    print(f"  Total invoices: {total_invoices}")
    print(f"  Unique invoice_ids: {unique_invoices}")
    print(f"  Duplicate invoices: {total_invoices - unique_invoices}")
    
    # Invoice-RO relationship
    cur.execute("SELECT COUNT(DISTINCT ro_id) FROM payments_invoices")
    unique_ro_in_inv = cur.fetchone()[0]
    print(f"  Unique RO IDs in invoices: {unique_ro_in_inv}")
    
    # RO status
    cur.execute("SELECT status, COUNT(*) FROM repair_orders GROUP BY status")
    ro_statuses = cur.fetchall()
    print(f"  Repair order statuses: {ro_statuses}")
    
    # Completed ROs in observation window
    cur.execute("""
        SELECT COUNT(*) FROM repair_orders 
        WHERE status = 'completed' 
        AND ro_close_ts IS NOT NULL
    """)
    completed_ros = cur.fetchone()[0]
    print(f"  Completed repair orders: {completed_ros}")
    
    # Invoice amounts for completed ROs
    cur.execute("""
        SELECT 
            COUNT(pi.invoice_id) as invoice_count,
            SUM(pi.total_paid) as total_revenue,
            AVG(pi.total_paid) as avg_revenue
        FROM payments_invoices pi
        JOIN repair_orders ro ON pi.ro_id = ro.ro_id
        WHERE ro.status = 'completed'
    """)
    inv_stats = cur.fetchone()
    print(f"  Invoices for completed ROs: count={inv_stats[0]}, total={inv_stats[1]:.2f}, avg={inv_stats[2]:.2f}")
    
    print()
    print("=" * 60)
    print("STEP 7: Sandbox database check")
    print("=" * 60)
    
    sandbox_db = WORKSPACE / 'v2' / 'db' / 'pilot_sandbox.db'
    if sandbox_db.exists():
        print(f"  Sandbox DB exists: {sandbox_db}")
        print(f"  Size: {sandbox_db.stat().st_size} bytes")
        sconn = sqlite3.connect(str(sandbox_db))
        scur = sconn.cursor()
        scur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        stables = [r[0] for r in scur.fetchall()]
        print(f"  Sandbox tables: {stables}")
        for st in stables:
            scur.execute(f"SELECT COUNT(*) FROM [{st}]")
            cnt = scur.fetchone()[0]
            print(f"    {st}: {cnt} rows")
        sconn.close()
    else:
        print(f"  Sandbox DB does NOT exist at {sandbox_db}")
    
    conn.close()
    print()
    print("=" * 60)
    print("STEP 8: Python environment")
    print("=" * 60)
    print(f"  Python executable: {sys.executable}")
    print(f"  Python version: {sys.version}")
    
    print()
    print("AUDIT DATA COLLECTION COMPLETE")

if __name__ == '__main__':
    main()
