import cv2
import numpy as np
import os
import json
import base64
import time
from threading import Lock
from datetime import datetime, timedelta

DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')
FACES_DIR = os.path.join(DATA_DIR, 'faces')
MODELS_DIR = os.path.join(DATA_DIR, 'models')
CASCADES_DIR = os.path.join(DATA_DIR, 'cascades')
MODEL_FILE = os.path.join(MODELS_DIR, 'trainer.yml')
LABELS_FILE = os.path.join(MODELS_DIR, 'labels.json')

FACE_CASCADE_PATH = os.path.join(CASCADES_DIR, 'haarcascade_frontalface_default.xml')
EYE_CASCADE_PATH = os.path.join(CASCADES_DIR, 'haarcascade_eye.xml')

def ensure_cascades():
    os.makedirs(CASCADES_DIR, exist_ok=True)
    import urllib.request

    cascades = {
        FACE_CASCADE_PATH: 'https://raw.githubusercontent.com/opencv/opencv/master/data/haarcascades/haarcascade_frontalface_default.xml',
        EYE_CASCADE_PATH: 'https://raw.githubusercontent.com/opencv/opencv/master/data/haarcascades/haarcascade_eye.xml'
    }

    for path, url in cascades.items():
        if not os.path.exists(path) or os.path.getsize(path) < 1000:
            print(f"[FaceEngine] Downloading cascade file from {url}...")
            try:
                urllib.request.urlretrieve(url, path)
                print(f"[FaceEngine] Saved cascade to {path}")
            except Exception as e:
                print(f"[FaceEngine] Error downloading cascade {url}: {e}")

ensure_cascades()

# Cascades
face_cascade = cv2.CascadeClassifier(FACE_CASCADE_PATH)
eye_cascade = cv2.CascadeClassifier(EYE_CASCADE_PATH)

# Recognizer
recognizer = cv2.face.LBPHFaceRecognizer_create(radius=1, neighbors=8, grid_x=8, grid_y=8)

# Cache & Lock
training_lock = Lock()
label_to_pass_id = {}
pass_id_to_label = {}
recent_taps = {}  # pass_id -> timestamp
COOLDOWN_SECONDS = 30  # Anti-passback / duplicate tap threshold

def init_directories():
    os.makedirs(FACES_DIR, exist_ok=True)
    os.makedirs(MODELS_DIR, exist_ok=True)

def load_model():
    global label_to_pass_id, pass_id_to_label
    init_directories()
    
    if os.path.exists(LABELS_FILE):
        with open(LABELS_FILE, 'r') as f:
            label_to_pass_id = json.load(f)
            # Ensure keys are ints
            label_to_pass_id = {int(k): v for k, v in label_to_pass_id.items()}
            pass_id_to_label = {v: k for k, v in label_to_pass_id.items()}

    if os.path.exists(MODEL_FILE) and os.path.getsize(MODEL_FILE) > 0:
        try:
            recognizer.read(MODEL_FILE)
            print("[FaceEngine] Model loaded successfully.")
            return True
        except Exception as e:
            print(f"[FaceEngine] Error loading model: {e}")
            return False
    else:
        print("[FaceEngine] No model file found. Training required.")
        return False

def train_model():
    """Reads face images from dataset and trains/retrains LBPH model automatically."""
    global label_to_pass_id, pass_id_to_label
    init_directories()
    
    with training_lock:
        print("[FaceEngine] Starting LBPH model auto-training...")
        faces = []
        labels = []
        current_id = 1
        new_label_map = {}
        new_pass_id_map = {}

        if not os.path.exists(FACES_DIR):
            print("[FaceEngine] Faces directory missing.")
            return False, "No face samples directory found."

        pass_id_dirs = [d for d in os.listdir(FACES_DIR) if os.path.isdir(os.path.join(FACES_DIR, d))]
        if not pass_id_dirs:
            print("[FaceEngine] No passholder folders found in dataset.")
            return False, "No face samples found."

        for pass_id in pass_id_dirs:
            pass_dir = os.path.join(FACES_DIR, pass_id)
            image_paths = [os.path.join(pass_dir, f) for f in os.listdir(pass_dir) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]

            if not image_paths:
                continue

            new_label_map[current_id] = pass_id
            new_pass_id_map[pass_id] = current_id

            for img_path in image_paths:
                try:
                    img = cv2.imread(img_path, cv2.IMREAD_GRAYSCALE)
                    if img is None:
                        continue
                    
                    # Equalize histogram for illumination robustness
                    img = cv2.equalizeHist(img)
                    
                    # Detect face if image is full frame, else fallback to full image
                    if not face_cascade.empty():
                        detected = face_cascade.detectMultiScale(img, scaleFactor=1.1, minNeighbors=3)
                        if len(detected) > 0:
                            (x, y, w, h) = detected[0]
                            face_roi = img[y:y+h, x:x+w]
                        else:
                            face_roi = img
                    else:
                        face_roi = img

                    face_roi = cv2.resize(face_roi, (200, 200))
                    faces.append(face_roi)
                    labels.append(current_id)
                except Exception as ex:
                    print(f"Error reading image {img_path}: {ex}")

            current_id += 1

        if not faces:
            print("[FaceEngine] No valid faces extracted for training.")
            return False, "No valid faces found in samples."

        recognizer.train(faces, np.array(labels))
        recognizer.save(MODEL_FILE)

        label_to_pass_id = new_label_map
        pass_id_to_label = new_pass_id_map

        with open(LABELS_FILE, 'w') as f:
            json.dump(label_to_pass_id, f, indent=2)

        print(f"[FaceEngine] Auto-training complete! {len(faces)} faces trained for {len(label_to_pass_id)} passholders.")
        return True, f"Model trained with {len(faces)} samples across {len(label_to_pass_id)} passholders."

def save_face_samples(pass_id, base64_frames):
    """Saves multiple base64 face frames to data/faces/<pass_id>/ and triggers auto-training."""
    init_directories()
    pass_dir = os.path.join(FACES_DIR, pass_id)
    os.makedirs(pass_dir, exist_ok=True)

    saved_count = 0
    for idx, b64_str in enumerate(base64_frames):
        try:
            if ',' in b64_str:
                b64_str = b64_str.split(',')[1]
            img_bytes = base64.b64decode(b64_str)
            nparr = np.frombuffer(img_bytes, np.uint8)
            frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if frame is None:
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            detected = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4)
            
            if len(detected) > 0:
                (x, y, w, h) = detected[0]
                face_roi = gray[y:y+h, x:x+w]
            else:
                face_roi = gray

            face_roi = cv2.resize(face_roi, (200, 200))
            img_name = f"sample_{int(time.time())}_{idx}.jpg"
            img_path = os.path.join(pass_dir, img_name)
            cv2.imwrite(img_path, face_roi)
            saved_count += 1
        except Exception as e:
            print(f"Error saving face sample: {e}")

    # Trigger automatic model training
    success, msg = train_model()
    return saved_count, msg

def check_liveness(gray_frame, x, y, w, h):
    """
    Computes a liveness confidence score (0.0 to 100.0%).
    Checks micro-texture sharpness (Laplacian variance) and eye structure within the face ROI.
    Printed photos or screen playbacks often produce high blur or moiré patterns.
    """
    face_roi = gray_frame[y:y+h, x:x+w]
    if face_roi.size == 0:
        return 0.0, "Empty ROI"

    # Texture sharpness check
    laplacian_var = cv2.Laplacian(face_roi, cv2.CV_64F).var()
    
    # Eye detection check
    eyes = eye_cascade.detectMultiScale(face_roi, scaleFactor=1.1, minNeighbors=3)
    has_eyes = len(eyes) >= 1

    # Score calculation
    # Typical live skin laplacian variance is usually between 80 and 800.
    # Very low (<25) implies blurry photo or low quality; very high (>1200) implies digital screen noise/pixels.
    if laplacian_var < 20:
        texture_score = 30.0
    elif laplacian_var > 1500:
        texture_score = 40.0
    else:
        texture_score = min(100.0, 50.0 + (laplacian_var / 20.0))

    eye_score = 40.0 if has_eyes else 15.0
    total_liveness = min(99.0, texture_score * 0.6 + eye_score)

    reason = "Live Subject Verified" if total_liveness >= 60.0 else "Spoofing / Low Quality Risk"
    return round(total_liveness, 1), reason

def is_duplicate_tap(pass_id):
    """Checks if the pass_id was validated within the cooldown window."""
    now = time.time()
    if pass_id in recent_taps:
        elapsed = now - recent_taps[pass_id]
        if elapsed < COOLDOWN_SECONDS:
            remaining = int(COOLDOWN_SECONDS - elapsed)
            return True, f"Duplicate Tap detected! Please wait {remaining}s."
    recent_taps[pass_id] = now
    return False, ""

def process_frame(b64_image, route="Route 101"):
    """
    Processes a base64 encoded frame:
    1. Detects face
    2. Performs Liveness Check
    3. Runs LBPH Face Recognition
    4. Evaluates Duplicate Tap
    5. Returns analysis result dict
    """
    try:
        if ',' in b64_image:
            b64_image = b64_image.split(',')[1]
            
        img_bytes = base64.b64decode(b64_image)
        nparr = np.frombuffer(img_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if frame is None:
            return {"status": "NO_FACE", "message": "Invalid image payload"}

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray_eq = cv2.equalizeHist(gray)

        faces = face_cascade.detectMultiScale(gray_eq, scaleFactor=1.1, minNeighbors=5, minSize=(80, 80))

        if len(faces) == 0:
            return {"status": "NO_FACE", "message": "No face detected in video frame."}

        # Select largest face
        (x, y, w, h) = sorted(faces, key=lambda b: b[2]*b[3], reverse=True)[0]
        face_roi = gray_eq[y:y+h, x:x+w]
        face_roi_resized = cv2.resize(face_roi, (200, 200))

        # Check Liveness
        liveness_score, liveness_msg = check_liveness(gray, x, y, w, h)

        if liveness_score < 45.0:
            return {
                "status": "SPOOF_DETECTED",
                "message": f"Anti-Spoofing Alert: {liveness_msg}",
                "bbox": [int(x), int(y), int(w), int(h)],
                "liveness_score": liveness_score,
                "confidence": 0.0
            }

        # LBPH Recognition
        if not os.path.exists(MODEL_FILE) or not label_to_pass_id:
            return {
                "status": "MODEL_UNTRAINED",
                "message": "Model not trained yet. Enrol passholders first.",
                "bbox": [int(x), int(y), int(w), int(h)],
                "liveness_score": liveness_score,
                "confidence": 0.0
            }

        label_id, distance = recognizer.predict(face_roi_resized)
        
        # In LBPH, lower distance means higher match accuracy.
        # Distance range typical: 0 (exact) to 120+ (far).
        match_confidence = max(0.0, min(100.0, 100.0 - (distance * 0.7)))
        
        if distance > 80.0:  # Threshold for match rejection
            return {
                "status": "UNKNOWN_FACE",
                "message": f"Unrecognized Face (Distance: {distance:.1f})",
                "bbox": [int(x), int(y), int(w), int(h)],
                "liveness_score": liveness_score,
                "confidence": round(match_confidence, 1)
            }

        matched_pass_id = label_to_pass_id.get(int(label_id))
        if not matched_pass_id:
            return {
                "status": "UNKNOWN_FACE",
                "message": "Pass ID mapping missing.",
                "bbox": [int(x), int(y), int(w), int(h)],
                "liveness_score": liveness_score,
                "confidence": 0.0
            }

        # Check Duplicate Tap
        is_dup, dup_msg = is_duplicate_tap(matched_pass_id)
        if is_dup:
            return {
                "status": "DUPLICATE_TAP",
                "pass_id": matched_pass_id,
                "message": dup_msg,
                "bbox": [int(x), int(y), int(w), int(h)],
                "liveness_score": liveness_score,
                "confidence": round(match_confidence, 1)
            }

        return {
            "status": "MATCH_FOUND",
            "pass_id": matched_pass_id,
            "message": "Face Recognized Successfully",
            "bbox": [int(x), int(y), int(w), int(h)],
            "liveness_score": liveness_score,
            "confidence": round(match_confidence, 1)
        }

    except Exception as e:
        print(f"[FaceEngine] Error processing frame: {e}")
        return {"status": "ERROR", "message": str(e)}

# Auto load on import
load_model()
