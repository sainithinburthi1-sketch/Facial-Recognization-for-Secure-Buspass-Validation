import os
from flask import Flask, render_template, request, jsonify
from datetime import datetime
import database
import face_engine

app = Flask(__name__)
app.config['SECRET_KEY'] = 'buspass-validation-secret-key-2026'

# Initialize Database on Startup
database.init_db()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/stats', methods=['GET'])
def get_stats():
    try:
        stats = database.get_dashboard_stats()
        return jsonify({"success": True, "data": stats})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/passholders', methods=['GET'])
def get_passholders():
    try:
        passholders = database.get_all_passholders()
        return jsonify({"success": True, "data": passholders})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/passholders', methods=['POST'])
def create_passholder():
    try:
        data = request.json or {}
        name = data.get('name', '').strip()
        pass_type = data.get('pass_type', 'Standard')
        route = data.get('route', 'All Routes')
        expiry_date = data.get('expiry_date', '2026-12-31')
        balance = float(data.get('balance', 20.0))
        rides_left = int(data.get('rides_left', 10))
        
        if not name:
            return jsonify({"success": False, "error": "Name is required"}), 400

        # Auto-generate Pass ID if missing
        import random
        pass_id = data.get('pass_id', '').strip() or f"BP-{random.randint(1000, 9999)}"

        new_id = database.add_passholder(
            pass_id=pass_id,
            name=name,
            pass_type=pass_type,
            route=route,
            expiry_date=expiry_date,
            balance=balance,
            rides_left=rides_left,
            status='ACTIVE'
        )

        created = database.get_passholder_by_id(new_id)
        return jsonify({"success": True, "data": created, "message": f"Passholder {name} registered with ID {pass_id}"})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/passholders/<int:id>', methods=['PUT'])
def update_passholder(id):
    try:
        data = request.json or {}
        passholder = database.get_passholder_by_id(id)
        if not passholder:
            return jsonify({"success": False, "error": "Passholder not found"}), 404

        database.update_passholder(
            id=id,
            name=data.get('name', passholder['name']),
            pass_type=data.get('pass_type', passholder['pass_type']),
            route=data.get('route', passholder['route']),
            expiry_date=data.get('expiry_date', passholder['expiry_date']),
            balance=float(data.get('balance', passholder['balance'])),
            rides_left=int(data.get('rides_left', passholder['rides_left'])),
            status=data.get('status', passholder['status'])
        )

        updated = database.get_passholder_by_id(id)
        return jsonify({"success": True, "data": updated})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/passholders/<int:id>', methods=['DELETE'])
def delete_passholder(id):
    try:
        deleted = database.delete_passholder(id)
        if not deleted:
            return jsonify({"success": False, "error": "Passholder not found"}), 404

        # Clean up face samples directory if exists
        pass_id = deleted['pass_id']
        face_dir = os.path.join(face_engine.FACES_DIR, pass_id)
        if os.path.exists(face_dir):
            import shutil
            shutil.rmtree(face_dir, ignore_errors=True)
            # Retrain model after deletion
            face_engine.train_model()

        return jsonify({"success": True, "message": f"Passholder {deleted['name']} deleted successfully."})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/enroll_face', methods=['POST'])
def enroll_face():
    """Receives camera snapshots for a passholder and triggers model training."""
    try:
        data = request.json or {}
        pass_id = data.get('pass_id')
        frames = data.get('frames', [])

        if not pass_id or not frames:
            return jsonify({"success": False, "error": "pass_id and frames are required"}), 400

        passholder = database.get_passholder_by_pass_id(pass_id)
        if not passholder:
            return jsonify({"success": False, "error": f"No passholder found with ID {pass_id}"}), 404

        saved_count, msg = face_engine.save_face_samples(pass_id, frames)
        return jsonify({
            "success": True,
            "samples_saved": saved_count,
            "message": f"Enrolled {saved_count} face samples for {passholder['name']}. {msg}"
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/train', methods=['POST'])
def trigger_training():
    try:
        success, msg = face_engine.train_model()
        return jsonify({"success": success, "message": msg})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/validate_frame', methods=['POST'])
def validate_frame():
    """
    Receives base64 video frame and current bus route from browser webcam.
    Performs face recognition, liveness fraud check, pass verification, fare deduction.
    """
    try:
        data = request.json or {}
        image_b64 = data.get('image')
        current_route = data.get('route', 'Route 101')

        if not image_b64:
            return jsonify({"success": False, "error": "Image frame missing"}), 400

        # Step 1: Process frame via Face Engine
        res = face_engine.process_frame(image_b64, route=current_route)
        engine_status = res.get('status')

        if engine_status in ['NO_FACE', 'MODEL_UNTRAINED']:
            return jsonify({
                "success": True,
                "validation": {
                    "status": engine_status,
                    "message": res.get('message'),
                    "bbox": res.get('bbox', None)
                }
            })

        if engine_status == 'SPOOF_DETECTED':
            database.add_validation_log(
                pass_id="UNKNOWN",
                user_name="Unverified",
                status="SPOOF_DETECTED",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message=res.get('message')
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "SPOOF_DETECTED",
                    "message": res.get('message'),
                    "bbox": res.get('bbox'),
                    "liveness_score": res.get('liveness_score'),
                    "confidence": 0.0
                }
            })

        if engine_status == 'UNKNOWN_FACE':
            database.add_validation_log(
                pass_id="UNREGISTERED",
                user_name="Unknown Person",
                status="UNKNOWN_FACE",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message="Unregistered face presented."
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "UNKNOWN_FACE",
                    "message": "Unregistered face detected.",
                    "bbox": res.get('bbox'),
                    "confidence": res.get('confidence'),
                    "liveness_score": res.get('liveness_score')
                }
            })

        if engine_status == 'DUPLICATE_TAP':
            pass_id = res.get('pass_id')
            passholder = database.get_passholder_by_pass_id(pass_id)
            user_name = passholder['name'] if passholder else 'Unknown'
            
            database.add_validation_log(
                pass_id=pass_id,
                user_name=user_name,
                status="DUPLICATE_TAP",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message=res.get('message')
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "DUPLICATE_TAP",
                    "passholder": passholder,
                    "message": res.get('message'),
                    "bbox": res.get('bbox'),
                    "confidence": res.get('confidence'),
                    "liveness_score": res.get('liveness_score')
                }
            })

        # Step 2: Match Found -> Validate Pass Details & Balance
        pass_id = res.get('pass_id')
        passholder = database.get_passholder_by_pass_id(pass_id)

        if not passholder:
            return jsonify({
                "success": True,
                "validation": {
                    "status": "NO_PASS",
                    "message": f"Pass ID {pass_id} not registered in database.",
                    "bbox": res.get('bbox')
                }
            })

        # Expiry Check
        today_str = datetime.now().strftime('%Y-%m-%d')
        if passholder['expiry_date'] < today_str or passholder['status'] == 'EXPIRED':
            database.add_validation_log(
                pass_id=pass_id,
                user_name=passholder['name'],
                status="EXPIRED",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message=f"Bus pass expired on {passholder['expiry_date']}"
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "EXPIRED",
                    "passholder": passholder,
                    "message": f"Pass expired on {passholder['expiry_date']}",
                    "bbox": res.get('bbox'),
                    "confidence": res.get('confidence'),
                    "liveness_score": res.get('liveness_score')
                }
            })

        if passholder['status'] == 'SUSPENDED':
            database.add_validation_log(
                pass_id=pass_id,
                user_name=passholder['name'],
                status="SUSPENDED",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message="Pass is currently suspended."
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "SUSPENDED",
                    "passholder": passholder,
                    "message": "Pass status is SUSPENDED",
                    "bbox": res.get('bbox'),
                    "confidence": res.get('confidence'),
                    "liveness_score": res.get('liveness_score')
                }
            })

        # Route Verification
        if passholder['route'] not in ['All Routes', current_route]:
            database.add_validation_log(
                pass_id=pass_id,
                user_name=passholder['name'],
                status="UNAUTHORIZED_ROUTE",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message=f"Pass valid for '{passholder['route']}', not '{current_route}'"
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "UNAUTHORIZED_ROUTE",
                    "passholder": passholder,
                    "message": f"Route mismatch! Pass authorized for {passholder['route']}",
                    "bbox": res.get('bbox'),
                    "confidence": res.get('confidence'),
                    "liveness_score": res.get('liveness_score')
                }
            })

        # Fare Deduction
        fare_amount = 2.50
        deduct_ok, deduct_msg, fare_charged = database.deduct_fare(pass_id, fare_amount)

        if not deduct_ok:
            database.add_validation_log(
                pass_id=pass_id,
                user_name=passholder['name'],
                status="INSUFFICIENT_BALANCE",
                confidence=res.get('confidence', 0.0),
                liveness_score=res.get('liveness_score', 0.0),
                fare_deducted=0.0,
                route=current_route,
                message=deduct_msg
            )
            return jsonify({
                "success": True,
                "validation": {
                    "status": "INSUFFICIENT_BALANCE",
                    "passholder": passholder,
                    "message": deduct_msg,
                    "bbox": res.get('bbox'),
                    "confidence": res.get('confidence'),
                    "liveness_score": res.get('liveness_score')
                }
            })

        # Success - Pass Validated
        updated_passholder = database.get_passholder_by_pass_id(pass_id)
        database.add_validation_log(
            pass_id=pass_id,
            user_name=passholder['name'],
            status="VALID",
            confidence=res.get('confidence', 0.0),
            liveness_score=res.get('liveness_score', 0.0),
            fare_deducted=fare_charged,
            route=current_route,
            message=deduct_msg
        )

        return jsonify({
            "success": True,
            "validation": {
                "status": "VALID",
                "passholder": updated_passholder,
                "message": deduct_msg,
                "fare_deducted": fare_charged,
                "bbox": res.get('bbox'),
                "confidence": res.get('confidence'),
                "liveness_score": res.get('liveness_score')
            }
        })

    except Exception as e:
        print(f"Validation error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/logs', methods=['GET'])
def get_logs():
    try:
        limit = int(request.args.get('limit', 50))
        logs = database.get_validation_logs(limit)
        return jsonify({"success": True, "data": logs})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

if __name__ == '__main__':
    print("Starting Bus Pass Facial Recognition Validation Server...")
    app.run(host='0.0.0.0', port=5000, debug=True)
