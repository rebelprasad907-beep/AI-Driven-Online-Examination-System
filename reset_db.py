import sqlite3

conn = sqlite3.connect("proctoring.db")
cursor = conn.cursor()

cursor.execute("DROP TABLE IF EXISTS proctoring_log")

conn.commit()
conn.close()

print("✅ Old table removed")
