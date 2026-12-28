from app import create_app
import pytest
from uuid import uuid4

def make_app(tmp_path, **kwargs):
    return create_app(dict(TESTING=True, SECRET_KEY='test-secret-'*4,
        DATABASE=str(tmp_path/'demo.sqlite3'), SESSION_COOKIE_SECURE=False,
        DEMO_MODE=True, PUBLIC_DEMO=True, FACE_DETECTOR=None, FACE_RECOGNIZER=None,
        FACE_KEY=None, FACE_THRESHOLD=None, **kwargs))

def begin(app):
    c=app.test_client()
    assert b'Start demo' in c.get('/login').data
    with c.session_transaction() as s: csrf=s['csrf']
    assert c.post('/demo/start',data={'csrf':csrf}).status_code==302
    with c.session_transaction() as s: csrf=s['csrf']
    return c, {'X-CSRF-Token':csrf}

def test_public_isolation_and_no_admin(tmp_path):
    app=make_app(tmp_path)
    a,ah=begin(app); b,bh=begin(app)
    assert a.get('/api/passholders').status_code==403
    assert a.post('/api/enroll_face',json={},headers=ah).status_code==403
    assert a.post('/api/face/compare',json={'pass_id':'DEMO-101','consent':True},headers=ah).status_code==503
    assert a.post('/api/check',json={'pass_id':'PERSONAL-ID'},headers=ah).status_code==400
    r=a.post('/api/validate',json={'pass_id':'DEMO-101','request_id':str(uuid4()),'confirmed':True},headers=ah)
    assert r.json['validation']['status']=='VALID'
    assert r.json['validation']['rides_after']==2
    assert b.get('/api/logs').json['data']==[]
    assert b.post('/api/check',json={'pass_id':'DEMO-101'},headers=bh).json['passholder']['rides_left']==3
    assert a.get('/api/stats').json['data']['valid']==1

def test_start_requires_csrf_and_staff_login_disabled(tmp_path):
    app=make_app(tmp_path); c=app.test_client()
    assert c.post('/demo/start').status_code==403
    c.get('/login')
    with c.session_transaction() as s: token=s['csrf']
    assert c.post('/login', data={'username':'admin','password':'whatever','csrf':token}).status_code==403
    assert c.get('/api/stats').status_code==401

def test_invalid_or_expired_session(tmp_path):
    app=make_app(tmp_path); c,h=begin(app)
    with c.session_transaction() as s: s['demo_token']='../escape'
    assert c.get('/api/stats').status_code==401
    import os,time
    c,h=begin(app)
    with c.session_transaction() as s: folder=tmp_path/'sandboxes'/s['demo_token']
    os.utime(folder/'created',(time.time()-2000,time.time()-2000))
    assert c.get('/api/stats').status_code==401

def test_public_requires_demo_and_no_face(tmp_path):
    cfg=dict(TESTING=True, SECRET_KEY='test-secret-'*4, DATABASE=str(tmp_path/'demo.sqlite3'),PUBLIC_DEMO=True,DEMO_MODE=False)
    with pytest.raises(RuntimeError,match='Public demo'): create_app(cfg)
    cfg.update(DEMO_MODE=True,FACE_KEY='configured')
    with pytest.raises(RuntimeError,match='Public demo'): create_app(cfg)


def test_demo_has_no_admin_registration(tmp_path):
    app = make_app(tmp_path)
    c = app.test_client()
    assert b'/portal/admin/login' not in c.get('/login').data
    assert c.get('/admin/login').status_code == 404
    app.config['PORTAL_READY'] = True
    assert b'/portal/admin/login' in c.get('/login').data
