"""Persistent data access and atomic validation; currency is integer paise."""
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROUTES = ('Route 101', 'City Express', 'Route 42')
PASS_TYPES = ('Standard Pass', 'Monthly Commuter', 'Student Pass', 'Senior Pass', 'Unlimited Monthly')
STATUSES = ('ACTIVE', 'SUSPENDED', 'EXPIRED')
TZ = ZoneInfo('Asia/Kolkata')


def today():
    return datetime.now(TZ).date()


def is_postgres(path):
    return str(path).startswith(('postgresql://', 'postgres://'))


@contextmanager
def connection(path, write=False):
    if is_postgres(path):
        from postgres import Postgres, connect
        with connect(path) as raw:
            yield Postgres(raw)
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        if write:
            conn.execute('BEGIN IMMEDIATE')
        yield conn
        if write:
            conn.commit()
    except BaseException:
        if write:
            conn.rollback()
        raise
    finally:
        conn.close()


def init_db(path):
    with connection(path) as conn:
        if is_postgres(path):
            conn.execute('SELECT pg_advisory_xact_lock(74001)')
        else:
            conn.execute('PRAGMA journal_mode=WAL')
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','driver')),
            route TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
        );
        CREATE TABLE IF NOT EXISTS passholders (
            id INTEGER PRIMARY KEY, pass_id TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
            pass_type TEXT NOT NULL, route TEXT NOT NULL, expiry_date TEXT NOT NULL,
            balance_paise INTEGER NOT NULL CHECK(balance_paise>=0),
            rides_left INTEGER NOT NULL CHECK(rides_left>=0), status TEXT NOT NULL
                CHECK(status IN ('ACTIVE','SUSPENDED','EXPIRED')),
            updated_at INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS passenger_accounts (
            holder_id INTEGER PRIMARY KEY REFERENCES passholders(id) ON DELETE CASCADE,
            password_hash TEXT NOT NULL, session_key TEXT UNIQUE NOT NULL
        );
        CREATE TABLE IF NOT EXISTS biometrics (
            holder_id INTEGER PRIMARY KEY REFERENCES passholders(id) ON DELETE CASCADE,
            template BLOB NOT NULL, model_id TEXT NOT NULL, consent_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS validation_logs (
            id INTEGER PRIMARY KEY, transaction_id TEXT UNIQUE NOT NULL,
            request_id TEXT NOT NULL, operator_id INTEGER NOT NULL REFERENCES users(id),
            timestamp INTEGER NOT NULL, pass_id TEXT NOT NULL, route TEXT NOT NULL,
            status TEXT NOT NULL, fare_paise INTEGER NOT NULL CHECK(fare_paise>=0),
            message TEXT NOT NULL, balance_after INTEGER, rides_after INTEGER,
            UNIQUE(operator_id, request_id)
        );
        CREATE INDEX IF NOT EXISTS logs_pass_time ON validation_logs(pass_id,timestamp DESC);
        CREATE INDEX IF NOT EXISTS logs_date ON validation_logs(timestamp DESC);
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY, operator_id INTEGER NOT NULL REFERENCES users(id),
            timestamp INTEGER NOT NULL, action TEXT NOT NULL, pass_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rate_limits (
            bucket TEXT PRIMARY KEY, window_start INTEGER NOT NULL, count INTEGER NOT NULL
        );
        ''')


def rate_allowed(path, bucket, limit, window):
    now = int(time.time())
    with connection(path, True) as conn:
        if is_postgres(path):
            conn.execute('SELECT pg_advisory_xact_lock(74002,hashtext(?))',(bucket,))
        row = conn.execute('SELECT * FROM rate_limits WHERE bucket=?', (bucket,)).fetchone()
        if not row or row['window_start'] + window <= now:
            conn.execute('INSERT INTO rate_limits VALUES (?,?,1) ON CONFLICT(bucket) DO UPDATE SET window_start=excluded.window_start,count=1', (bucket, now))
            return True
        if row['count'] >= limit:
            return False
        conn.execute('UPDATE rate_limits SET count=count+1 WHERE bucket=?', (bucket,))
        return True


def create_user(path, username, password_hash, role, route):
    with connection(path, True) as conn:
        conn.execute('INSERT INTO users(username,password_hash,role,route) VALUES(?,?,?,?)', (username,password_hash,role,route))


def get_user(path, username=None, id=None):
    with connection(path) as conn:
        row = conn.execute('SELECT * FROM users WHERE '+('id=?' if id is not None else 'username=?'), (id if id is not None else username,)).fetchone()
        return dict(row) if row else None


def _audit(conn, actor, action, pass_id):
    conn.execute('INSERT INTO audit_logs(operator_id,timestamp,action,pass_id) VALUES(?,?,?,?)', (actor,int(time.time()),action,pass_id))


def holder(path, pass_id):
    with connection(path) as conn:
        row = conn.execute('SELECT p.*, EXISTS(SELECT 1 FROM biometrics b WHERE b.holder_id=p.id) AS enrolled FROM passholders p WHERE pass_id=?',(pass_id,)).fetchone()
        return dict(row) if row else None


def list_holders(path, limit=100, offset=0, query=''):
    sql = """SELECT p.*, EXISTS(SELECT 1 FROM biometrics b WHERE b.holder_id=p.id) AS enrolled
             FROM passholders p"""
    params = []
    if query:
        # Treat wildcard characters as text on both SQLite and PostgreSQL.
        literal = query.replace('!', '!!').replace('%', '!%').replace('_', '!_')
        sql += """ WHERE LOWER(p.pass_id) LIKE LOWER(?) ESCAPE '!'
                      OR LOWER(p.name) LIKE LOWER(?) ESCAPE '!'"""
        params.extend([f'%{literal}%'] * 2)
    sql += ' ORDER BY p.id DESC LIMIT ? OFFSET ?'
    with connection(path) as conn:
        return [dict(row) for row in conn.execute(sql, (*params, limit, offset))]


def save_holder(path, values, actor, id=None):
    now = int(time.time())
    fields = ('name','pass_type','route','expiry_date','balance_paise','rides_left','status')
    with connection(path, True) as conn:
        if id is None:
            if conn.execute("SELECT 1 FROM audit_logs WHERE pass_id=? AND action='DELETE_PASS_AND_TEMPLATE'", (values['pass_id'],)).fetchone():
                raise ValueError('Deleted pass identifiers cannot be reused.')
            conn.execute('INSERT INTO passholders(pass_id,name,pass_type,route,expiry_date,balance_paise,rides_left,status,updated_at) VALUES(?,?,?,?,?,?,?,?,?)', (values['pass_id'],*(values[k] for k in fields),now))
            pass_id=values['pass_id']
            _audit(conn,actor,'CREATE_PASS',pass_id)
        else:
            old=conn.execute('SELECT * FROM passholders WHERE id=?' + (' FOR UPDATE' if is_postgres(path) else ''),(id,)).fetchone()
            if not old:
                return None
            pass_id=old['pass_id']
            if old['version']!=values['version']:
                raise ValueError('Pass changed since it was loaded. Refresh and try again.')
            conn.execute('UPDATE passholders SET name=?,pass_type=?,route=?,expiry_date=?,balance_paise=?,rides_left=?,status=?,updated_at=?,version=version+1 WHERE id=?', (*(values[k] for k in fields),now,id))
            _audit(conn,actor,'UPDATE_PASS',pass_id)
    return holder(path,pass_id)


def delete_holder(path,id,actor):
    with connection(path,True) as conn:
        row=conn.execute('SELECT pass_id FROM passholders WHERE id=?' + (' FOR UPDATE' if is_postgres(path) else ''),(id,)).fetchone()
        if not row:
            return False
        _audit(conn,actor,'DELETE_PASS_AND_TEMPLATE',row['pass_id'])
        conn.execute('DELETE FROM passholders WHERE id=?',(id,))
        return True


def save_template(path,pass_id,template,model_id,actor,*,expected=None):
    with connection(path,True) as conn:
        row=conn.execute('SELECT id FROM passholders WHERE pass_id=?' + (' FOR UPDATE' if is_postgres(path) else ''),(pass_id,)).fetchone()
        if not row:
            return False
        if expected is not None:
            existing = conn.execute('SELECT template FROM biometrics WHERE holder_id=?' +
                                    (' FOR UPDATE' if is_postgres(path) else ''),(row['id'],)).fetchone()
            if expected != (row['id'], existing['template'] if existing else None):
                return False
        conn.execute('INSERT INTO biometrics VALUES(?,?,?,?) ON CONFLICT(holder_id) DO UPDATE SET template=excluded.template,model_id=excluded.model_id,consent_at=excluded.consent_at', (row['id'],template,model_id,int(time.time())))
        _audit(conn,actor,'ENROLL_CONSENTED_TEMPLATE',pass_id)
        return True


def get_template(path,pass_id):
    with connection(path) as conn:
        row=conn.execute('SELECT b.* FROM biometrics b JOIN passholders p ON p.id=b.holder_id WHERE p.pass_id=?',(pass_id,)).fetchone()
        return dict(row) if row else None


def revoke_template(path,pass_id,actor):
    with connection(path,True) as conn:
        result=conn.execute('DELETE FROM biometrics WHERE holder_id=(SELECT id FROM passholders WHERE pass_id=?)',(pass_id,))
        if result.rowcount:
            _audit(conn,actor,'REVOKE_TEMPLATE',pass_id)
        return bool(result.rowcount)


def eligibility(p,route):
    if not p:
        return 'NO_PASS','Pass not found.'
    if p['status']=='EXPIRED' or p['expiry_date']<today().isoformat():
        return 'EXPIRED','Pass has expired.'
    if p['status']!='ACTIVE':
        return 'SUSPENDED','Pass is not active.'
    if p['route'] not in ('All Routes',route):
        return 'UNAUTHORIZED_ROUTE','Pass is not authorized for this route.'
    return 'ELIGIBLE','Pass is eligible; inspect the passenger’s proof before confirming.'


def validate_ride(path,pass_id,operator,request_id,fare_paise=250, cooldown=30, check_motion=None):
    """Serialize eligibility, duplicate detection, debit and receipt recording."""
    with connection(path,True) as conn:
        if is_postgres(path):
            conn.execute('SELECT pg_advisory_xact_lock(74002,hashtext(?))',(str(operator["id"])+":"+request_id,))
        previous=conn.execute('SELECT * FROM validation_logs WHERE operator_id=? AND request_id=?',(operator['id'],request_id)).fetchone()
        if previous:
            if previous['pass_id']!=pass_id or previous['route']!=operator['route']:
                raise ValueError('Request ID already used for another validation.')
            return {**dict(previous),'replayed':True}
        p=conn.execute('SELECT * FROM passholders WHERE pass_id=?' + (' FOR UPDATE' if is_postgres(path) else ''),(pass_id,)).fetchone()
        now=int(time.time())
        status,message=eligibility(p,operator['route'])
        charged=0
        can_view=p and p['route'] in ('All Routes',operator['route'])
        balance=p['balance_paise'] if can_view else None
        rides=p['rides_left'] if can_view else None
        if status=='ELIGIBLE':
            # Lock the pass before inspecting its current enrollment. Replays of
            # an existing receipt above never charge twice or consume a new grant.
            template = conn.execute('SELECT template FROM biometrics WHERE holder_id=?',
                                    (p['id'],)).fetchone()
            if template and (not check_motion or not check_motion(template['template'])):
                raise ValueError('Complete a fresh face and motion check for this enrolled pass.')
            last=conn.execute("SELECT timestamp FROM validation_logs WHERE pass_id=? AND status='VALID' ORDER BY timestamp DESC LIMIT 1",(pass_id,)).fetchone()
            if last and now-last['timestamp']<cooldown:
                status,message='DUPLICATE_TAP','Recent successful validation; no fare deducted.'
            elif p['pass_type']=='Unlimited Monthly':
                status,message='VALID','Unlimited monthly pass validated.'
            elif rides>0:
                rides-=1
                status,message='VALID','One prepaid ride deducted.'
            elif balance>=fare_paise:
                balance-=fare_paise
                charged=fare_paise
                status,message='VALID','Fare deducted.'
            else:
                status,message='INSUFFICIENT_BALANCE','Insufficient balance or rides.'
            if status=='VALID':
                conn.execute('UPDATE passholders SET balance_paise=?,rides_left=?,updated_at=?,version=version+1 WHERE id=?',(balance,rides,now,p['id']))
        transaction_id=uuid.uuid4().hex
        conn.execute('''INSERT INTO validation_logs(transaction_id,request_id,operator_id,timestamp,pass_id,route,status,fare_paise,message,balance_after,rides_after) VALUES(?,?,?,?,?,?,?,?,?,?,?)''', (transaction_id,request_id,operator['id'],now,pass_id,operator['route'],status,charged,message,balance,rides))
        row=conn.execute('SELECT * FROM validation_logs WHERE transaction_id=?',(transaction_id,)).fetchone()
        return {**dict(row),'replayed':False}


def logs(path,operator,limit=50,offset=0):
    with connection(path) as conn:
        if operator['role']=='admin':
            rows=conn.execute('SELECT * FROM validation_logs ORDER BY id DESC LIMIT ? OFFSET ?',(limit,offset))
        else:
            rows=conn.execute('SELECT * FROM validation_logs WHERE operator_id=? ORDER BY id DESC LIMIT ? OFFSET ?',(operator['id'],limit,offset))
        return [dict(r) for r in rows]


def stats(path,operator):
    start=int(datetime.combine(today(),datetime.min.time(),tzinfo=TZ).timestamp())
    with connection(path) as conn:
        where='timestamp>=?'
        args=[start]
        if operator['role']!='admin':
            where+=' AND operator_id=?'; args.append(operator['id'])
        row=conn.execute(f"SELECT COUNT(*) AS total, SUM(CASE WHEN status='VALID' THEN 1 ELSE 0 END) AS valid, SUM(CASE WHEN status='DUPLICATE_TAP' THEN 1 ELSE 0 END) AS duplicate, SUM(fare_paise) AS revenue FROM validation_logs WHERE {where}",args).fetchone()
        return dict(total=row['total'],valid=int(row['valid'] or 0),duplicate=int(row['duplicate'] or 0),revenue_paise=int(row['revenue'] or 0))
