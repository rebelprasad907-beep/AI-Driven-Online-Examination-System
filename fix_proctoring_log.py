import sqlite3

conn = sqlite3.connect("proctoring.db")
cur = conn.cursor()

cur.execute("PRAGMA table_info(proctoring_log)")
cols = [c[1] for c in cur.fetchall()]

if "student_id" not in cols:
    cur.execute(
        "ALTER TABLE proctoring_log ADD COLUMN student_id INTEGER DEFAULT 0"
    )
    print("✅ student_id column added")
else:
    print("ℹ student_id already exists")

conn.commit()
conn.close()
