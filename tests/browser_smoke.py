"""Real Chromium regressions against a temporary local Flask server.
Run explicitly: python -m pytest -q tests/browser_smoke.py
"""
from threading import Thread
from datetime import timedelta
import pytest
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server
from werkzeug.security import generate_password_hash
from app import create_app
import database as db

@pytest.fixture
def server(tmp_path):
    def start(public=False):
        config=dict(TESTING=True,SECRET_KEY='browser-test-secret-'*4,
                    DATABASE=str(tmp_path/('demo.sqlite3' if public else 'staff.sqlite3')),
                    SESSION_COOKIE_SECURE=False,DEMO_MODE=public,PUBLIC_DEMO=public,
                    FACE_DETECTOR=None,FACE_RECOGNIZER=None,FACE_KEY=None,FACE_THRESHOLD=None)
        app=create_app(config)
        if not public:
            db.create_user(config['DATABASE'],'admin',generate_password_hash('test-password-long'),'admin','Route 101')
        srv=make_server('127.0.0.1',0,app,threaded=True)
        thread=Thread(target=srv.serve_forever,daemon=True);thread.start()
        servers.append((srv,thread))
        return f'http://127.0.0.1:{srv.server_port}'
    servers=[]
    yield start
    for srv,thread in servers:
        srv.shutdown();thread.join(timeout=10);srv.server_close()

@pytest.fixture
def browser():
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True)
        yield b
        b.close()

def check(page,identifier):
    page.locator('#passId').fill(identifier)
    page.get_by_role('button',name='Check pass').click()

def ride(page):
    page.locator('#confirmProof').check()
    page.locator('#confirmRide').click()

def test_public_browser_workflow(server,browser):
    url=server(True)
    a=browser.new_page(viewport={'width':390,'height':844})
    b=browser.new_page()
    errors=[]
    a.on('pageerror',lambda error:errors.append(str(error)))
    for p in (a,b):
        p.goto(url)
        p.get_by_role('button',name='Start demo').click()
        expect(p.locator('h1')).to_have_text('Secure Pass Validator')
        expect(p.locator('#statValid')).to_have_text('0')
    a.locator('[data-demo="DEMO-101"]').click()
    expect(a.locator('#passId')).to_have_value('DEMO-101')
    expect(a.locator('#validationStatus')).to_contain_text('eligible')
    expect(a.locator('#confirmRide')).to_be_disabled()
    ride(a)
    expect(a.locator('#validationStatus')).to_contain_text('VALID:')
    expect(a.locator('#statValid')).to_have_text('1')
    expect(a.locator('#logRows')).to_contain_text('DEMO-101')
    check(a,'DEMO-101'); ride(a)
    expect(a.locator('#validationStatus')).to_contain_text('DUPLICATE_TAP')
    expect(a.locator('#statDuplicate')).to_have_text('1')
    check(a,'DEMO-103'); expect(a.locator('#validationStatus')).to_contain_text('expired')
    expect(a.locator('#confirmRide')).to_be_disabled()
    check(a,'DEMO-104'); expect(a.locator('#validationStatus')).to_contain_text('not authorized')
    check(a,'DEMO-105'); ride(a); expect(a.locator('#validationStatus')).to_contain_text('INSUFFICIENT_BALANCE')
    check(b,'DEMO-101')
    expect(b.locator('#passDetails')).to_contain_text('Prepaid rides')
    expect(b.locator('#passDetails dd').last).to_have_text('3')
    expect(b.locator('#statValid')).to_have_text('0')
    assert a.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
    assert not errors,errors

def test_admin_browser_crud(server,browser):
    url=server()
    p=browser.new_page()
    errors=[];p.on('pageerror',lambda error:errors.append(str(error)))
    p.goto(url)
    p.locator('#username').fill('admin');p.locator('#password').fill('test-password-long')
    p.get_by_role('button',name='Sign in',exact=True).click()
    p.get_by_role('button',name='New passholder').click()
    p.locator('#regName').fill('Fictional browser rider')
    p.locator('#regPassId').fill('TEST-123')
    p.locator('#regExpiry').fill((db.today()+timedelta(days=30)).isoformat())
    p.locator('#regBalance').fill('10')
    p.get_by_role('button',name='Save pass').click()
    row=p.locator('#holderRows tr').filter(has_text='TEST-123')
    expect(row).to_contain_text('Fictional browser rider')
    p.locator('#holderQuery').fill('absent')
    p.locator('#holderQuery').press('Enter')
    expect(p.locator('#holderRows')).to_contain_text('No matching passholders')
    p.locator('#holderQuery').fill('test-12')
    p.locator('#holderQuery').press('Enter')
    expect(row).to_have_count(1)
    p.get_by_role('button',name='Show all').click()
    expect(p.locator('#holderQuery')).to_have_value('')
    row.get_by_role('button',name='Edit',exact=True).click()
    p.locator('#regName').fill('Edited fictional rider')
    p.get_by_role('button',name='Save pass').click()
    expect(row).to_contain_text('Edited fictional rider')
    row.get_by_role('button',name='Access',exact=True).click()
    expect(p.locator('#accountId')).to_have_value('TEST-123')
    p.locator('#newPassword').fill('test-passenger-password')
    p.once('dialog',lambda dialog:dialog.accept())
    p.locator('#issue').click()
    expect(p.locator('#accountResult')).to_contain_text('Passenger password saved')
    check(p,'TEST-123'); ride(p)
    passenger=browser.new_page()
    passenger.goto(url+'/passenger')
    passenger.locator('[name=pass_id]').fill('TEST-123')
    passenger.locator('[name=password]').fill('test-passenger-password')
    passenger.get_by_role('button',name='View my pass').click()
    expect(passenger.locator('main')).to_contain_text('Edited fictional rider')
    expect(passenger.locator('main')).to_contain_text('₹7.50')
    passenger.locator('summary').click()
    expect(passenger.locator('.ride-receipt')).to_contain_text('Fare deducted.')
    expect(passenger.locator('.ride-receipt dd').first).to_have_text(p.locator('#logRows td').nth(1).inner_text())
    expect(p.locator('#statValid')).to_have_text('1')
    expect(p.locator('#logRows')).to_contain_text('TEST-123')
    p.once('dialog',lambda dialog:dialog.accept())
    row.get_by_role('button',name='Delete',exact=True).click()
    expect(row).to_have_count(0)
    p.get_by_role('button',name='Sign out').click()
    expect(p.locator('#username')).to_be_visible()
    assert not errors,errors


def test_local_camera(server,browser):
    page=browser.new_page()
    page.set_default_timeout(60000)
    page.add_init_script("""navigator.mediaDevices.getUserMedia = async () => {
        const canvas = document.createElement('canvas');
        canvas.width=640; canvas.height=480;
        const ctx=canvas.getContext('2d');
        setInterval(()=>ctx.fillRect(0,0,640,480),100);
        return canvas.captureStream(10);
    };""")
    page.goto(server(True))
    page.get_by_role('button',name='Start demo').click()
    check(page,'DEMO-101')
    page.locator('#localConsent').check()
    requests=[]
    page.on('request',lambda r: requests.append((r.method,r.url)))
    page.locator('#localStart').click()
    expect(page.locator('#localResult')).to_contain_text('Look straight',timeout=60000)
    page.locator('#localScan').click()
    expect(page.locator('#localResult')).to_contain_text('exactly one face',timeout=60000)
    page.locator('#localClear').click()
    expect(page.locator('#localVideo')).to_be_hidden()
    assert all(method=='GET' and '/demo-models/' in url for method,url in requests),requests


def test_cancel_pending_camera(server,browser):
    page=browser.new_page()
    page.goto(server(True))
    page.get_by_role('button',name='Start demo').click()
    page.wait_for_function("typeof window.WebcamController === 'function'")
    assert page.evaluate("""async () => {
        let complete, stopped = false;
        navigator.mediaDevices.getUserMedia = () => new Promise(resolve => complete = resolve);
        const camera = new WebcamController(document.createElement('video'));
        const started = camera.startCamera();
        camera.stopCamera();
        complete({getTracks: () => [{stop: () => stopped = true}]});
        return !(await started) && stopped && !camera.stream;
    }""")


def test_admin_login_opens_registration(server,browser):
    page = browser.new_page(viewport={'width':390,'height':844})
    page.goto(server())
    page.get_by_role('link',name='Admin sign in · Add passengers').click()
    page.locator('#username').fill('admin')
    page.locator('#password').fill('test-password-long')
    page.get_by_role('button',name='Sign in to add a passenger').click()
    expect(page.locator('#formTitle')).to_have_text('Add new passenger')
    expect(page.locator('#regName')).to_be_focused()
    page.locator('#regName').fill('New fictional passenger')
    page.locator('#regExpiry').fill((db.today()+timedelta(days=30)).isoformat())
    page.get_by_role('button',name='Save pass').click()
    expect(page.locator('#holderRows')).to_contain_text('New fictional passenger')
    expect(page.locator('#adminMessage')).to_contain_text(page.locator('#holderRows td').first.inner_text())
