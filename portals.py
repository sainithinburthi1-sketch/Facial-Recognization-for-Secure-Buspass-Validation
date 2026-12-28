"""Isolate the registered service from the disposable demonstration."""
import base64
from datetime import datetime
import hmac
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit, parse_qs

from flask import g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.security import check_password_hash, generate_password_hash

import database as db


def mount(app, factory):
    url = os.getenv('BUSPASS_PORTAL_DATABASE_URL')
    if not url:
        return
    if not db.is_postgres(url) or parse_qs(urlsplit(url).query).get('sslmode') not in (['require'], ['verify-full']):
        raise RuntimeError('Registered service requires a TLS PostgreSQL URL.')
    def derive(label):
        return base64.urlsafe_b64encode(hmac.digest(app.secret_key.encode(), label, 'sha256')).decode()
    config = dict(PUBLIC_DEMO=False, DEMO_MODE=False, DATABASE=url,
                  SECRET_KEY=derive(b'portal-session-v1'), SESSION_COOKIE_NAME='buspass_portal',
                  SESSION_COOKIE_PATH='/portal', SESSION_COOKIE_SECURE=True)
    try:
        from setup_face_models import provision
        detector, recognizer, presentation = provision(Path(app.instance_path)/'portal-models', download=True)
        config.update(FACE_PRESENTATION=presentation, FACE_DETECTOR=detector, FACE_RECOGNIZER=recognizer,
                      FACE_KEY=derive(b'portal-template-v1'),
                      FACE_THRESHOLD=os.getenv('BUSPASS_PORTAL_THRESHOLD', '0.50'))
    except Exception:
        app.logger.warning('Model verification failed. Enrolled passes are blocked.')
    service = factory(config)
    password = os.getenv('BUSPASS_ADMIN_PASSWORD')
    if password and not db.get_user(url,username='admin'):
        if not 12 <= len(password) <= 256:
            raise RuntimeError('Choose an initial administrator password of 12 to 256 characters.')
        with db.connection(url, True) as conn:
            conn.execute("""INSERT INTO users(username,password_hash,role,route)
                SELECT 'admin',?,'admin',? WHERE NOT EXISTS (SELECT 1 FROM users WHERE role='admin')
                ON CONFLICT(username) DO NOTHING""", (generate_password_hash(password), db.ROUTES[0]))
    app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {'/portal': service})
    app.config['PORTAL_READY'] = True


def register(app, staff, csrf_token, username_pattern, pass_pattern, dummy_hash):
    path = app.config['DATABASE']

    @app.post('/api/accounts')
    @staff(admin=True)
    def accounts():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError('Enter account details.')
        identifier, password = data.get('identifier'), data.get('password')
        if not isinstance(identifier,str) or not isinstance(password,str) or not 12 <= len(password) <= 256:
            raise ValueError('Enter an ID and a password of 12 to 256 characters.')
        identifier = identifier.strip()
        if data.get('kind') == 'conductor':
            if not username_pattern.fullmatch(identifier) or data.get('route') not in db.ROUTES:
                raise ValueError('Choose a valid username and a route.')
            db.create_user(path,identifier.lower(),generate_password_hash(password),'driver',data['route'])
            return jsonify(success=True,message='Conductor account created.'),201
        if data.get('kind') != 'passenger' or not pass_pattern.fullmatch(identifier.upper()):
            raise ValueError('Enter a registered pass ID.')
        hashed = generate_password_hash(password)
        with db.connection(path,True) as conn:
            row = conn.execute('SELECT id FROM passholders WHERE pass_id=?',(identifier.upper(),)).fetchone()
            if not row:
                raise ValueError('Create the pass first.')
            conn.execute("""INSERT INTO passenger_accounts(holder_id,password_hash,session_key)
                VALUES(?,?,?) ON CONFLICT(holder_id) DO UPDATE SET
                password_hash=excluded.password_hash,session_key=excluded.session_key""",
                (row['id'],hashed,secrets.token_urlsafe(32)))
            db._audit(conn,g.user['id'],'SET_PASSENGER_ACCESS',identifier.upper())
        return jsonify(success=True,message='Passenger password saved. Previous passenger sessions were revoked.')

    @app.route('/passenger',methods=['GET','POST'])
    def passenger():
        def signin(error=None,status=200):
            return render_template('passenger.html',csrf=csrf_token(),error=error),status
        if request.method == 'POST':
            pid = request.form.get('pass_id','').strip().upper()
            password = request.form.get('password','')
            if not db.rate_allowed(path,'passenger:global',120,300) or not db.rate_allowed(
                    path,'passenger:'+str(request.remote_addr),12,300):
                return signin('Too many attempts. Try again in five minutes.',429)
            with db.connection(path) as conn:
                account = conn.execute("""SELECT a.* FROM passenger_accounts a
                    JOIN passholders p ON p.id=a.holder_id WHERE p.pass_id=?""",(pid[:33],)).fetchone()
            valid = len(password)<=256 and check_password_hash(account['password_hash'] if account else dummy_hash,password)
            if not valid or not account:
                return signin('Invalid pass ID or password.',401)
            session.clear()
            session.permanent = True
            session['passenger_key'] = account['session_key']
            return redirect(url_for('passenger'))
        key = session.get('passenger_key')
        if not key:
            return signin()
        with db.connection(path) as conn:
            rider = conn.execute("""SELECT p.*, EXISTS(SELECT 1 FROM biometrics b WHERE b.holder_id=p.id) AS enrolled
                FROM passholders p JOIN passenger_accounts a ON a.holder_id=p.id WHERE a.session_key=?""",(key,)).fetchone()
            if not rider:
                session.clear()
                return signin('Access changed. Please sign in again.')
            rows = conn.execute("""SELECT timestamp,route,fare_paise,transaction_id,message,balance_after,rides_after FROM validation_logs
                WHERE pass_id=? AND status='VALID' ORDER BY timestamp DESC,id DESC LIMIT 50""",(rider['pass_id'],)).fetchall()
        rides = [dict(row,when=datetime.fromtimestamp(row['timestamp'],db.TZ).strftime('%d %b %Y · %H:%M')) for row in rows]
        status = db.eligibility(rider,rider['route'])[0]
        return render_template('passenger.html',csrf=csrf_token(),rider=rider,rides=rides,
                               status='ACTIVE' if status=='ELIGIBLE' else status)

    @app.post('/passenger/logout')
    def passenger_logout():
        session.clear()
        return redirect(url_for('passenger'))
