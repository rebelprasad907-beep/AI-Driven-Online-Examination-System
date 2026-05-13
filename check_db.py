import sqlite3

conn = sqlite3.connect("proctoring.db")
cur = conn.cursor()

print("\n--- USERS TABLE ---")
for row in cur.execute("SELECT id, email, role, status FROM users"):
    print(row)

conn.close()
