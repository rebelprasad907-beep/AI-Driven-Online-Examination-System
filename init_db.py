import sqlite3

conn = sqlite3.connect("proctoring.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS proctoring_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    face_count INTEGER,
    no_face INTEGER,
    multi_face INTEGER,
    timestamp TEXT
)
""")

conn.commit()
conn.close()

print("✅ proctoring_log table created successfully")
