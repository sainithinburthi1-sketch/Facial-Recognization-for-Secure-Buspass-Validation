"""Create fictional pass records only in an explicitly designated demo database."""
from datetime import timedelta
from pathlib import Path
from app import create_app
import database as db


def seed():
    app=create_app()
    path=app.config['DATABASE']
    if not app.config['DEMO_MODE'] or Path(path).name!='demo.sqlite3':
        raise SystemExit('Set BUSPASS_DEMO_MODE=1 and use demo.sqlite3; refusing to seed another database.')
    with db.connection(path,True) as conn:
        records=[('DEMO-101','Demo rider A','Standard Pass','Route 101',365,10000,3,'ACTIVE'),
                 ('DEMO-102','Demo rider B','Unlimited Monthly','All Routes',365,0,0,'ACTIVE'),
                 ('DEMO-103','Demo rider C','Student Pass','Route 101',-1,0,0,'EXPIRED'),
                 ('DEMO-104','Demo rider D','Standard Pass','City Express',365,10000,0,'ACTIVE'),
                 ('DEMO-105','Demo rider E','Standard Pass','Route 101',365,0,0,'ACTIVE')]
        for pid,name,kind,route,days,balance,rides,status in records:
            conn.execute('''INSERT OR IGNORE INTO passholders(pass_id,name,pass_type,route,expiry_date,balance_paise,rides_left,status,updated_at)
            VALUES(?,?,?,?,?,?,?,?,strftime('%s','now'))''',(pid,name,kind,route,(db.today()+timedelta(days=days)).isoformat(),balance,rides,status))
    print('Fictional demo pass records created. No face images, fake logs or model were generated.')


if __name__=='__main__':
    seed()
