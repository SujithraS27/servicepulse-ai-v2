import pathlib, sqlite3, sys

db_path = pathlib.Path(r'D:\servicepulse-ai-v2-pilot-control-room\v2\db\processed\servicepulse_v2_clean.db')
print('Resolved path:', db_path)
print('Exists:', db_path.exists())
conn = sqlite3.connect(str(db_path))
cur = conn.cursor()
cur.execute('SELECT 1')
print('SELECT 1 result:', cur.fetchone())
conn.close()
