# 🚌 Real-Time Face Recognition System for Secure Bus Pass Validation

A secure, real-time facial recognition bus pass validation system built with **Flask**, **OpenCV (Local Binary Patterns Histograms - LBPH)**, **SQLite**, and **Browser-Based Webcam Capture**.

Includes **anti-spoofing fraud prevention**, **duplicate tap protection**, **automatic model training**, and a **dark-mode glassmorphic driver dashboard**.

---

## 🌟 Key Features

* **Real-Time Facial Recognition**:
  * Powered by OpenCV's **LBPH (Local Binary Patterns Histograms)** face recognizer (`cv2.face.LBPHFaceRecognizer_create()`).
  * Robust face detection via Haar Cascades (`haarcascade_frontalface_default.xml` & `haarcascade_eye.xml`).
  * Automatic distance-to-confidence calculation for accurate identification.

* **Browser-Based Webcam Capture**:
  * Utilizes HTML5 `navigator.mediaDevices.getUserMedia` for video capture.
  * Real-time canvas overlay rendering with glowing bounding boxes, face scanlines, and status badges.

* **Fraud Prevention & Anti-Spoofing (Liveness Check)**:
  * Evaluates micro-texture sharpness (Laplacian variance) and eye detection to detect photo prints or screen playback spoofing attempts.
  * Rejects spoofing attacks with visual alerts and audio warning buzzers (`SPOOF_DETECTED`).

* **Duplicate Tap Protection (Anti-Passback)**:
  * 30-second cooldown timer per passholder preventing double validation or accidental double charging.

* **Automatic Model Training**:
  * Retrains the LBPH model (`trainer.yml`) automatically whenever a new passholder face dataset is enrolled or removed.

* **Secure Bus Fare & Pass Verification**:
  * Validates pass expiration dates, route authorization, pass type (Student, Senior, Monthly Commuter, Standard), and remaining balance/rides.
  * Deducts fare automatically upon successful validation.

* **Driver & Management Dashboard**:
  * Ultra-sleek dark-mode glassmorphism interface.
  * Real-time metrics (Validations Today, Success Rate %, Blocked Frauds, Total Revenue).
  * Filterable validation logs history and complete Passholder CRUD directory.
  * **Web Audio API Chime Synthesizer** providing instant audio feedback for valid, invalid, duplicate, and spoof events.

---

## 📂 Project Architecture

```
Facial-Recognization-for-Secure-Buspass-Validation/
├── app.py                 # Flask server application & REST API routes
├── database.py            # SQLite database layer for passholders & validation logs
├── face_engine.py         # OpenCV LBPH recognition, liveness fraud check, & auto-training
├── seed_data.py           # Seed script for initial database, synthetic face dataset, & model training
├── .gitignore             # Git ignore patterns
├── README.md              # Project documentation
├── data/                  # Storage directory
│   ├── buspass.db         # SQLite database file
│   ├── cascades/          # OpenCV Haar cascade XML files
│   ├── faces/             # Passholder face datasets (organized by pass_id)
│   └── models/            # Trained LBPH trainer.yml & labels.json
├── static/
│   ├── css/
│   │   └── style.css      # Dark-mode glassmorphism CSS styles
│   └── js/
│       ├── webcam.js      # Camera streaming, canvas bounding box, & Web Audio API
│       └── app.js         # Dashboard controller, modals, & API AJAX handler
└── templates/
    └── index.html         # Main SPA HTML dashboard template
```

---

## 🚀 Getting Started

### Prerequisites

* Python **3.8+**
* Web browser with webcam access permissions (Chrome, Firefox, Edge, Safari)

### 1. Install Dependencies

Install the required Python packages:

```bash
pip install flask opencv-contrib-python numpy pillow
```

> **Note**: Make sure to install `opencv-contrib-python` (not plain `opencv-python`), as it contains the required `cv2.face` LBPH module.

---

### 2. Seed Initial Data & Train Model

Run `seed_data.py` to create the SQLite database, download Haar cascades, generate initial sample passholders, and train the LBPH model:

```bash
python seed_data.py
```

---

### 3. Launch the Application

Start the Flask server:

```bash
python app.py
```

Open your browser and navigate to:
```
http://127.0.0.1:5000
```

---

## 📡 REST API Reference

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `POST /api/validate_frame` | `POST` | Receives base64 video frame & route, runs liveness + LBPH recognition + pass check + fare deduction. |
| `GET /api/stats` | `GET` | Fetches summary analytics for today (Validations, Success Rate %, Frauds, Revenue). |
| `GET /api/passholders` | `GET` | Returns list of all enrolled bus passholders. |
| `POST /api/passholders` | `POST` | Creates a new bus passholder record. |
| `DELETE /api/passholders/<id>` | `DELETE` | Deletes a passholder and retrains the LBPH model. |
| `POST /api/enroll_face` | `POST` | Saves camera face snapshots for a passholder and triggers automatic model training. |
| `POST /api/train` | `POST` | Triggers manual LBPH model retraining across all face samples. |
| `GET /api/logs` | `GET` | Retrieves recent validation logs with status filtering. |

---

## 🛡️ Security & Fraud Prevention Mechanics

1. **Liveness Check**:
   - Calculates micro-texture sharpness ($Var(\text{Laplacian})$) and eye feature presence.
   - Screen playbacks and printed photos typically exhibit blur or moiré patterns, triggering `SPOOF_DETECTED`.
2. **Anti-Passback (Duplicate Tap)**:
   - Tracks validation timestamps for each `pass_id`.
   - Re-scanning within 30 seconds raises a `DUPLICATE_TAP` warning.
3. **Route Authorization Check**:
   - Compares the bus line's active route against the passholder's authorized route.

---

## 📜 License

Distributed under the MIT License. See `LICENSE` for more details.
