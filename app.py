from flask import (
    Flask, render_template, request,
    jsonify, abort, redirect, session, send_from_directory
)

import sqlite3
import threading
import os
import random
from datetime import datetime

from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

from flask_mail import Mail, Message

import cheating_engine
from cheating_engine import reset_violation_state, increment_tab_switch, get_violation_state
from live_detection import start_face_detection, stop_face_detection  
from ai_evaluator import evaluate_answer
from ai_pdf_evaluator import evaluate_pdf_answers

# =====================================================
# APP CONFIG
# =====================================================

app = Flask(__name__)
app.secret_key = "ai_exam_secret_key"


# =====================================================
# EMAIL CONFIG (OTP RESET)
# =====================================================

app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USE_SSL'] = False

app.config['MAIL_USERNAME'] = 'prasadsaaho100@gmail.com'
app.config['MAIL_PASSWORD'] = 'ebslesqbcsnbhhuh'

mail = Mail(app)

# store OTP temporarily
otp_store = {}


# =====================================================
# PATHS
# =====================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
MATERIAL_DIR = os.path.join(UPLOAD_DIR, "study_materials")

os.makedirs(MATERIAL_DIR, exist_ok=True)


# =====================================================
# DATABASE
# =====================================================

cheating_engine.init_db()
DB_NAME = cheating_engine.DB_NAME
print("DB PATH:", DB_NAME)

def get_db():
    return sqlite3.connect(DB_NAME)
    print("DB PATH:", DB_NAME)

# =====================================================
# FACE DETECTION
# =====================================================

# =====================================================
# FACE DETECTION CONTROL
# =====================================================

face_detection_thread = None
face_detection_running = False
face_detection_lock = threading.Lock()


def start_face_detection_if_needed():

    global face_detection_thread
    global face_detection_running

    with face_detection_lock:

        if not face_detection_running:

            face_detection_running = True

            face_detection_thread = threading.Thread(
                target=start_face_detection,
                daemon=True
            )

            face_detection_thread.start()


def stop_face_detection_safe():

    global face_detection_running

    with face_detection_lock:

        if face_detection_running:

            stop_face_detection()
            face_detection_running = False   

# =====================================================
# ROLE GUARDS
# =====================================================

def admin_required():
    if session.get("role") != "admin":
        abort(403)


def teacher_required():
    if session.get("role") != "teacher":
        abort(403)


def student_required():
    if session.get("role") != "student":
        abort(403)


# =====================================================
# LOGIN
# =====================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        conn = get_db()
        cur = conn.cursor()

        cur.execute(
            "SELECT id,password,role,status,full_name FROM users WHERE email=?",
            (request.form["email"],)
        )

        user = cur.fetchone()
        conn.close()

        if not user or not check_password_hash(user[1], request.form["password"]):
            return render_template("login.html", error="Invalid credentials")

        if user[3] != "approved":
            return render_template("login.html", error="Account not approved yet")

        session["user_id"] = user[0]
        session["role"] = user[2]
        session["full_name"] = user[4]

        return redirect(f"/{user[2]}")

    return render_template("login.html")


# =====================================================
# REGISTER
# =====================================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        registration_id = request.form["registration_id"]
        full_name = request.form["full_name"]
        phone = request.form["phone"]
        email = request.form["email"]
        password = generate_password_hash(request.form["password"])
        role = request.form["role"]

        status = "pending"

        conn = get_db()
        cur = conn.cursor()

        try:

            cur.execute("""
            INSERT INTO users
            (registration_id,full_name,phone,email,password,role,status)
            VALUES (?,?,?,?,?,?,?)
            """, (
                registration_id,
                full_name,
                phone,
                email,
                password,
                role,
                status
            ))

            conn.commit()

        except sqlite3.IntegrityError:

            return render_template(
                "register.html",
                error="Email or Registration ID already exists"
            )

        finally:
            conn.close()

        return redirect("/login")

    return render_template("register.html")


# =====================================================
# FORGOT PASSWORD
# =====================================================

@app.route("/forgot-password", methods=["GET","POST"])
def forgot_password():

    if request.method == "POST":

        email = request.form["email"]

        conn = get_db()
        cur = conn.cursor()

        cur.execute("SELECT id FROM users WHERE email=?", (email,))
        user = cur.fetchone()

        conn.close()

        if not user:
            return render_template("forgot_password.html", error="Email not found")

        otp = str(random.randint(100000,999999))
        otp_store[email] = {
    "otp": otp,
    "time": datetime.now()
}

        msg = Message(
            "Password Reset OTP",
            sender=app.config['MAIL_USERNAME'],
            recipients=[email]
        )

        msg.body = f"Your OTP for password reset is: {otp}"

        mail.send(msg)

        return redirect(f"/verify-otp?email={email}")

    return render_template("forgot_password.html")


# =====================================================
# VERIFY OTP
# =====================================================

@app.route("/verify-otp", methods=["GET","POST"])
def verify_otp():

    email = request.args.get("email")

    if request.method == "POST":

        entered_otp = request.form["otp"]

        data = otp_store.get(email)

        if not data:
            return render_template("verify_otp.html", error="OTP expired", email=email)

        stored_otp = data["otp"]
        otp_time = data["time"]

        # OTP expires after 2 minutes
        if (datetime.now() - otp_time).seconds > 120:
            otp_store.pop(email, None)
            return render_template("verify_otp.html", error="OTP expired", email=email)

        if entered_otp == stored_otp:
            otp_store.pop(email, None)
            return redirect(f"/reset-password?email={email}")
        else:
            return render_template("verify_otp.html", error="Invalid OTP", email=email)

    return render_template("verify_otp.html", email=email)


# =====================================================
# RESET PASSWORD
# =====================================================

@app.route("/reset-password", methods=["GET","POST"])
def reset_password():

    email = request.args.get("email")

    if request.method == "POST":

        new_password = generate_password_hash(request.form["password"])

        conn = get_db()
        cur = conn.cursor()

        cur.execute(
            "UPDATE users SET password=? WHERE email=?",
            (new_password,email)
        )

        conn.commit()
        conn.close()

        otp_store.pop(email,None)

        return redirect("/login")

    return render_template("reset_password.html", email=email)


# =====================================================
# LOGOUT
# =====================================================

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# =====================================================
# ADMIN DASHBOARD
# =====================================================

@app.route("/admin")
def admin_dashboard():

    admin_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    SELECT id,registration_id,full_name,email,phone
    FROM users
    WHERE role='teacher' AND status='pending'
    """)
    pending_teachers = cur.fetchall()

    cur.execute("""
    SELECT id,registration_id,full_name,email,phone,status
    FROM users
    WHERE role='teacher'
    """)
    teachers = cur.fetchall()

    cur.execute("""
    SELECT id,registration_id,full_name,email,phone,status
    FROM users
    WHERE role='student'
    """)
    students = cur.fetchall()

    conn.close()

    return render_template(
        "admin_dashboard.html",
        pending_teachers=pending_teachers,
        teachers=teachers,
        students=students
    )


@app.route("/admin/approve/<int:user_id>")
def admin_approve_teacher(user_id):

    admin_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("UPDATE users SET status='approved' WHERE id=?", (user_id,))
    conn.commit()
    conn.close()

    return redirect("/admin")


@app.route("/admin/reject/<int:user_id>")
def admin_reject_teacher(user_id):

    admin_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("UPDATE users SET status='rejected' WHERE id=?", (user_id,))
    conn.commit()
    conn.close()

    return redirect("/admin")
# =====================================================
# ADMIN DELETE USER
# =====================================================

@app.route("/admin/delete_user/<int:user_id>")
def admin_delete_user(user_id):

    admin_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("DELETE FROM users WHERE id=?", (user_id,))

    conn.commit()
    conn.close()

    return redirect("/admin")



# =====================================================
# TEACHER DASHBOARD
# =====================================================

@app.route("/teacher")
def teacher_dashboard():

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    # ================= STUDENTS =================
    cur.execute("""
    SELECT id,registration_id,full_name,email
    FROM users
    WHERE role='student' AND status='pending'
    """)
    students = cur.fetchall()

    # ================= EXAMS =================
    cur.execute("SELECT * FROM exams ORDER BY id DESC")
    exams = cur.fetchall()

    # ================= MATERIALS =================
    cur.execute("""
    SELECT id,title,description,file_path,uploaded_at
    FROM study_materials
    ORDER BY uploaded_at DESC
    """)
    materials = cur.fetchall()

    # ================= LIVE CLASS =================
    cur.execute("SELECT * FROM live_classes WHERE status='Live' LIMIT 1")
    live_class = cur.fetchone()

    # ================= ATTENDANCE =================
    try:
        cur.execute("""
        SELECT u.full_name, a.join_time, a.leave_time
        FROM class_attendance a
        JOIN users u ON u.id = a.student_id
        """)
        attendance = cur.fetchall()
    except:
        attendance = []

    # ================= CHAT =================
    try:
        cur.execute("""
        SELECT sender,message,time 
        FROM class_chat 
        ORDER BY id DESC
        """)
        chats = cur.fetchall()
    except:
        chats = []

    # ================= 🔴 PROCTORING REPORT =================
    try:
        cur.execute("""
        SELECT face_count, no_face, multi_face, tab_switches, status, timestamp
        FROM proctoring_log
        ORDER BY timestamp DESC
        LIMIT 50
        """)
        proctoring_logs = cur.fetchall()
    except:
        proctoring_logs = []

    conn.close()

    return render_template(
        "teacher.html",
        students=students,
        exams=exams,
        materials=materials,
        live_class=live_class,
        attendance=attendance,
        chats=chats,
        proctoring_logs=proctoring_logs   # 🔴 ADD THIS
    )
# =====================================================
# TEACHER APPROVE STUDENT
# =====================================================

@app.route("/teacher/approve_student/<int:user_id>")
def teacher_approve_student(user_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("UPDATE users SET status='approved' WHERE id=?", (user_id,))
    conn.commit()
    conn.close()

    return redirect("/teacher")


@app.route("/teacher/reject_student/<int:user_id>")
def teacher_reject_student(user_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("UPDATE users SET status='rejected' WHERE id=?", (user_id,))
    conn.commit()
    conn.close()

    return redirect("/teacher")


# =====================================================
# CREATE EXAM
# =====================================================

@app.route("/create_exam", methods=["POST"])
def create_exam():

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO exams (title,duration,status)
    VALUES (?,?,'draft')
    """, (
        request.form["title"],
        request.form["duration"]
    ))

    conn.commit()
    conn.close()

    return redirect("/teacher")

# =====================================================
# START EXAM (MAKE EXAM LIVE)
# =====================================================

@app.route("/teacher/start_exam/<int:exam_id>")
def start_exam(exam_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute(
        "UPDATE exams SET status='live' WHERE id=?",
        (exam_id,)
    )

    conn.commit()
    conn.close()

    return redirect("/teacher")

# =====================================================
# DELETE EXAM
# =====================================================

@app.route("/teacher/delete_exam/<int:exam_id>")
def delete_exam(exam_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("DELETE FROM questions WHERE exam_id=?", (exam_id,))
    cur.execute("DELETE FROM exam_results WHERE exam_id=?", (exam_id,))
    cur.execute("DELETE FROM exams WHERE id=?", (exam_id,))

    conn.commit()
    conn.close()

    return redirect("/teacher")


# =====================================================
# TEACHER VIEW RESULTS
# =====================================================

@app.route("/teacher/results/<int:exam_id>")
def teacher_view_results(exam_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    SELECT u.full_name, r.total_marks, r.evaluated_at
    FROM exam_results r
    JOIN users u ON u.id=r.student_id
    WHERE r.exam_id=?
    """, (exam_id,))

    results = cur.fetchall()

    conn.close()

    return render_template("teacher_results.html", results=results)

# =====================================================
# VIEW CHEATING LOGS
# =====================================================

@app.route("/teacher/cheating_logs/<int:exam_id>")
def view_cheating_logs(exam_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    SELECT u.full_name, c.event, c.timestamp, c.screenshot
    FROM cheating_logs c
    JOIN users u ON u.id = c.student_id
    WHERE c.exam_id = ?
    ORDER BY c.timestamp DESC
    """, (exam_id,))

    logs = cur.fetchall()

    conn.close()

    return render_template("cheating_logs.html", logs=logs)

# =====================================================
# ADD QUESTION
# =====================================================

@app.route("/add_question/<int:exam_id>", methods=["GET","POST"])
def add_question(exam_id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    if request.method == "POST":

        raw_text = request.form.get("questions")

        # split by lines
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

        # every question = 6 lines
        for i in range(0, len(lines), 6):

            block = lines[i:i+6]

            if len(block) < 6:
                continue

            question = block[0]
            a = block[1]
            b = block[2]
            c = block[3]
            d = block[4]
            correct = block[5].upper()

            cur.execute("""
            INSERT INTO questions
            (exam_id,question,option_a,option_b,option_c,option_d,correct_option)
            VALUES (?,?,?,?,?,?,?)
            """,(exam_id,question,a,b,c,d,correct))

        conn.commit()

    cur.execute("SELECT * FROM questions WHERE exam_id=?", (exam_id,))
    questions = cur.fetchall()

    conn.close()

    return render_template("add_question.html", questions=questions, exam_id=exam_id)

# =====================================================
# START STUDENT EXAM
# =====================================================

@app.route("/start_student_exam/<int:exam_id>")
def start_student_exam(exam_id):

    student_required()

    reset_violation_state()

    # START CAMERA THREAD
    threading.Thread(target=start_face_detection, daemon=True).start()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT id,question,option_a,option_b,option_c,option_d
        FROM questions
        WHERE exam_id=?
    """,(exam_id,))

    questions = cur.fetchall()
    conn.close()

    if not questions:
        return "No questions available for this exam."

    # RANDOMIZE QUESTIONS
    questions = list(questions)
    random.shuffle(questions)

    # STORE QUESTION IDS IN SESSION
    session["exam_questions"] = [q[0] for q in questions]
    session["exam_id"] = exam_id

    return render_template(
        "student_exam.html",
        questions=questions,
        exam_id=exam_id,
        duration=30
    )


# =====================================================
# SUBMIT EXAM
# =====================================================

@app.route("/submit_exam", methods=["POST"])
def submit_exam():

    student_required()

    exam_id = request.form.get("exam_id")
    question_ids = session.get("exam_questions", [])

    conn = get_db()
    cur = conn.cursor()

    score = 0

    for qid in question_ids:

        cur.execute("""
        SELECT correct_option
        FROM questions
        WHERE id=?
        """,(qid,))

        row = cur.fetchone()

        if not row:
            continue

        correct_option = row[0]

        student_answer = request.form.get(str(qid))

        # ===============================
        # MCQ Evaluation
        # ===============================

        if student_answer == correct_option:
            score += 1


    # =====================================================
    # SAVE RESULT
    # =====================================================

    cur.execute("""
    INSERT INTO exam_results
    (student_id,exam_id,total_marks,evaluated_at)
    VALUES (?,?,?,?)
    """,(
        session["user_id"],
        exam_id,
        score,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    conn.commit()
    conn.close()

    # =====================================================
    # STOP CAMERA
    # =====================================================

    stop_face_detection()

    # =====================================================
    # REDIRECT TO RESULTS
    # =====================================================

    return redirect("/student/results")

# =====================================================
# AI PDF ANSWER EVALUATION
# =====================================================

@app.route("/teacher/ai_evaluate", methods=["POST"])
def ai_evaluate():

    teacher_required()

    question_pdf = request.files["question_pdf"]
    answer_pdf = request.files["answer_pdf"]

    q_path = os.path.join("uploads", question_pdf.filename)
    a_path = os.path.join("uploads", answer_pdf.filename)

    question_pdf.save(q_path)
    answer_pdf.save(a_path)

    marks, similarity = evaluate_pdf_answers(
        q_path,
        a_path,
        max_marks=100
    )

    return render_template(
        "ai_result.html",
        marks=marks,
        similarity=similarity
    )


    # =====================================================
    # SAVE RESULT
    # =====================================================

    cur.execute("""
    INSERT INTO exam_results
    (student_id,exam_id,total_marks,evaluated_at)
    VALUES (?,?,?,?)
    """,(
        session["user_id"],
        exam_id,
        round(score,2),
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    conn.commit()
    conn.close()


    # =====================================================
    # STOP CAMERA
    # =====================================================

    stop_face_detection()


    # =====================================================
    # REDIRECT TO RESULTS
    # =====================================================

    return redirect("/student/results")

# =====================================================
# UPLOAD STUDY MATERIAL
# =====================================================

@app.route("/teacher/upload_material", methods=["POST"])
def upload_material():

    teacher_required()

    title = request.form["title"]
    description = request.form.get("description", "")
    drive_link = request.form.get("drive_link", "")

    file = request.files.get("file")

    conn = get_db()
    cur = conn.cursor()

    # 🔴 FILE UPLOAD
    if file and file.filename:

        filename = file.filename
        file.save("static/uploads/" + filename)

        cur.execute("""
        INSERT INTO study_materials 
        (title, description, file_path, drive_link, uploaded_at)
        VALUES (?, ?, ?, ?, datetime('now'))
        """, (
            title,
            description,
            filename,
            drive_link if drive_link else None
        ))

    # 🔴 ONLY DRIVE LINK
    elif drive_link:

        cur.execute("""
        INSERT INTO study_materials 
        (title, description, file_path, drive_link, uploaded_at)
        VALUES (?, ?, ?, ?, datetime('now'))
        """, (
            title,
            description,
            None,
            drive_link
        ))

    conn.commit()
    conn.close()

    return redirect("/teacher")

# =====================================================
# DOWNLOAD MATERIAL
# =====================================================

@app.route("/materials/<filename>")
def download_material(filename):

    student_required()

    return send_from_directory(MATERIAL_DIR, filename, as_attachment=True)


# =====================================================
# STUDENT DASHBOARD
# =====================================================

# =====================================================
# STUDENT DASHBOARD
# =====================================================

@app.route("/student")
def student_dashboard():

    student_required()

    conn = get_db()
    cur = conn.cursor()

    # ================= EXAMS =================
    cur.execute("""
    SELECT id,title,duration
    FROM exams
    WHERE status='live'
    """)
    exams = cur.fetchall()

    # ================= MATERIALS =================
    cur.execute("""
    SELECT title,description,file_path
    FROM study_materials
    ORDER BY uploaded_at DESC
    """)
    materials = cur.fetchall()

    # ================= LIVE CLASS =================
    cur.execute("SELECT * FROM live_classes WHERE status='Live' LIMIT 1")
    live_class = cur.fetchone()

    # 🔴 ================= ADD CHAT HERE =================
    try:
        cur.execute("""
        SELECT sender, message, time 
        FROM class_chat 
        ORDER BY id DESC
        """)
        chats = cur.fetchall()
    except:
        chats = []

    conn.close()

    return render_template(
        "student_exams.html",
        exams=exams,
        materials=materials,
        live_class=live_class,
        chats=chats   # 🔴 IMPORTANT
    )

# =====================================================
# STUDENT RESULTS
# =====================================================

@app.route("/student/results")
def student_results():

    student_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    SELECT e.title,r.total_marks,r.evaluated_at
    FROM exam_results r
    JOIN exams e ON e.id=r.exam_id
    WHERE r.student_id=?
    """, (session["user_id"],))

    results = cur.fetchall()

    conn.close()

    return render_template("student_results.html", results=results)

# =====================================================
# TAB SWITCH
# =====================================================

@app.route("/tab_switch", methods=["POST"])
def tab_switch():

    from cheating_engine import increment_tab_switch, log_current_state

    student_id = session.get("user_id")

    # 🔴 update tab count
    increment_tab_switch()

    # 🔴 force log entry
    log_current_state(student_id, face_count=0)

    print("TAB SWITCH LOGGED")

    return jsonify({"ok": True})


# =====================================================
# CHEATING STATUS API
# =====================================================

from cheating_engine import get_violation_state

@app.route("/cheating_status")
def cheating_status():

    state = get_violation_state()

    tab_switches = state["tab_switches"]
    no_face = state["no_face"]
    multi_face = state["multiple_faces"]

    score = 0

    if tab_switches >= 2:
        score += 20

    if no_face:
        score += 30

    if multi_face:
        score += 40

    if score >= 50:
        status = "Cheating"
    elif score >= 20:
        status = "Suspicious"
    else:
        status = "Normal"

    return jsonify({
        "tab_switches": tab_switches,
        "no_face": no_face,
        "multiple_faces": multi_face,
        "score": score,
        "status": status
    })

# =====================================================
# LIVE CLASS FEATURES
# =====================================================

@app.route('/teacher/create_live_class', methods=['POST'])
def create_live_class():

    teacher_required()

    title = request.form['title']
    link = request.form['link']
    start_time = request.form['start_time']

    conn = get_db()
    cur = conn.cursor()

    # Only one live class at a time
    cur.execute("UPDATE live_classes SET status='Completed' WHERE status='Live'")

    cur.execute("""
        INSERT INTO live_classes (title, link, start_time, status)
        VALUES (?, ?, ?, 'Live')
    """, (title, link, start_time))

    conn.commit()
    conn.close()

    return redirect("/teacher")


@app.route('/teacher/end_live_class/<int:id>')
def end_live_class(id):

    teacher_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        UPDATE live_classes
        SET status='Completed'
        WHERE id=?
    """, (id,))

    conn.commit()
    conn.close()

    return redirect("/teacher")


@app.route("/join_class/<int:class_id>")
def join_class(class_id):

    student_required()

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO class_attendance (student_id, class_id, join_time)
    VALUES (?, ?, ?)
    """, (
        session["user_id"],
        class_id,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    conn.commit()

    cur.execute("SELECT link FROM live_classes WHERE id=?", (class_id,))
    link = cur.fetchone()[0]

    conn.close()

    return redirect(link)


@app.route("/send_message", methods=["POST"])
def send_message():

    name = session.get("full_name", "User")
    msg = request.form.get("message")

    if not msg:
        return "No message"

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO class_chat (sender, message, time)
    VALUES (?, ?, ?)
    """, (
        name,
        msg,
        datetime.now().strftime("%H:%M:%S")
    ))

    conn.commit()
    conn.close()

    return "OK"

from flask import jsonify

@app.route("/get_messages")
def get_messages():

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    SELECT sender, message 
    FROM class_chat 
    ORDER BY id ASC
    """)

    chats = cur.fetchall()

    conn.close()

    return jsonify(chats)

# =====================================================
# MAIN
# =====================================================

if __name__ == "__main__":

    print("🚀 AI Proctoring System Started")

    app.run(debug=True, use_reloader=False)