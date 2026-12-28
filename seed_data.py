"""Create fictional pass records only in an explicitly designated demo database."""
from pathlib import Path
from app import create_app
from demo_data import seed_fictional

def seed():
    app=create_app()
    path=app.config['DATABASE']
    if not app.config['DEMO_MODE'] or Path(path).name!='demo.sqlite3' or app.config['PUBLIC_DEMO']:
        raise SystemExit('Use local demo mode and demo.sqlite3; refusing to seed another database.')
    seed_fictional(path)
    print('Fictional demo pass records created. No face images, fake logs or model were generated.')

if __name__=='__main__':
    seed()
