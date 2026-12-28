"""Download pinned face and anti-spoof weights, verify integrity, and test inference.
No human images or templates are required. Review upstream licenses first.
"""
import argparse
import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlopen

PAD_URL = ('https://storage.openvinotoolkit.org/repositories/open_model_zoo/'
           'public/2022.1/anti-spoof-mn3/anti-spoof-mn3.onnx')
MODELS = {
    'face_detection_yunet_2023mar.onnx': (
        'face_detection_yunet',
        '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'),
    'face_recognition_sface_2021dec.onnx': (
        'face_recognition_sface',
        '0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79'),
    'anti-spoof-mn3.onnx': (
        PAD_URL, 'c4c99af04603b62d7e44f6f4daeb33e0daeccc696008c0b1d62f6f5cebbb3262'),
}

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def provision(folder, download=False):
    folder.mkdir(parents=True,exist_ok=True)
    files=[]
    for name,(model,digest) in MODELS.items():
        target=folder/name
        if target.exists():
            if sha(target)!=digest: raise RuntimeError(f'Checksum mismatch: {name}. Do not load it.')
        elif download:
            url=PAD_URL if model == PAD_URL else f'https://huggingface.co/opencv/opencv_zoo/resolve/main/models/{model}/{name}'
            tmp=None
            try:
                with urlopen(url,timeout=60) as response, tempfile.NamedTemporaryFile(dir=folder,delete=False) as out:
                    tmp=Path(out.name)
                    total=0
                    while chunk:=response.read(1024*1024):
                        total+=len(chunk)
                        if total>50*1024*1024: raise RuntimeError('Unexpected model file size.')
                        out.write(chunk)
                if sha(tmp)!=digest: raise RuntimeError(f'Checksum mismatch: {name}.')
                tmp.replace(target)
            finally:
                if tmp: tmp.unlink(missing_ok=True)
        else:
            raise FileNotFoundError(f'{target} missing; use --download or place verified official files here.')
        files.append(target)
    return files

def smoke_test(paths):
    import cv2
    import numpy as np
    from cryptography.fernet import Fernet
    from face_engine import FaceEngine
    engine=FaceEngine(paths[0],paths[1],Fernet.generate_key(),0,paths[2])
    engine.presentation_score(np.zeros((140,140,3),dtype=np.uint8))
    # Blank arrays are only numerical compatibility tests; not facial data or accuracy evidence.
    engine.detector.setInputSize((320,320))
    _,faces=engine.detector.detect(np.zeros((320,320,3),dtype=np.uint8))
    if faces is not None and len(faces): raise RuntimeError('Blank image should not yield a face.')
    vector=engine.recognizer.feature(np.zeros((112,112,3),dtype=np.uint8))
    if vector.size!=128 or not np.isfinite(vector).all(): raise RuntimeError('Recognizer output is invalid.')
    print(f'OpenCV {cv2.__version__}; models verified, loaded and blank-input smoke test passed. No accuracy was measured.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory',type=Path,default=Path('private_models'))
    p.add_argument('--download',action='store_true',help='Download weights from the OpenCV Zoo and Open Model Zoo.')
    args=p.parse_args()
    smoke_test(provision(args.directory,args.download))
