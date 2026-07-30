import sqlite3
import os
from datetime import datetime, date

DB_PATH = os.path.join(os.path.dirname(__file__), 'data', 'buspass.db')

def get_db_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Create passholders table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS passholders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pass_id TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            pass_type TEXT NOT NULL DEFAULT 'Standard',
            route TEXT NOT NULL DEFAULT 'All Routes',
            expiry_date TEXT NOT NULL,
            balance REAL DEFAULT 0.0,
            rides_left INTEGER DEFAULT 0,
            status TEXT DEFAULT 'ACTIVE',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create validation logs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS validation_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            pass_id TEXT,
            user_name TEXT,
            status TEXT NOT NULL,
            confidence REAL DEFAULT 0.0,
            liveness_score REAL DEFAULT 0.0,
            fare_deducted REAL DEFAULT 0.0,
            route TEXT DEFAULT 'Route 101',
            message TEXT
        )
    ''')
    
    conn.commit()
    conn.close()

def get_all_passholders():
    conn = get_db_connection()
    passholders = conn.execute('SELECT * FROM passholders ORDER BY id DESC').fetchall()
    conn.close()
    return [dict(p) for p in passholders]

def get_passholder_by_pass_id(pass_id):
    conn = get_db_connection()
    passholder = conn.execute('SELECT * FROM passholders WHERE pass_id = ?', (pass_id,)).fetchone()
    conn.close()
    return dict(passholder) if passholder else None

def get_passholder_by_id(id):
    conn = get_db_connection()
    passholder = conn.execute('SELECT * FROM passholders WHERE id = ?', (id,)).fetchone()
    conn.close()
    return dict(passholder) if passholder else None

def add_passholder(pass_id, name, pass_type, route, expiry_date, balance=20.0, rides_left=10, status='ACTIVE'):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO passholders (pass_id, name, pass_type, route, expiry_date, balance, rides_left, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (pass_id, name, pass_type, route, expiry_date, balance, rides_left, status))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return new_id

def update_passholder(id, name, pass_type, route, expiry_date, balance, rides_left, status):
    conn = get_db_connection()
    conn.execute('''
        UPDATE passholders 
        SET name = ?, pass_type = ?, route = ?, expiry_date = ?, balance = ?, rides_left = ?, status = ?
        WHERE id = ?
    ''', (name, pass_type, route, expiry_date, balance, rides_left, status, id))
    conn.commit()
    conn.close()

def delete_passholder(id):
    conn = get_db_connection()
    passholder = get_passholder_by_id(id)
    if passholder:
        conn.execute('DELETE FROM passholders WHERE id = ?', (id,))
        conn.commit()
    conn.close()
    return passholder

def deduct_fare(pass_id, fare_amount=2.50):
    conn = get_db_connection()
    passholder = conn.execute('SELECT * FROM passholders WHERE pass_id = ?', (pass_id,)).fetchone()
    if not passholder:
        conn.close()
        return False, "Passholder not found", 0.0
    
    current_balance = passholder['balance']
    current_rides = passholder['rides_left']
    pass_type = passholder['pass_type']

    if pass_type == 'Unlimited Monthly':
        conn.close()
        return True, "Unlimited Pass Validated", 0.0

    if current_rides > 0:
        conn.execute('UPDATE passholders SET rides_left = rides_left - 1 WHERE pass_id = ?', (pass_id,))
        conn.commit()
        conn.close()
        return True, f"1 Ride Deducted ({current_rides - 1} left)", 0.0

    if current_balance >= fare_amount:
        new_balance = round(current_balance - fare_amount, 2)
        conn.execute('UPDATE passholders SET balance = ? WHERE pass_id = ?', (new_balance, pass_id))
        conn.commit()
        conn.close()
        return True, f"${fare_amount:.2f} Deducted (Balance: ${new_balance:.2f})", fare_amount
    
    conn.close()
    return False, "Insufficient Balance / No Rides Left", 0.0

def add_validation_log(pass_id, user_name, status, confidence, liveness_score, fare_deducted=0.0, route='Route 101', message=''):
    conn = get_db_connection()
    conn.execute('''
        INSERT INTO validation_logs (pass_id, user_name, status, confidence, liveness_score, fare_deducted, route, message)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (pass_id, user_name, status, float(confidence), float(liveness_score), float(fare_deducted), route, message))
    conn.commit()
    conn.close()

def get_validation_logs(limit=50):
    conn = get_db_connection()
    logs = conn.execute('SELECT * FROM validation_logs ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    conn.close()
    return [dict(l) for l in logs]

def get_dashboard_stats():
    conn = get_db_connection()
    
    total_validations_today = conn.execute(
        "SELECT COUNT(*) FROM validation_logs WHERE DATE(timestamp) = DATE('now')"
    ).fetchone()[0]
    
    valid_scans_today = conn.execute(
        "SELECT COUNT(*) FROM validation_logs WHERE DATE(timestamp) = DATE('now') AND status = 'VALID'"
    ).fetchone()[0]
    
    spoof_attempts_today = conn.execute(
        "SELECT COUNT(*) FROM validation_logs WHERE DATE(timestamp) = DATE('now') AND status = 'SPOOF_DETECTED'"
    ).fetchone()[0]
    
    duplicate_taps_today = conn.execute(
        "SELECT COUNT(*) FROM validation_logs WHERE DATE(timestamp) = DATE('now') AND status = 'DUPLICATE_TAP'"
    ).fetchone()[0]

    revenue_today = conn.execute(
        "SELECT SUM(fare_deducted) FROM validation_logs WHERE DATE(timestamp) = DATE('now')"
    ).fetchone()[0] or 0.0

    total_passholders = conn.execute("SELECT COUNT(*) FROM passholders").fetchone()[0]
    active_passholders = conn.execute("SELECT COUNT(*) FROM passholders WHERE status = 'ACTIVE'").fetchone()[0]

    conn.close()

    success_rate = (valid_scans_today / total_validations_today * 100) if total_validations_today > 0 else 100.0

    return {
        "total_validations_today": total_validations_today,
        "valid_scans_today": valid_scans_today,
        "spoof_attempts_today": spoof_attempts_today,
        "duplicate_taps_today": duplicate_taps_today,
        "revenue_today": round(revenue_today, 2),
        "success_rate": round(success_rate, 1),
        "total_passholders": total_passholders,
        "active_passholders": active_passholders
    }
