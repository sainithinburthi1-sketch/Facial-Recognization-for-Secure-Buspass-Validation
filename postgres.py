"""PostgreSQL adapter for the application's fixed parameterized SQL statements."""
import sqlite3
import psycopg
from psycopg.rows import dict_row


class Postgres:
    def __init__(self, connection):
        self.raw = connection

    def execute(self, sql, params=()):
        try:
            return self.raw.execute(sql.replace('?', '%s'), params)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError('Database constraint violation') from exc

    def executescript(self, schema):
        # Only the static schema in database.init_db is accepted here.
        schema = schema.replace('id INTEGER PRIMARY KEY,', 'id BIGSERIAL PRIMARY KEY,')
        schema = schema.replace('INTEGER', 'BIGINT').replace(' BLOB ', ' BYTEA ')
        self.raw.execute(schema)


def connect(url):
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=8)
