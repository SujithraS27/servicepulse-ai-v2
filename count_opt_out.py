import sqlite3, pathlib, sys

def main():
    db_path = pathlib.Path(r'D:\servicepulse-ai-v2-pilot-control-room\v2\db\processed\servicepulse_v2_clean.db')
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM customers WHERE opt_out = 1')
    count = cur.fetchone()[0]
    print('opt_out_count', count)
    conn.close()

if __name__ == '__main__':
    main()
