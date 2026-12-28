"""Bounded, isolated sandbox sessions for a single Gunicorn worker.
Never point this module at an operational transport database.
"""
import os
import re
import secrets
import threading
import time
from pathlib import Path
import database as db
from demo_data import seed_fictional

TOKEN = re.compile(r'[0-9a-f]{32}\Z')
LIFETIME = 30 * 60
MAX_SESSIONS = 100

class PublicSandbox:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = threading.Lock()

    def resolve(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return None
        folder = self.root / token
        try:
            if time.time() - (folder / "created").stat().st_mtime >= LIFETIME: return None
            path = folder / 'demo.sqlite3'
            return str(path) if path.is_file() else None
        except FileNotFoundError:
            return None

    def create(self):
        with self.lock:
            now = time.time()
            folders = [p for p in self.root.iterdir() if p.is_dir() and TOKEN.fullmatch(p.name)]
            for folder in folders:
                # Extra grace prevents cleanup while an in-flight request finishes.
                if not (folder / 'created').exists() or now - (folder / 'created').stat().st_mtime >= LIFETIME + 120:
                    for name in ('demo.sqlite3', 'demo.sqlite3-wal', 'demo.sqlite3-shm', 'created'):
                        (folder / name).unlink(missing_ok=True)
                    folder.rmdir()
            if sum(p.is_dir() and TOKEN.fullmatch(p.name) is not None for p in self.root.iterdir()) >= MAX_SESSIONS:
                return None
            token = secrets.token_hex(16)
            folder = self.root / token
            folder.mkdir(mode=0o700)
            path = str(folder / 'demo.sqlite3')
            db.init_db(path)
            # No usable password; public mode never accepts staff login.
            db.create_user(path, 'demo-driver', '!', 'driver', 'Route 101')
            seed_fictional(path)
            marker=folder / 'created'
            marker.touch(mode=0o600)
            os.utime(marker, (now, now))
            return token
