import sqlite3
import os
from datetime import datetime
from threading import Lock

# =====================================================
# DATABASE PATH
# =====================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "proctoring.db")

# =====================================================
# GLOBAL STATE (THREAD SAFE)
# =====================================================

_state_lock = Lock()

violation_state = {
    "no_face": False,
    "multiple_faces": False,
    "tab_switches": 0
}

# =====================================================
# DATABASE CONNECTION
# =====================================================

def get_connection():
    return sqlite3.connect(DB_NAME)


# =====================================================
# DATABASE INITIALIZATION
# =====================================================

def init_db():

    conn = get_connection()
    cursor = conn.cursor()

    # ================= USERS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        registration_id TEXT UNIQUE,
        full_name TEXT,
        phone TEXT,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT CHECK(role IN ('admin','teacher','student')) NOT NULL,
        status TEXT DEFAULT 'pending',
        approved_by INTEGER
    )
    """)

    # ================= EXAMS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        duration INTEGER,
        status TEXT
    )
    """)

    # ================= QUESTIONS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER,
        question TEXT,
        option_a TEXT,
        option_b TEXT,
        option_c TEXT,
        option_d TEXT,
        correct_option TEXT
    )
    """)

    # ================= ANSWERS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER,
        question_id INTEGER,
        selected_option TEXT
    )
    """)

    # ================= PROCTORING LOG =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS proctoring_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER,
        face_count INTEGER,
        no_face INTEGER,
        multi_face INTEGER,
        tab_switches INTEGER,
        score INTEGER,
        status TEXT,
        screenshot TEXT,
        timestamp TEXT
    )
    """)

    # ================= CHEATING LOGS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS cheating_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER,
        exam_id INTEGER,
        event TEXT,
        screenshot TEXT,
        timestamp TEXT
    )
    """)

    # ================= EXAM RESULTS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS exam_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER,
        exam_id INTEGER,
        total_marks REAL,
        detailed_result TEXT,
        evaluated_at TEXT
    )
    """)

    # ================= STUDY MATERIALS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS study_materials (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        file_path TEXT,
        uploaded_by INTEGER,
        uploaded_at TEXT
    )
    """)

    # ================= LIVE CLASSES =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS live_classes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        meet_link TEXT NOT NULL,
        teacher_id INTEGER,
        status TEXT DEFAULT 'live',
        started_at TEXT,
        ended_at TEXT
    )
    """)

    # ================= CLASS ATTENDANCE =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS class_attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER,
        student_id INTEGER,
        joined_at TEXT,
        left_at TEXT
    )
    """)

    # ================= CLASS RECORDINGS =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS class_recordings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER,
        title TEXT,
        file_path TEXT,
        uploaded_at TEXT
    )
    """)

    # ================= LIVE CHAT =================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS class_chat (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER,
        sender_id INTEGER,
        message TEXT,
        sent_at TEXT
    )
    """)

    # ================= PERFORMANCE INDEXES =================

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_questions_exam ON questions(exam_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_exam ON exam_results(exam_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_proctoring_student ON proctoring_log(student_id)")

    conn.commit()
    conn.close()


# =====================================================
# FACE STATUS UPDATE
# =====================================================

def update_face_status(face_count):

    with _state_lock:

        violation_state["no_face"] = (face_count == 0)
        violation_state["multiple_faces"] = (face_count > 1)


# =====================================================
# TAB SWITCH TRACKING
# =====================================================

def increment_tab_switch():

    with _state_lock:
        violation_state["tab_switches"] += 1


# =====================================================
# GET CURRENT STATE
# =====================================================

def get_violation_state():

    with _state_lock:
        return violation_state.copy()


# =====================================================
# CHEATING SCORE CALCULATION
# =====================================================

def calculate_cheating_score(tab_switches, no_face, multi_face):

    score = 0

    if tab_switches >= 5:
        score += 40
    elif tab_switches >= 3:
        score += 25

    if no_face:
        score += 40

    if multi_face:
        score += 50

    if score >= 80:
        status = "Cheating"
    elif score >= 40:
        status = "Suspicious"
    else:
        status = "Normal"

    return status, score


# =====================================================
# LOG CURRENT STATE
# =====================================================

def log_current_state(student_id, face_count, screenshot=None):

    state = get_violation_state()

    status, score = calculate_cheating_score(
        state["tab_switches"],
        state["no_face"],
        state["multiple_faces"]
    )

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
    INSERT INTO proctoring_log
    (student_id, face_count, no_face, multi_face,
     tab_switches, score, status, screenshot, timestamp)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (

        student_id,
        face_count,
        int(state["no_face"]),
        int(state["multiple_faces"]),
        state["tab_switches"],
        score,
        status,
        screenshot,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    ))

    conn.commit()
    conn.close()

    return status, score


# =====================================================
# LOG CHEATING EVENT
# =====================================================

def log_cheating_event(student_id, exam_id, event, screenshot=None):

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
    INSERT INTO cheating_logs
    (student_id, exam_id, event, screenshot, timestamp)
    VALUES (?, ?, ?, ?, ?)
    """, (

        student_id,
        exam_id,
        event,
        screenshot,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    ))

    conn.commit()
    conn.close()


# =====================================================
# RESET STATE
# =====================================================

def reset_violation_state():

    with _state_lock:

        violation_state["no_face"] = False
        violation_state["multiple_faces"] = False
        violation_state["tab_switches"] = 0