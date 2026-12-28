"""Shared, exclusively fictional demo fixtures."""
from datetime import timedelta
import database as db

DEMO_IDS = frozenset(f'DEMO-{i}' for i in range(101,106))

def seed_fictional(path):
    with db.connection(path,True) as conn:
        records=[('DEMO-101','Demo rider A','Standard Pass','Route 101',365,10000,3,'ACTIVE'),
                 ('DEMO-102','Demo rider B','Unlimited Monthly','All Routes',365,0,0,'ACTIVE'),
                 ('DEMO-103','Demo rider C','Student Pass','Route 101',-1,0,0,'EXPIRED'),
                 ('DEMO-104','Demo rider D','Standard Pass','City Express',365,10000,0,'ACTIVE'),
                 ('DEMO-105','Demo rider E','Standard Pass','Route 101',365,0,0,'ACTIVE')]
        for pid,name,kind,route,days,balance,rides,status in records:
            conn.execute('''INSERT OR IGNORE INTO passholders(pass_id,name,pass_type,route,expiry_date,balance_paise,rides_left,status,updated_at)
            VALUES(?,?,?,?,?,?,?,?,strftime('%s','now'))''',(pid,name,kind,route,(db.today()+timedelta(days=days)).isoformat(),balance,rides,status))
