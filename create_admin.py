import sqlite3
from werkzeug.security import generate_password_hash

DB_NAME = "proctoring.db"

def create_admin():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # Ensure users table exists
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT CHECK(role IN ('admin','teacher','student')) NOT NULL,
        status TEXT DEFAULT 'pending',
        approved_by INTEGER,
        security_answer TEXT
    )
    """)

    cursor.execute("""
    INSERT OR IGNORE INTO users
    (email, password, role, status)
    VALUES (?, ?, ?, ?)
    """, (
        "prasad@gmail.com",
        generate_password_hash("deviprasad"),
        "admin",
        "approved"
    ))

    conn.commit()

    cursor.execute(
        "SELECT id FROM users WHERE email=?",
        ("prasad@gmail.com",)
    )
    admin = cursor.fetchone()

    conn.close()

    if admin:
        print("✅ Admin account is ready")
        print("📧 Email: prasad@gmail.com")
        print("🔑 Password: deviprasad")
    else:
        print("❌ Admin creation failed")

if __name__ == "__main__":
    create_admin()

