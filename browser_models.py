"""Serve a fixed, integrity-checked browser package without third-party browser calls."""
import base64
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import threading
from urllib.request import urlopen

URL = 'https://registry.npmjs.org/@vladmandic/face-api/-/face-api-1.7.15.tgz'
INTEGRITY = 'WDMmK3CfNLo8jylWqMoQgf4nIst3M0fzx1dnac96wv/dvMTN4DxC/Pq1DGtduDk1lktCamQ3MIDXFnvrdHTXDw=='
DIRECTORY = Path(__file__).resolve().parent/'static'/'face-v1'
ASSETS = {'face-api.js':'dist/face-api.js','LICENSE.txt':'LICENSE'}
for model in ('tiny_face_detector_model','face_landmark_68_tiny_model','face_recognition_model'):
    for suffix in ('.bin','-weights_manifest.json'):
        ASSETS[model+suffix]='model/'+model+suffix
_lock=threading.Lock()


def install(data=None):
    with _lock:
        if all((DIRECTORY/name).is_file() for name in ASSETS):
            return
        if data is None:
            with urlopen(URL,timeout=25) as response:
                data=response.read(16*1024*1024)
        if hashlib.sha512(data).digest()!=base64.b64decode(INTEGRITY):
            raise ValueError('Unexpected browser model package.')
        DIRECTORY.mkdir(parents=True,exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
            for name,member in ASSETS.items():
                with archive.extractfile('package/'+member) as src, tempfile.NamedTemporaryFile(dir=DIRECTORY,delete=False) as dst:
                    dst.write(src.read())
                Path(dst.name).replace(DIRECTORY/name)


if __name__=='__main__':
    install()
