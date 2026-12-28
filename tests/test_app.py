from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import uuid
import os

import pytest
from werkzeug.security import generate_password_hash

import database as db
from app import create_app


@pytest.fixture
def app(tmp_path):
    url=os.getenv('BUSPASS_TEST_POSTGRES')
    if url:
        from postgres import connect
        schema='test_'+uuid.uuid4().hex
        with connect(url) as conn:
            conn.execute('CREATE SCHEMA '+schema)
        from urllib.parse import quote
        path=url+('&' if '?' in url else '?')+'options='+quote('-csearch_path='+schema)
    else:
        path=str(tmp_path/'test.sqlite3')
    app=create_app({'TESTING':True,'SECRET_KEY':'test-secret-'*4,'DATABASE':path,'SESSION_COOKIE_SECURE':False,'FACE_DETECTOR':None,'FACE_RECOGNIZER':None,'FACE_KEY':None,'FACE_THRESHOLD':None})
    for name,role,route in [('admin','admin','Route 101'),('driver','driver','Route 101'),('other','driver','City Express')]:
        db.create_user(app.config['DATABASE'],name,generate_password_hash('test-password-long'),role,route)
    try:
        yield app
    finally:
        if url:
            with connect(url) as conn:
                conn.execute('DROP SCHEMA '+schema+' CASCADE')


def login(app,name='admin'):
    c=app.test_client()
    assert c.get('/login').status_code==200
    with c.session_transaction() as s: csrf=s['csrf']
    response=c.post('/login',data={'username':name,'password':'test-password-long','csrf':csrf})
    assert response.status_code==302
    with c.session_transaction() as s: csrf=s['csrf']
    return c,{'X-CSRF-Token':csrf}


def record(**overrides):
    return dict(pass_id='TEST-101',name='Test rider',pass_type='Standard Pass',route='Route 101',expiry_date=(db.today()+timedelta(days=30)).isoformat(),balance_paise=1000,rides_left=0,status='ACTIVE',**{}) | overrides


def create_holder(c,h,**overrides):
    r=c.post('/api/passholders',json=record(**overrides),headers=h)
    assert r.status_code==201,r.json
    return r.json['data']


def validate(c,h,pid='TEST-101',request_id=None,**extra):
    r=c.post('/api/validate',json={'pass_id':pid,'request_id':request_id or str(uuid.uuid4()),'confirmed':True}|extra,headers=h)
    assert r.status_code==200,r.json
    return r.json['validation']


def test_auth_and_csrf(app):
    c=app.test_client()
    assert c.get('/').status_code==302
    assert c.get('/api/passholders').status_code==401
    assert c.post('/api/validate',json={}).status_code==401
    c,h=login(app)
    assert c.post('/api/passholders',json=record()).status_code==403
    assert c.get('/').status_code==200
    assert 'default-src' in c.get('/').headers['Content-Security-Policy']
    assert c.get('/healthz').json=={'status':'ok'}
    assert c.post('/logout',data={'csrf':h['X-CSRF-Token']}).status_code==302
    assert c.get('/api/stats').status_code==401


def test_driver_permissions_and_route(app):
    a,h=login(app);p=create_holder(a,h)
    c,d=login(app,'other')
    assert c.get('/api/passholders').status_code==403
    assert c.delete(f"/api/passholders/{p['id']}",headers=d).status_code==403
    assert c.post('/api/enroll_face',json={},headers=d).status_code==403
    check=c.post('/api/check',json={'pass_id':p['pass_id']},headers=d).json
    assert check['status']=='UNAUTHORIZED_ROUTE' and check['passholder'] is None
    # A route submitted by the browser cannot override the assigned route.
    denied=validate(c,d,route='Route 101')
    assert denied['status']=='UNAUTHORIZED_ROUTE' and denied['balance_after'] is None and denied['rides_after'] is None
    assert db.holder(app.config['DATABASE'],'TEST-101')['balance_paise']==1000


@pytest.mark.parametrize('change',[{'pass_id':'../escape'},{'balance_paise':-1},{'rides_left':-1},{'expiry_date':'not a date'},{'status':'anything'},{'pass_type':'anything'},{'route':'anything'},{'name':''},{'balance_paise':True}])
def test_invalid_registration(app,change):
    c,h=login(app)
    assert c.post('/api/passholders',json=record(**change),headers=h).status_code==400


def test_duplicate_and_idempotent_receipt(app):
    c,h=login(app);create_holder(c,h)
    d,dh=login(app,'driver');key=str(uuid.uuid4())
    x=validate(d,dh,request_id=key)
    assert x['status']=='VALID' and x['fare_paise']==250 and x['balance_after']==750
    y=validate(d,dh,request_id=key)
    assert y['replayed'] and y['transaction_id']==x['transaction_id']
    z=validate(d,dh)
    assert z['status']=='DUPLICATE_TAP' and z['fare_paise']==0
    assert db.holder(app.config['DATABASE'],'TEST-101')['balance_paise']==750
    assert len(d.get('/api/logs').json['data'])==2
    assert c.get('/api/stats').json['data']['revenue_paise']==250


def test_failed_attempt_does_not_trigger_cooldown(app):
    c,h=login(app);p=create_holder(c,h,balance_paise=0)
    assert validate(c,h)['status']=='INSUFFICIENT_BALANCE'
    assert c.put(f"/api/passholders/{p['id']}",json=record(balance_paise=1000,version=p['version']),headers=h).status_code==200
    assert validate(c,h)['status']=='VALID'


@pytest.mark.parametrize('kind,rides,balance,expected', [('Unlimited Monthly',0,0,0),('Student Pass',1,0,0),('Standard Pass',0,1000,250)])
def test_fare_rules(app,kind,rides,balance,expected):
    c,h=login(app);create_holder(c,h,pass_type=kind,rides_left=rides,balance_paise=balance)
    x=validate(c,h)
    assert x['status']=='VALID' and x['fare_paise']==expected and x['rides_after']==0


def test_expired_suspended_and_unconfirmed(app):
    c,h=login(app);create_holder(c,h,status='SUSPENDED');create_holder(c,h,pass_id='TEST-102',expiry_date=(db.today()-timedelta(days=1)).isoformat())
    assert validate(c,h)['status']=='SUSPENDED'
    assert validate(c,h,'TEST-102')['status']=='EXPIRED'
    assert c.post('/api/validate',json={'pass_id':'TEST-101','confirmed':False},headers=h).status_code==400


def test_concurrent_requests(app):
    c,h=login(app);create_holder(c,h,rides_left=1,balance_paise=0)
    path=app.config['DATABASE'];operator=db.get_user(path,username='driver')
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda _:db.validate_ride(path,'TEST-101',operator,str(uuid.uuid4())),range(8)))
    assert sum(r['status']=='VALID' for r in results)==1
    assert sum(r['status']=='DUPLICATE_TAP' for r in results)==7
    assert db.holder(path,'TEST-101')['rides_left']==0


def test_stale_admin_edit_rejected(app):
    c,h=login(app);p=create_holder(c,h)
    validate(c,h)
    r=c.put(f"/api/passholders/{p['id']}",json=record(version=p['version']),headers=h)
    assert r.status_code==400
    assert db.holder(app.config['DATABASE'],'TEST-101')['balance_paise']==750


def test_biometric_disabled_and_consent(app):
    c,h=login(app);create_holder(c,h)
    assert c.post('/api/enroll_face',json={'pass_id':'TEST-101','consent':False},headers=h).status_code==400
    assert c.post('/api/enroll_face',json={'pass_id':'TEST-101','consent':True,'frames':[]},headers=h).status_code==503
    assert c.post('/api/face/compare',json={'pass_id':'TEST-101','consent':True},headers=h).status_code==503
    # Removed unsafe automatic scanning endpoint must not debit.
    assert c.post('/api/validate_frame',json={'image':'foo'},headers=h).status_code==404


def test_template_revocation_and_deletion(app):
    c,h=login(app);p=create_holder(c,h);path=app.config['DATABASE'];actor=db.get_user(path,username='admin')['id']
    assert db.save_template(path,'TEST-101',b'encrypted-placeholder','fake-model-id',actor)
    assert c.delete('/api/face/TEST-101',headers=h).json['deleted']
    assert db.get_template(path,'TEST-101') is None
    db.save_template(path,'TEST-101',b'encrypted-placeholder','fake-model-id',actor)
    assert c.delete(f"/api/passholders/{p['id']}",headers=h).status_code==200
    assert db.get_template(path,'TEST-101') is None
    assert len(c.get('/api/audit').json['data'])>=4


def test_empty_stats_and_log_isolation(app):
    a,h=login(app);assert a.get('/api/stats').json['data']==dict(total=0,valid=0,duplicate=0,revenue_paise=0)
    create_holder(a,h);validate(a,h)
    c,h2=login(app,'driver')
    assert c.get('/api/logs').json['data']==[]


def test_three_portals(app):
    import numpy as np
    from cryptography.fernet import Fernet
    admin,ah=login(app)
    create_holder(admin,ah)
    create_holder(admin,ah,pass_id='TEST-102',name='Private second passenger')
    account=dict(identifier='TEST-101',password='test-password-long',kind='passenger')
    assert admin.post('/api/accounts',headers=ah,json=account).json['success']
    assert admin.post('/api/accounts',headers=ah,json=account|dict(
        kind='conductor',identifier='conductor',route='Route 101')).status_code==201
    driver,dh=login(app,'conductor')
    assert driver.post('/api/accounts',headers=dh,json=account).status_code==403
    engine=app.extensions['face_engine']
    engine.available=True
    engine.model_id='test'
    engine.cipher=Fernet(Fernet.generate_key())
    engine.np=np
    engine.threshold=.50
    a,b = np.eye(128,dtype=np.float32)[:2]
    samples=dict(pass_id='TEST-101',consent=True,frames=['0']*3)
    assert driver.post('/api/enroll_face',headers=dh,json=samples).status_code==403
    assert admin.post('/api/enroll_face',headers=ah,json=samples).status_code==400
    samples['frames']=['0','2','3']
    assert admin.post('/api/enroll_face',headers=ah,json=samples).status_code==400
    now = [100.]
    # Use the app's test clock for each time-limited prompt.
    app.extensions['motion_checks'].clock = lambda: now[0]
    poses = {'center':(0,0), 'left':(.22,0), 'right':(-.24,0),
             'tilt-left':(0,.31), 'tilt-right':(0,-.32)}
    def observe(image):
        if image == 'other':
            return b, (0,0)
        v = a + float(image[-1])*.005*b
        return v/np.linalg.norm(v), poses[image[:-1]]
    engine.observation = observe
    common = dict(pass_id='TEST-101', consent=True)
    app.extensions['registration_checks'].clock = lambda: now[0]
    def register(action='', **fields):
        return admin.post('/api/enroll_face'+action, headers=ah, json=common | fields)
    def next_pose(step, image):
        now[0] += 1
        return register('/capture',token=step['token'],image=image)
    def enroll_all():
        step = register('/start').json
        for i in range(1,7):
            assert step['step'] == i and 'proof' not in step
            step = next_pose(step,step['prompt']+str(i)).json
        return step['proof']

    assert driver.post('/api/enroll_face/start',headers=dh,json=common).status_code==403
    assert register('/start', consent=False).status_code==400
    assert register(proof='invented').status_code==400
    first = register('/start').json
    assert register('/capture',token=first['token'],image='center1').status_code==400
    first = register('/start').json
    now[0] += 21
    assert next_pose(first,'center1').status_code==400
    first = register('/start').json
    assert register('/cancel',token=first['token']).status_code==200
    assert next_pose(first,'center1').status_code==400
    for bad in ['center1','center2','other']:
        first = register('/start').json
        step = next_pose(first,'center1').json
        assert next_pose(first,'center1').status_code==400
        assert next_pose(step,bad).status_code==400
        assert next_pose(step,step['prompt']+'2').status_code==400
        assert not db.get_template(app.config['DATABASE'],'TEST-101')

    expired = enroll_all()
    now[0] += 46
    assert register(proof=expired).status_code==400
    approval = enroll_all()
    assert register(proof=approval,pass_id='TEST-102').status_code==400
    admin2,ah2 = login(app)
    assert admin2.post('/api/enroll_face',headers=ah2,json=common|dict(proof=approval)).status_code==400
    assert register(proof=approval).status_code==200
    assert register(proof=approval).status_code==400
    previous = db.get_template(app.config['DATABASE'],'TEST-101')
    first = register('/start').json
    assert next_pose(first,'left1').status_code==400
    assert db.get_template(app.config['DATABASE'],'TEST-101') == previous

    def begin():
        return driver.post('/api/face/start',headers=dh,json=common).json
    def capture(step,image):
        now[0] += 1
        return driver.post('/api/face/compare',headers=dh,json=dict(
            **common,token=step['token'],image=image))
    def denied(proof=None):
        r = driver.post('/api/validate', headers=dh, json=dict(
            pass_id='TEST-101', confirmed=True, request_id=str(uuid.uuid4()), proof=proof))
        assert r.status_code == 400 and 'motion check' in r.json['error']
    denied()
    denied('forged')
    first = begin()
    assert capture(first,'other').status_code == 400
    assert capture(first,'center1').status_code == 400
    first = begin()
    second = capture(first,'center1').json
    assert capture(first,'center1').status_code == 400
    assert capture(second,'center1').status_code == 400
    first = begin()
    second = capture(first,'center1').json
    assert capture(second,'center2').status_code == 400
    first = begin()
    now[0] += 21
    assert capture(first,'center1').status_code == 400
    def complete():
        step = begin()
        for i in range(1,7):
            assert step['step'] == i and 'proof' not in step
            step = capture(step,step['prompt']+str(i)).json
        return step['proof']
    proof = complete()
    now[0] += 46
    denied(proof)
    proof = complete()
    assert db.holder(app.config['DATABASE'],'TEST-101')['balance_paise']==1000
    key = str(uuid.uuid4())
    assert validate(driver,dh,proof=proof,request_id=key)['status'] == 'VALID'
    assert validate(driver,dh,proof=proof,request_id=key)['replayed']
    denied(proof)
    validate(driver,dh,'TEST-102')
    rider=app.test_client()
    rider.get('/passenger')
    with rider.session_transaction() as s: csrf=s['csrf']
    credentials=dict(csrf=csrf,pass_id='TEST-101',password=account['password'])
    assert rider.post('/passenger',data=credentials|dict(password='wrong')).status_code==401
    assert rider.post('/passenger',data=credentials).status_code==302
    page=rider.get('/passenger?pass_id=TEST-102').get_data(as_text=True)
    assert 'Test rider' in page and 'Private second' not in page and 'Enrolled' in page
    assert '7.50' in page and page.count('2.50')==1
    assert rider.get('/api/passholders').status_code==401
    assert admin.post('/api/accounts',headers=ah,json=account).status_code==200
    assert 'Test rider' not in rider.get('/passenger').get_data(as_text=True)


def test_private_passholder_search(app):
    c,h = login(app)
    create_holder(c,h,name='Rider One')
    create_holder(c,h,pass_id='BUS-202',name='Rider Two')
    url = '/api/passholders/search'
    for term, expected in [('rIDer o',['TEST-101']), ('bus-2',['BUS-202']),
                           ('%',[]), ('_',[]), ('Rider',['BUS-202','TEST-101'])]:
        response = c.post(url,json={'query':term},headers=h)
        assert response.status_code == 200
        assert [r['pass_id'] for r in response.json['data']] == expected
        assert not response.json['has_more']
    for term in (None, [], 'x'*101, 'a\x00b'):
        assert c.post(url,json={'query':term},headers=h).status_code == 400
    assert c.post(url,json={'query':'one'}).status_code == 403
    assert c.get('/api/passholders?offset=oops').status_code == 400
    assert c.get('/api/logs?limit=-1').status_code == 400
    driver,dh = login(app,'driver')
    assert driver.post(url,json={'query':'one'},headers=dh).status_code == 403
    assert c.post('/logout',data={'csrf':'é'}).status_code == 403


def test_admin_registration_login(app):
    c = app.test_client()
    url = '/admin/login'
    assert b'/admin/login' in c.get('/login').data
    assert b'action="/portal/admin/login"' in c.get(url, environ_overrides={'SCRIPT_NAME':'/portal'}).data
    with c.session_transaction() as session:
        token = session['csrf']
    data = dict(username='admin', password='test-password-long')
    assert c.post(url, data=data).status_code == 403
    data['csrf'] = token
    for change in (dict(username='driver'), dict(password='incorrect')):
        response = c.post(url, data=data | change)
        assert response.status_code == 401
        assert b'action="/admin/login"' in response.data
        assert c.get('/api/passholders').status_code == 401
    assert c.post(url, data=data).location == '/#add-passenger'
    assert c.get(url).location == '/#add-passenger'
    with c.session_transaction() as session:
        assert session['csrf'] != token
        headers = {'X-CSRF-Token':session['csrf']}
    create_holder(c, headers)


def test_photo_roll_does_not_count_as_head_turn():
    from face_engine import head_pose, correct_pose
    # Rotate all landmarks together, including the nose.
    pose = head_pose(10,10,110,40,51,55)
    assert correct_pose('tilt-left', *pose)
    assert not correct_pose('left', *pose)
    assert not correct_pose('right', *pose)
