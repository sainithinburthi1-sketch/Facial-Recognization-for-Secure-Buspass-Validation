"""Flask application factory. All operational routes require authenticated staff."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import uuid
from datetime import date, timedelta
from functools import wraps
from pathlib import Path

import click
from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

import database as db
from face_engine import FaceEngine, FaceError, MotionChecks
from demo_data import DEMO_IDS
from public_demo import PublicSandbox

PASS_ID_PATTERN=re.compile(r'[A-Z0-9][A-Z0-9-]{2,31}\Z')
USERNAME_PATTERN=re.compile(r'[a-zA-Z0-9_.-]{3,64}\Z')
DUMMY_HASH=generate_password_hash(secrets.token_urlsafe(32))


def create_app(test_config=None):
    app=Flask(__name__,instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.getenv('BUSPASS_SECRET_KEY'),
        DATABASE=os.getenv('BUSPASS_DB',str(Path(app.instance_path)/('demo.sqlite3' if os.getenv('BUSPASS_DEMO_MODE')=='1' else 'buspass.sqlite3'))),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.getenv('BUSPASS_LOCAL_HTTP')!='1',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=11*1024*1024, FARE_PAISE=int(os.getenv('BUSPASS_FARE_PAISE','250')),
        COOLDOWN=30, TESTING=False,
        FACE_DETECTOR=os.getenv('BUSPASS_FACE_DETECTOR'), FACE_RECOGNIZER=os.getenv('BUSPASS_FACE_RECOGNIZER'),
        FACE_PRESENTATION=os.getenv('BUSPASS_FACE_PRESENTATION'),
        FACE_KEY=os.getenv('BUSPASS_FACE_KEY'), FACE_THRESHOLD=os.getenv('BUSPASS_FACE_THRESHOLD'),
        DEMO_MODE=os.getenv('BUSPASS_DEMO_MODE')=='1',
        PUBLIC_DEMO=os.getenv('BUSPASS_PUBLIC_DEMO')=='1',
    )
    if test_config:
        app.config.update(test_config)
    if not isinstance(app.config['SECRET_KEY'],str) or len(app.config['SECRET_KEY'])<32:
        raise RuntimeError('Set BUSPASS_SECRET_KEY to a new random secret of at least 32 characters.')
    if not 1<=app.config['FARE_PAISE']<=100_000:
        raise RuntimeError('BUSPASS_FARE_PAISE must be between 1 and 100000.')
    public=app.config['PUBLIC_DEMO']
    if app.config['DEMO_MODE'] and db.is_postgres(app.config['DATABASE']):
        raise RuntimeError('Public demo and local demo require isolated SQLite databases.')
    if public and (not app.config['DEMO_MODE'] or Path(app.config['DATABASE']).name!='demo.sqlite3'
                   or any(app.config[k] is not None for k in ('FACE_DETECTOR','FACE_RECOGNIZER','FACE_KEY','FACE_THRESHOLD','FACE_PRESENTATION'))):
        raise RuntimeError('Public demo requires demo mode, demo.sqlite3 and no face configuration.')
    db.init_db(app.config['DATABASE'])
    sandbox=PublicSandbox(Path(app.config['DATABASE']).parent/'sandboxes') if public else None
    engine=FaceEngine(app.config['FACE_DETECTOR'],app.config['FACE_RECOGNIZER'],app.config['FACE_KEY'],app.config['FACE_THRESHOLD'],app.config['FACE_PRESENTATION'])
    app.extensions['face_engine']=engine
    motion = app.extensions['motion_checks'] = MotionChecks()

    registration = app.extensions['registration_checks'] = MotionChecks(enrollment=True)

    def motion_binding(identifier, encrypted):
        return (g.user['id'], g.user['route'], identifier, hashlib.sha256(encrypted).digest())

    path=lambda: g.demo_path if public and getattr(g,'demo_path',None) else app.config['DATABASE']

    def fail(message,status=400):
        return jsonify(success=False,error=message),status

    def payload():
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            raise ValueError('Request must contain a JSON object.')
        return data

    def csrf_token():
        if 'csrf' not in session:
            session['csrf']=secrets.token_urlsafe(32)
        return session['csrf']

    def valid_csrf():
        provided=request.headers.get('X-CSRF-Token','') if request.path.startswith('/api/') else request.form.get('csrf','')
        return bool(session.get('csrf')) and provided.isascii() and hmac.compare_digest(session['csrf'],provided)

    def staff(admin=False):
        def decorate(fn):
            @wraps(fn)
            def wrapped(*args,**kwargs):
                if not g.user:
                    if request.path.startswith('/api/'):
                        return fail('Authentication required.',401)
                    return redirect(url_for('login'))
                if admin and g.user['role']!='admin':
                    return fail('Administrator access required.',403)
                return fn(*args,**kwargs)
            return wrapped
        return decorate

    @app.before_request
    def protect():
        g.demo_path=sandbox.resolve(session.get('demo_token')) if public else None
        if public and not g.demo_path:
            if 'demo_token' in session: session.clear()
            g.user=None
        else:
            g.user=db.get_user(path(),id=session['user_id']) if isinstance(session.get('user_id'),int) else None
        if g.user and not g.user['active']:
            session.clear(); g.user=None
        if request.path.startswith('/api/') and not g.user:
            return fail('Authentication required.',401)
        if request.method in ('POST','PUT','PATCH','DELETE') and not valid_csrf():
            return fail('Invalid CSRF token. Reload the page.',403)
        if request.path.startswith('/api/') and g.user:
            group, limit = {
                '/api/face/compare': ('capture', 80),
                '/api/face/start': ('motion', 12),
                '/api/enroll_face/start': ('registration-start', 10),
                '/api/enroll_face/capture': ('registration-capture', 70),
                '/api/enroll_face': ('enroll', 25),
            }.get(request.path, ('general', 180))
            bucket = f"api:{g.user['id']}:{group}"
            if not db.rate_allowed(path(),bucket,limit,60):
                return fail('Too many requests; wait and retry.',429)

    @app.after_request
    def headers(response):
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Permissions-Policy']='camera=(self), microphone=(), geolocation=()'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        if app.config['SESSION_COOKIE_SECURE']:
            response.headers['Strict-Transport-Security']='max-age=31536000'
        return response

    @app.errorhandler(ValueError)
    def invalid(exc):
        return fail(str(exc) if type(exc) in (ValueError,FaceError) else 'Invalid request.')

    @app.errorhandler(sqlite3.IntegrityError)
    def conflict(exc):
        app.logger.warning('Database constraint rejected a request.')
        return fail('Duplicate identifier or invalid record.',409)

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return fail(exc.name,exc.code)

    @app.errorhandler(Exception)
    def unexpected(exc):
        app.logger.exception('Request failed')
        return fail('An internal error occurred. Please retry.',500)

    @app.route('/healthz')
    def health():
        with db.connection(path()) as conn:
            conn.execute('SELECT 1').fetchone()
        return jsonify(status='ok')

    @app.route('/admin/login', methods=['GET', 'POST'])
    def admin_login():
        if public:
            return fail('Admin sign-in is unavailable in the public demo.', 404)
        return staff_sign_in(admin_only=True)

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        return staff_sign_in(admin_only=False)

    def staff_sign_in(admin_only):
        def page(error=None, status=200):
            return render_template('login.html', csrf=csrf_token(), error=error,
                                   public_demo=public, admin_only=admin_only), status

        destination = url_for('index', _anchor='add-passenger') if admin_only else url_for('index')
        if request.method == 'GET':
            if g.user and (not admin_only or g.user['role'] == 'admin'):
                return redirect(destination)
            return page()
        if public:
            return fail('Staff login is disabled in this public sandbox.',403)
        username=request.form.get('username','').strip().lower()
        password=request.form.get('password','')
        if not db.rate_allowed(path(),'login:global',120,300) or not db.rate_allowed(path(),'login:'+str(request.remote_addr),12,300):
            return page('Too many login attempts. Try again later.', 429)
        user=db.get_user(path(),username=username) if USERNAME_PATTERN.fullmatch(username) else None
        valid=bool(password) and len(password)<=256 and check_password_hash(user['password_hash'] if user else DUMMY_HASH,password)
        if not user or not user['active'] or not valid or (admin_only and user['role'] != 'admin'):
            return page('Invalid username or password.', 401)
        session.clear()
        session['user_id']=user['id']
        session.permanent=True
        csrf_token()
        return redirect(destination)

    @app.post('/demo/start')
    def start_demo():
        if not public:
            return fail('Public sandbox is disabled.',404)
        if not db.rate_allowed(app.config['DATABASE'],'demo-start',80,300):
            return render_template('login.html',csrf=csrf_token(),error='Demo busy. Try again later.',public_demo=True),429
        token=sandbox.create()
        if token is None:
            return render_template('login.html',csrf=csrf_token(),error='All demo sessions are occupied. Try again later.',public_demo=True),503
        session.clear()
        session['demo_token']=token
        session['user_id']=1
        session.permanent=True
        csrf_token()
        return redirect(url_for('index'))

    @app.post('/logout')
    @staff()
    def logout():
        session.clear()
        return redirect(url_for('login'))

    @app.get('/demo-models/<name>')
    @staff()
    def browser_model(name):
        from browser_models import ASSETS, DIRECTORY, install
        from flask import send_from_directory
        if name not in ASSETS or (not public and
                (not engine.available or name.startswith('face_recognition_model'))):
            return fail('Not found.',404)
        try:
            install()
        except Exception:
            app.logger.exception('Browser model package unavailable')
            return fail('Camera models unavailable. Retry or continue manually.',503)
        return send_from_directory(DIRECTORY,name)

    @app.get('/')
    @staff()
    def index():
        return render_template('index.html', user=g.user, csrf=csrf_token(),routes=db.ROUTES, pass_types=db.PASS_TYPES,statuses=db.STATUSES,face_available=engine.available,presentation=engine.presentation is not None,demo=app.config['DEMO_MODE'],public_demo=public,fare_paise=app.config['FARE_PAISE'])

    def pass_id(value):
        if not isinstance(value,str) or not PASS_ID_PATTERN.fullmatch(value.strip().upper()):
            raise ValueError('Pass ID must be 3–32 letters, digits or hyphens.')
        identifier=value.strip().upper()
        if public and identifier not in DEMO_IDS:
            raise ValueError('Use one of the fictional pass IDs shown in the public demo.')
        return identifier

    def bounded_int(value,label,maxval):
        if type(value) is not int or not 0<=value<=maxval:
            raise ValueError(f'{label} must be an integer from 0 to {maxval}.')
        return value

    def normalize(data,creating):
        name=data.get('name')
        if not isinstance(name,str) or not 1<=len(name.strip())<=100 or any(ord(c)<32 for c in name):
            raise ValueError('Name must contain 1–100 printable characters.')
        kind=data.get('pass_type'); route=data.get('route'); status=data.get('status','ACTIVE')
        if kind not in db.PASS_TYPES or route not in (*db.ROUTES,'All Routes') or status not in db.STATUSES:
            raise ValueError('Invalid pass type, route or status.')
        expiry=data.get('expiry_date')
        if not isinstance(expiry,str):
            raise ValueError('Expiry date is required.')
        try:
            expiry=date.fromisoformat(expiry).isoformat()
        except ValueError:
            raise ValueError('Expiry date must be a valid ISO date.') from None
        values=dict(name=name.strip(),pass_type=kind,route=route,status=status,expiry_date=expiry,balance_paise=bounded_int(data.get('balance_paise'), 'Balance (paise)',100_000_000),rides_left=bounded_int(data.get('rides_left'),'Rides',100_000))
        if creating:
            values['pass_id']=pass_id(data.get('pass_id') or ('BP-'+uuid.uuid4().hex[:16].upper()))
        else:
            values['version']=bounded_int(data.get('version'),'Version',10**9)
        return values

    def page_number(key, default, minimum, maximum):
        value = request.args.get(key, str(default))
        if not re.fullmatch(r'[0-9]{1,7}', value) or not minimum <= int(value) <= maximum:
            raise ValueError(f'{key} must be between {minimum} and {maximum}.')
        return int(value)

    def holder_page(query=''):
        offset = page_number('offset', 0, 0, 1_000_000)
        rows = db.list_holders(path(), limit=101, offset=offset, query=query)
        return jsonify(success=True, data=rows[:100], has_more=len(rows)>100 and offset<1_000_000)

    @app.get('/api/passholders')
    @staff(admin=True)
    def list_passholders():
        return holder_page()

    @app.post('/api/passholders/search')
    @staff(admin=True)
    def search_passholders():
        # Keep names and pass IDs out of URLs and standard HTTP access logs.
        query = payload().get('query')
        if not isinstance(query, str) or len(query)>100 or not query.isprintable():
            raise ValueError('Enter up to 100 printable characters.')
        return holder_page(query.strip())

    @app.post('/api/passholders')
    @staff(admin=True)
    def create_passholder():
        return jsonify(success=True,data=db.save_holder(path(),normalize(payload(),True),g.user['id'])),201

    @app.put('/api/passholders/<int:holder_id>')
    @staff(admin=True)
    def update_passholder(holder_id):
        row=db.save_holder(path(),normalize(payload(),False),g.user['id'],holder_id)
        return jsonify(success=True,data=row) if row else fail('Pass not found.',404)

    @app.delete('/api/passholders/<int:holder_id>')
    @staff(admin=True)
    def delete_passholder(holder_id):
        return jsonify(success=True) if db.delete_holder(path(),holder_id,g.user['id']) else fail('Pass not found.',404)

    @app.post('/api/check')
    @staff()
    def check_pass():
        p=db.holder(path(),pass_id(payload().get('pass_id')))
        status,message=db.eligibility(p,g.user['route'])
        allowed=p and p['route'] in ('All Routes',g.user['route'])
        details={k:p[k] for k in ('name','pass_id','pass_type','route','expiry_date','balance_paise','rides_left','enrolled')} if allowed else None
        return jsonify(success=True,status=status,message=message,passholder=details)

    @app.post('/api/validate')
    @staff()
    def validate():
        data=payload(); identifier=pass_id(data.get('pass_id'))
        if data.get('confirmed') is not True:
            return fail('Staff must explicitly confirm that the physical proof was inspected.')
        try:
            req_id=str(uuid.UUID(data.get('request_id','')))
        except (ValueError,AttributeError,TypeError):
            return fail('A valid UUID request_id is required.')
        def verified(encrypted):
            return engine.available and motion.consume(
                csrf_token(), motion_binding(identifier, encrypted), data.get('proof'))

        result=db.validate_ride(path(), identifier, g.user, req_id, app.config['FARE_PAISE'],
                                app.config['COOLDOWN'], check_motion=verified)
        return jsonify(success=True,validation=result)

    @app.get('/api/stats')
    @staff()
    def stats():
        return jsonify(success=True,data=db.stats(path(),g.user))

    @app.get('/api/logs')
    @staff()
    def logs():
        limit=page_number('limit', 50, 1, 100)
        offset=page_number('offset', 0, 0, 1_000_000)
        return jsonify(success=True,data=db.logs(path(),g.user,limit,offset))

    @app.post('/api/enroll_face/cancel')
    @staff(admin=True)
    def cancel_enrollment():
        registration.cancel(csrf_token(), payload().get('token'))
        return jsonify(success=True)

    @app.post('/api/enroll_face/start')
    @app.post('/api/enroll_face/capture')
    @app.post('/api/enroll_face')
    @staff(admin=True)
    def enroll():
        data=payload(); identifier=pass_id(data.get('pass_id'))
        if data.get('consent') is not True:
            return fail('Explicit passenger consent is required before enrollment.')
        if not engine.available:
            return fail('Face comparison is disabled; provision the models and encryption key first.',503)
        if 'frames' in data:
            return fail('A live motion check is required. Refresh the page and start enrollment.')
        holder = db.holder(path(),identifier)
        if not holder:
            return fail('Pass not found.',404)
        current = db.get_template(path(),identifier)
        previous = current['template'] if current else None
        binding = (motion_binding(identifier, previous or b''), holder['id'], engine.model_id)
        if request.path.endswith('/start'):
            return jsonify(success=True, **registration.start(csrf_token(),binding))
        if request.path.endswith('/capture'):
            step = registration.advance(csrf_token(),binding,data.get('token'),engine,
                                        data.get('image'),None)
            return jsonify(success=True, **step)
        encrypted = registration.consume(csrf_token(), binding, data.get('proof'))
        if not encrypted:
            return fail('Complete a fresh enrollment motion check before saving.')
        if not db.save_template(path(),identifier,encrypted,engine.model_id,g.user['id'],
                                expected=(holder['id'], previous)):
            return fail('Pass or template changed. Start enrollment again.',409)
        return jsonify(success=True,message='Motion check passed. Encrypted face template stored. Raw images were not saved.')

    @app.delete('/api/face/<identifier>')
    @staff(admin=True)
    def revoke(identifier):
        return jsonify(success=True,deleted=db.revoke_template(path(),pass_id(identifier),g.user['id']))

    @app.post('/api/face/start')
    @app.post('/api/face/compare')
    @staff()
    def compare():
        data=payload(); identifier=pass_id(data.get('pass_id'))
        if data.get('consent') is not True:
            return fail('Passenger consent is required for camera comparison.')
        if not engine.available:
            return fail('Face comparison is disabled.',503)
        if db.eligibility(db.holder(path(),identifier),g.user['route'])[0]!='ELIGIBLE':
            return fail('Pass is not eligible for comparison.',403)
        template=db.get_template(path(),identifier)
        if not template:
            return fail('No enrolled template; use the manual proof alternative.',404)
        binding = motion_binding(identifier, template['template'])
        if request.path == '/api/face/start':
            result = motion.start(csrf_token(), binding)
        else:
            result = motion.advance(csrf_token(), binding, data.get('token'), engine,
                                    data.get('image'), template)
        return jsonify(success=True, **result)

    @app.get('/api/audit')
    @staff(admin=True)
    def audit():
        with db.connection(path()) as conn:
            rows=conn.execute('SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100').fetchall()
            return jsonify(success=True,data=[dict(r) for r in rows])

    @app.cli.command('create-user')
    @click.option('--username',prompt=True)
    @click.option('--role',type=click.Choice(['admin','driver']),prompt=True)
    @click.option('--route',type=click.Choice(db.ROUTES),prompt=True)
    @click.password_option(confirmation_prompt=True)
    def create_user(username,role,route,password):
        if public: raise click.ClickException('Staff accounts are unavailable in public demo mode.')
        username=username.strip().lower()
        if not USERNAME_PATTERN.fullmatch(username) or not 12<=len(password)<=256:
            raise click.ClickException('Use a 3–64 character username and password of 12–256 characters.')
        try:
            db.create_user(path(),username,generate_password_hash(password),role,route)
        except sqlite3.IntegrityError:
            raise click.ClickException('Username already exists.') from None
        click.echo('Staff account created.')

    @app.cli.command('disable-user')
    @click.argument('username')
    def disable_user(username):
        with db.connection(path(),True) as conn:
            result=conn.execute('UPDATE users SET active=0 WHERE username=?',(username.lower(),))
        click.echo('Account disabled.' if result.rowcount else 'No matching account.')

    import portals
    if public:
        portals.mount(app, create_app)
    else:
        portals.register(app, staff, csrf_token, USERNAME_PATTERN, PASS_ID_PATTERN, DUMMY_HASH)
    return app


if __name__=='__main__':
    create_app().run(host='127.0.0.1',port=5000,debug=False)
