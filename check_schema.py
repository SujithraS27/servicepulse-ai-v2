"""Check actual DB schema for customers table and what columns the features CSV provides."""
import sqlite3
import gzip
import pathlib

DB = pathlib.Path(r'D:\servicepulse-ai-v2-pilot-control-room\v2\db\processed\servicepulse_v2_clean.db')
FEAT = pathlib.Path(r'D:\servicepulse-ai-v2-pilot-control-room\v2\artifacts\features\features_v2.csv.gz')

conn = sqlite3.connect(str(DB))
cur = conn.cursor()

print("=== customers table columns ===")
cur.execute("PRAGMA table_info(customers)")
for r in cur.fetchall():
    print(f"  {r[1]} ({r[2]})")

print("\n=== vehicles table columns ===")
cur.execute("PRAGMA table_info(vehicles)")
for r in cur.fetchall():
    print(f"  {r[1]} ({r[2]})")

print("\n=== dealerships table columns ===")
cur.execute("PRAGMA table_info(dealerships)")
for r in cur.fetchall():
    print(f"  {r[1]} ({r[2]})")

print("\n=== contact_preference_events table columns ===")
cur.execute("PRAGMA table_info(contact_preference_events)")
for r in cur.fetchall():
    print(f"  {r[1]} ({r[2]})")

print("\n=== Features CSV columns (first 5 rows) ===")
import pandas as pd
with gzip.open(str(FEAT), 'rt', encoding='utf-8') as gz:
    feat_df = pd.read_csv(gz, nrows=5)
print(f"  Columns: {list(feat_df.columns)}")
print(f"  Shape: {feat_df.shape}")

# Check key columns
key_cols = ['customer_id', 'vehicle_id', 'dealership_id', 'observation_date', 
            'due_date', 'is_mature', 'tw_id']
for c in key_cols:
    if c in feat_df.columns:
        print(f"  {c}: {feat_df[c].iloc[0]}")
    else:
        print(f"  {c}: NOT IN FEATURES")

# Count total features rows
with gzip.open(str(FEAT), 'rt', encoding='utf-8') as gz:
    full_feat = pd.read_csv(gz)
print(f"\n  Total feature rows: {len(full_feat)}")
print(f"  Mature rows: {(full_feat['is_mature'] == 1).sum()}")
print(f"  Unique customers: {full_feat['customer_id'].nunique()}")
print(f"  Due date range: {full_feat['due_date'].min()} to {full_feat['due_date'].max()}")

conn.close()
