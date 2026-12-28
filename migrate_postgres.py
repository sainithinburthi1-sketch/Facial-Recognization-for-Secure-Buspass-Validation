"""Offline copy of current staff SQLite data into an empty PostgreSQL schema."""
import os
from pathlib import Path
import sqlite3
from contextlib import closing
import database as db

TABLES = {
    'users':'id username password_hash role route active',
    'passholders':'id pass_id name pass_type route expiry_date balance_paise rides_left status updated_at version',
    'passenger_accounts':'holder_id password_hash session_key',
    'biometrics':'holder_id template model_id consent_at',
    'validation_logs':'id transaction_id request_id operator_id timestamp pass_id route status fare_paise message balance_after rides_after',
    'audit_logs':'id operator_id timestamp action pass_id',
    'rate_limits':'bucket window_start count',
}


def migrate(source, target):
    if not db.is_postgres(target) or not Path(source).is_file():
        raise ValueError('Provide an existing SQLite file and a PostgreSQL URL.')
    counts={}
    db.init_db(target)
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True)) as src, db.connection(target,True) as dst:
        src.execute('BEGIN')
        if src.execute('PRAGMA integrity_check').fetchone()!=('ok',) or src.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('SQLite integrity check failed.')
        dst.execute('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE')
        if any(dst.execute('SELECT 1 FROM '+table+' LIMIT 1').fetchone() for table in TABLES):
            raise ValueError('Destination must be empty.')
        for table,fields in TABLES.items():
            if table=='passenger_accounts' and not src.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='passenger_accounts'").fetchone():
                continue
            columns=fields.split()
            sql='SELECT '+','.join(columns)+' FROM '+table
            with dst.raw.cursor().copy('COPY '+table+' ('+','.join(columns)+') FROM STDIN') as copy:
                for row in src.execute(sql):
                    copy.write_row(row)
            count=src.execute('SELECT count(*) FROM '+table).fetchone()[0]
            if count!=dst.execute('SELECT count(*) AS n FROM '+table).fetchone()['n']:
                raise ValueError('Row count mismatch.')
            counts[table]=count
            if columns[0]=='id':
                next_id=src.execute('SELECT COALESCE(MAX(id),0)+1 FROM '+table).fetchone()[0]
                dst.execute(f'ALTER SEQUENCE {table}_id_seq RESTART WITH {int(next_id)}')
    return counts


if __name__=='__main__':
    print(migrate(os.environ['BUSPASS_SQLITE_SOURCE'],os.environ['BUSPASS_POSTGRES_TARGET']))
