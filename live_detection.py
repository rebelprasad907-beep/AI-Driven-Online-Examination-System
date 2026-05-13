# live_detection.py
import cv2
import os
import time

from cheating_engine import (
    update_face_status,
    log_current_state
)

# =====================================================
# GLOBAL CONTROL FLAG
# =====================================================
# Default False so detection only runs when explicitly started.
RUN_FACE_DETECTION = False

# =====================================================
# STOP FUNCTION (CALLED WHEN EXAM ENDS)
# =====================================================
def stop_face_detection():
    """
    Set the global flag to False so the running detection loop will exit.
    This function should be called from the Flask thread after exam submission.
    """
    global RUN_FACE_DETECTION
    RUN_FACE_DETECTION = False

# =====================================================
# LIVE FACE DETECTION
# =====================================================
def start_face_detection():
    """
    Starts a blocking loop that reads frames from the default camera,
    detects faces using Haar cascade, updates shared violation state,
    logs periodic proctoring data and saves screenshots on suspicious events.
    Intended to be run in a daemon thread (not the Flask main thread).
    """
    global RUN_FACE_DETECTION
    RUN_FACE_DETECTION = True

    print("✅ start_face_detection() started")

    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

    cascade_path = os.path.join(
        BASE_DIR,
        "haarcascade_frontalface_default.xml"
    )

    SCREENSHOT_DIR = os.path.join(BASE_DIR, "screenshots")
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)

    # --------------------- verify cascade ---------------------
    if not os.path.exists(cascade_path):
        print(f"❌ Haarcascade file not found at: {cascade_path}")
        return

    face_cascade = cv2.CascadeClassifier(cascade_path)
    if face_cascade.empty():
        print("❌ Haarcascade failed to load or is empty")
        return

    # --------------------- camera init ------------------------
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("❌ Camera could not be opened")
        return

    # small warm-up
    time.sleep(0.5)

    # --------------------- configuration ----------------------
    MIN_FACE_AREA = 12000           # tune to your camera / distance
    NO_FACE_FRAMES = 150            # ~5 seconds at 30fps
    MULTI_FACE_FRAMES = 90          # ~3 seconds at 30fps
    LOG_INTERVAL = 30               # frames per log (approx)
    SCREENSHOT_COOLDOWN = 10        # seconds between saved screenshots
    SYSTEM_STUDENT_ID = 0           # system-level id for logs (adapt as needed)

    no_face_counter = 0
    multi_face_counter = 0
    frame_counter = 0
    last_screenshot_time = 0

    print("📷 Face detection running")

    try:
        while RUN_FACE_DETECTION:
            ret, frame = cap.read()
            if not ret:
                # transient read failure — try again after short sleep
                print("⚠ Frame capture failed; retrying...")
                time.sleep(0.1)
                continue

            frame_counter += 1

            # grayscale for cascade
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            faces = face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.2,
                minNeighbors=6
            )

            # Filter out very small detections (noise)
            valid_faces = [
                (x, y, w, h)
                for (x, y, w, h) in faces
                if (w * h) >= MIN_FACE_AREA
            ]

            face_count = len(valid_faces)

            # ---------- no-face detection ----------
            if face_count == 0:
                no_face_counter += 1
            else:
                no_face_counter = 0

            no_face_flag = no_face_counter >= NO_FACE_FRAMES

            # ---------- multiple-face detection ----------
            if face_count > 1:
                multi_face_counter += 1
            else:
                multi_face_counter = 0

            multi_face_flag = multi_face_counter >= MULTI_FACE_FRAMES

            # ---------- update shared violation state ----------
            update_face_status(face_count)

            # ---------- periodic DB logging ----------
            if frame_counter % LOG_INTERVAL == 0:
                try:
                    log_current_state(SYSTEM_STUDENT_ID, face_count)
                except Exception as e:
                    # log and continue; database errors should not crash detection loop
                    print("⚠ Error logging proctoring state:", e)

            # ---------- screenshot capture on suspicious event ----------
            current_time = time.time()
            if (no_face_flag or multi_face_flag):
                if (current_time - last_screenshot_time) > SCREENSHOT_COOLDOWN:
                    event_type = "NO_FACE" if no_face_flag else "MULTIPLE_FACES"
                    filename = f"{SYSTEM_STUDENT_ID}_{event_type}_{int(current_time)}.jpg"
                    path = os.path.join(SCREENSHOT_DIR, filename)
                    try:
                        cv2.imwrite(path, frame)
                        print(f"🚨 Cheating detected: {event_type} — screenshot saved: {filename}")
                    except Exception as e:
                        print("⚠ Failed to save screenshot:", e)
                    last_screenshot_time = current_time

            # ---------- draw face boxes (debug) ----------
            for (x, y, w, h) in valid_faces:
                cv2.rectangle(
                    frame,
                    (x, y),
                    (x + w, y + h),
                    (0, 255, 0),
                    2
                )

            # ---------- debug overlay ----------
            try:
                cv2.putText(frame, f"Faces: {face_count}", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
                cv2.putText(frame, f"No Face: {no_face_flag}", (10, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                cv2.putText(frame, f"Multiple Faces: {multi_face_flag}", (10, 90),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            except Exception:
                pass  # ignore overlay errors on some backends

            # show debug window (comment this out if you want headless capture)
            try:
                cv2.imshow("AI Proctoring – Face Detection", frame)
                if cv2.waitKey(1) & 0xFF == 27:
                    # ESC pressed — stop detection loop
                    print("🔚 ESC received, stopping face detection")
                    break
            except Exception:
                # some environments (headless) will raise on imshow; ignore
                pass

            # small sleep to reduce CPU usage (adjust if needed)
            time.sleep(0.01)

    except Exception as exc:
        print("❌ Exception in face detection loop:", exc)

    finally:
        # cleanup camera and windows
        try:
            cap.release()
        except Exception:
            pass
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass

        # ensure the RUN flag is reset so subsequent starts behave correctly
        RUN_FACE_DETECTION = False

        print("🛑 Face detection stopped")