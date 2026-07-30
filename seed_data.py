import os
import cv2
import numpy as np
import database
import face_engine

def generate_synthetic_face(seed_val, pass_id):
    """Generates a clean synthetic grayscale face pattern for demo training."""
    np.random.seed(seed_val)
    img = np.full((200, 200), 180, dtype=np.uint8)
    
    # Draw oval face boundary
    cv2.ellipse(img, (100, 100), (60, 80), 0, 0, 360, (220,), -1)
    cv2.ellipse(img, (100, 100), (60, 80), 0, 0, 360, (50,), 2)
    
    # Eyes
    eye_offset = seed_val % 10
    cv2.circle(img, (75 + eye_offset, 80), 12, (60,), -1)
    cv2.circle(img, (125 - eye_offset, 80), 12, (60,), -1)
    cv2.circle(img, (75 + eye_offset, 80), 4, (255,), -1)
    cv2.circle(img, (125 - eye_offset, 80), 4, (255,), -1)

    # Nose
    cv2.line(img, (100, 85), (95, 115), (70,), 2)
    cv2.line(img, (95, 115), (105, 115), (70,), 2)

    # Mouth
    mouth_curve = 10 + (seed_val % 15)
    cv2.ellipse(img, (100, 135), (25, mouth_curve), 0, 0, 180, (40,), 3)

    # Add subtle skin texture noise
    noise = np.random.randint(-15, 15, (200, 200), dtype=np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    return img

def seed():
    print("[Seed] Initializing Database...")
    database.init_db()

    passholders = [
        {
            "pass_id": "BP-1001",
            "name": "Sarah Jenkins",
            "pass_type": "Monthly Commuter",
            "route": "Route 101",
            "expiry_date": "2028-12-31",
            "balance": 45.00,
            "rides_left": 20,
            "status": "ACTIVE",
            "seed_id": 101
        },
        {
            "pass_id": "BP-1002",
            "name": "David Miller",
            "pass_type": "Student Pass",
            "route": "All Routes",
            "expiry_date": "2027-06-30",
            "balance": 15.00,
            "rides_left": 6,
            "status": "ACTIVE",
            "seed_id": 202
        },
        {
            "pass_id": "BP-1003",
            "name": "Elena Rostova",
            "pass_type": "Senior Pass",
            "route": "Route 101",
            "expiry_date": "2027-09-15",
            "balance": 1.50,
            "rides_left": 0,
            "status": "ACTIVE",
            "seed_id": 303
        },
        {
            "pass_id": "BP-1004",
            "name": "Marcus Vance",
            "pass_type": "Standard Pass",
            "route": "City Express",
            "expiry_date": "2024-01-01",
            "balance": 0.00,
            "rides_left": 0,
            "status": "EXPIRED",
            "seed_id": 404
        }
    ]

    for p in passholders:
        existing = database.get_passholder_by_pass_id(p['pass_id'])
        if not existing:
            database.add_passholder(
                pass_id=p['pass_id'],
                name=p['name'],
                pass_type=p['pass_type'],
                route=p['route'],
                expiry_date=p['expiry_date'],
                balance=p['balance'],
                rides_left=p['rides_left'],
                status=p['status']
            )
            print(f"[Seed] Added passholder {p['name']} ({p['pass_id']})")

        # Generate face dataset
        pass_dir = os.path.join(face_engine.FACES_DIR, p['pass_id'])
        os.makedirs(pass_dir, exist_ok=True)
        
        for idx in range(10):
            face_img = generate_synthetic_face(p['seed_id'] + idx * 3, p['pass_id'])
            cv2.imwrite(os.path.join(pass_dir, f"sample_{idx}.jpg"), face_img)

    print("[Seed] Training LBPH Face Recognition Model...")
    success, msg = face_engine.train_model()
    print(f"[Seed] Training status: {msg}")

    # Seed recent validation logs
    print("[Seed] Populating initial validation logs...")
    sample_logs = [
        ("BP-1001", "Sarah Jenkins", "VALID", 96.5, 98.2, 2.50, "Route 101", "1 Ride Deducted (19 left)"),
        ("BP-1002", "David Miller", "VALID", 94.1, 95.0, 2.50, "Route 101", "1 Ride Deducted (5 left)"),
        ("UNKNOWN", "Unverified", "SPOOF_DETECTED", 0.0, 32.1, 0.00, "Route 101", "Anti-Spoofing Alert: Spoofing / Low Quality Risk"),
        ("BP-1003", "Elena Rostova", "INSUFFICIENT_BALANCE", 92.8, 96.4, 0.00, "Route 101", "Insufficient Balance / No Rides Left"),
        ("BP-1001", "Sarah Jenkins", "DUPLICATE_TAP", 97.0, 98.0, 0.00, "Route 101", "Duplicate Tap detected! Please wait 24s."),
        ("BP-1004", "Marcus Vance", "EXPIRED", 91.5, 94.0, 0.00, "Route 101", "Bus pass expired on 2024-01-01"),
    ]

    for log in sample_logs:
        database.add_validation_log(
            pass_id=log[0],
            user_name=log[1],
            status=log[2],
            confidence=log[3],
            liveness_score=log[4],
            fare_deducted=log[5],
            route=log[6],
            message=log[7]
        )

    print("[Seed] Database, Face Dataset, and Logs seeded successfully!")

if __name__ == '__main__':
    seed()
