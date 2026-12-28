import os
import uuid
import pytest
from datetime import timedelta
import database as db
from migrate_postgres import migrate


@pytest.mark.skipif(not os.getenv('BUSPASS_TEST_POSTGRES'), reason='Requires disposable PostgreSQL')
def test_migration(tmp_path):
    from postgres import connect
    url=os.environ['BUSPASS_TEST_POSTGRES']
    schema='migration_'+uuid.uuid4().hex
    with connect(url) as conn:
        conn.execute('CREATE SCHEMA '+schema)
    try:
        source=tmp_path/'staff.sqlite3'
        target=url+('&' if '?' in url else '?')+'options=-csearch_path%3D'+schema
        db.init_db(source)
        db.create_user(source,'driver','!','driver','Route 101')
        op=db.get_user(source,username='driver')
        db.save_holder(source,dict(pass_id='TEST-123',name='Demo',pass_type='Standard Pass',route='Route 101',
            expiry_date=(db.today()+timedelta(days=1)).isoformat(),status='ACTIVE',balance_paise=500,rides_left=0),op['id'])
        db.save_template(source,'TEST-123',bytes(range(256)),'mock',op['id'])
        request=str(uuid.uuid4())
        with pytest.raises(ValueError,match='motion check'):
            db.validate_ride(source,'TEST-123',op,request)
        assert db.holder(source,'TEST-123')['balance_paise']==500
        receipt=db.validate_ride(source,'TEST-123',op,request,
            check_motion=lambda template: template == bytes(range(256)))
        assert migrate(source,target)['validation_logs']==1
        assert db.get_template(target,'TEST-123')['template']==bytes(range(256))
        assert db.validate_ride(target,'TEST-123',op,request)['transaction_id']==receipt['transaction_id']
        with pytest.raises(ValueError,match='motion check'):
            db.validate_ride(target,'TEST-123',op,str(uuid.uuid4()))
        assert db.holder(target,'TEST-123')['balance_paise']==250
        db.create_user(target,'newdriver','!','driver','Route 101')
        assert db.get_user(target,username='newdriver')['id']==2
        with pytest.raises(ValueError,match='empty'):
            migrate(source,target)
    finally:
        with connect(url) as conn:
            conn.execute('DROP SCHEMA '+schema+' CASCADE')
