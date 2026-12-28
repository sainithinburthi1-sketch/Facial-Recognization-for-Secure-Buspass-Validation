"""Optional consented one-to-one face comparison using OpenCV YuNet and SFace.

The active motion challenge is experimental. Never allow automatic boarding or debit
based on this result. Raw frames are processed in memory, not retained.
"""
import base64
import binascii
import hashlib
import io
import threading
import secrets
import time
import math
from pathlib import Path


class FaceError(ValueError):
    pass


class FaceEngine:
    def __init__(self, detector_path=None, recognizer_path=None, key=None, threshold=None, presentation_path=None):
        self.available=False
        self.presentation=None
        self.lock=threading.Lock()
        if not (detector_path and recognizer_path and key and threshold is not None):
            return
        from cryptography.fernet import Fernet
        import cv2
        cv2.setNumThreads(1)
        import numpy as np
        if not -1<float(threshold)<1:
            raise ValueError('Face threshold must be a calibrated cosine threshold in (-1,1).')
        self.cv2,self.np=cv2,np
        self.cipher=Fernet(key.encode() if isinstance(key,str) else key)
        self.detector=cv2.FaceDetectorYN.create(str(detector_path),'',(320,320),0.9,0.3,5000)
        self.recognizer=cv2.FaceRecognizerSF.create(str(recognizer_path),'')
        if presentation_path:
            self.presentation = cv2.dnn.readNetFromONNX(str(presentation_path))
            self.presentation_score(np.zeros((128,128,3), dtype=np.uint8))
        # Presentation screening does not change the enrolled SFace vector format.
        self.model_id=hashlib.sha256(Path(detector_path).read_bytes()+Path(recognizer_path).read_bytes()).hexdigest()
        self.threshold=float(threshold)
        self.available=True

    def presentation_score(self, crop):
        """Open Model Zoo anti-spoof-mn3, original ONNX RGB preprocessing.
        https://docs.openvino.ai/2023.3/omz_models_model_anti_spoof_mn3.html
        Called under the engine lock during camera inference.
        """
        cv2, np = self.cv2, self.np
        rgb = cv2.cvtColor(cv2.resize(crop, (128,128)), cv2.COLOR_BGR2RGB).astype(np.float32)
        rgb -= np.array([151.2405,119.5950,107.8395], dtype=np.float32)
        rgb /= np.array([63.0105,56.4570,55.0035], dtype=np.float32)
        self.presentation.setInput(np.ascontiguousarray(rgb.transpose(2,0,1)[None]))
        scores = self.presentation.forward().reshape(-1)
        if (scores.size != 2 or not np.isfinite(scores).all() or
                (scores < 0).any() or (scores > 1).any() or not np.isclose(scores.sum(), 1)):
            raise FaceError('Camera screening unavailable. Please contact staff.')
        return float(scores[0])

    def screen(self, crop):
        if self.presentation is not None and self.presentation_score(crop) <= .50:
            raise FaceError('Could not verify a live face. Avoid screens, prints and glare.')

    def embedding(self, image):
        return self.observation(image)[0]

    def observation(self, image):
        if not self.available:
            raise FaceError('Face comparison is not configured.')
        from PIL import Image, UnidentifiedImageError
        cv2,np=self.cv2,self.np
        if not isinstance(image,str) or len(image)>2_000_000:
            raise FaceError('Invalid image or image too large.')
        if image.startswith('data:'):
            prefix,sep,image=image.partition(',')
            if not sep or prefix not in ('data:image/jpeg;base64','data:image/png;base64'):
                raise FaceError('Use a JPEG or PNG camera frame.')
        try:
            raw=base64.b64decode(image,validate=True)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('JPEG','PNG') or im.width<160 or im.height<160 or im.width*im.height>2_000_000:
                    raise FaceError('Invalid format or image dimensions.')
                rgb=np.asarray(im.convert('RGB'))
        except (binascii.Error,UnidentifiedImageError,OSError,Image.DecompressionBombError) as exc:
            raise FaceError('Invalid camera frame.') from exc
        frame=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
        with self.lock:
            # Fixed-size YuNet input is compatible with the verified 2023mar
            # model. Letterbox rather than stretching; map landmarks back.
            height,width=frame.shape[:2]
            scale=min(320/width,320/height)
            rw,rh=max(1,round(width*scale)),max(1,round(height*scale))
            pad_x,pad_y=(320-rw)//2,(320-rh)//2
            detect_frame=np.zeros((320,320,3),dtype=np.uint8)
            detect_frame[pad_y:pad_y+rh,pad_x:pad_x+rw]=cv2.resize(frame,(rw,rh))
            self.detector.setInputSize((320,320))
            _,faces=self.detector.detect(detect_frame)
            if faces is not None and len(faces):
                faces=faces.copy()
                faces[:,[0,4,6,8,10,12]]=(faces[:,[0,4,6,8,10,12]]-pad_x)*(width/rw)
                faces[:,[1,5,7,9,11,13]]=(faces[:,[1,5,7,9,11,13]]-pad_y)*(height/rh)
                faces[:,2]*=width/rw
                faces[:,3]*=height/rh
            if faces is None or len(faces)!=1:
                raise FaceError('Exactly one face must be in the frame.')
            if not np.isfinite(faces[0]).all():
                raise FaceError('Invalid face landmarks.')
            x,y,w,h=map(int,faces[0][:4])
            if min(w,h)<100 or x<0 or y<0 or x+w>frame.shape[1] or y+h>frame.shape[0]:
                raise FaceError('Move closer and keep your entire face in the frame.')
            crop=cv2.cvtColor(frame[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY)
            if not 40<=float(crop.mean())<=220 or cv2.Laplacian(crop,cv2.CV_64F).var()<40:
                raise FaceError('Improve lighting and hold still; image quality is too low.')
            self.screen(frame[y:y+h,x:x+w])
            aligned=self.recognizer.alignCrop(frame,faces[0])
            embedding=self.recognizer.feature(aligned).astype(np.float32).reshape(-1)
        norm=np.linalg.norm(embedding)
        if embedding.shape!=(128,) or not np.isfinite(embedding).all() or not np.isfinite(norm) or norm<=0:
            raise FaceError('Face feature extraction failed.')
        pose = head_pose(*map(float, faces[0][4:10]))
        return embedding/norm, pose

    def enroll(self, frames):
        if not isinstance(frames,list) or not 3<=len(frames)<=5:
            raise FaceError('Capture three to five face samples.')
        if not self.available:
            raise FaceError('Face comparison is not configured.')
        return self.seal_vectors([self.embedding(frame) for frame in frames])

    def seal_vectors(self, vectors):
        np = self.np
        if len({v.tobytes() for v in vectors}) != len(vectors):
            raise FaceError('Repeated sample. Move slightly between captures and try again.')
        # Reject mismatched captures, as determined by the configured baseline.
        if any(float(a@b)<self.threshold for i,a in enumerate(vectors) for b in vectors[i+1:]):
            raise FaceError('Samples are inconsistent; capture the same consenting person.')
        mean=np.mean(vectors,axis=0).astype(np.float32)
        norm=np.linalg.norm(mean)
        if not np.isfinite(norm) or norm<=0:
            raise FaceError('Could not construct a consistent face template.')
        return self.cipher.encrypt((mean/norm).astype('<f4').tobytes())

    def compare(self, image, template, model_id):
        return self.compare_vector(self.embedding(image),template,model_id)

    def compare_vector(self, vector, template, model_id):
        if not self.available:
            raise FaceError('Face comparison is not configured.')
        if model_id!=self.model_id:
            raise FaceError('Model changed. Re-enrollment is required.')
        from cryptography.fernet import InvalidToken
        try:
            ref=self.np.frombuffer(self.cipher.decrypt(template),dtype='<f4')
        except (InvalidToken, ValueError, TypeError) as exc:
            raise FaceError('Stored template is unavailable; re-enrollment is required.') from exc
        np = self.np
        def unit_feature(value):
            return (isinstance(value, np.ndarray) and value.shape == (128,)
                    and np.isfinite(value).all() and np.isclose(np.linalg.norm(value), 1, atol=1e-4))

        if not unit_feature(vector):
            raise FaceError('Invalid face sample. Capture another frame.')
        if not unit_feature(ref):
            raise FaceError('Stored template is invalid.')
        score=float(self.np.clip(ref@vector,-1,1))
        return {'similarity':round(score,4),'match':score>=self.threshold,'advisory':True,'liveness_verified':False}


def head_pose(x1, y1, x2, y2, nose_x, nose_y):
    """Project nose displacement onto the eye axis so rolling a photo isn't yaw."""
    dx, dy = x2-x1, y2-y1
    span2 = dx*dx + dy*dy
    if dx < 10 or not math.isfinite(span2):
        raise FaceError('Keep both eyes visible and your head upright.')
    yaw = ((nose_x-(x1+x2)/2)*dx + (nose_y-(y1+y2)/2)*dy) / span2
    roll = dy/dx
    if not math.isfinite(yaw) or abs(yaw) > .75 or abs(roll) > .65:
        raise FaceError('Move less and keep both eyes in view.')
    return yaw, roll


def correct_pose(prompt, yaw, roll):
    # Camera pixels are unmirrored. Positive x is the passenger's left.
    if prompt == 'center':
        return abs(yaw) <= .10 and abs(roll) <= .12
    if prompt in ('left', 'right'):
        return abs(roll) <= .16 and (yaw if prompt == 'left' else -yaw) >= .16
    return abs(yaw) <= .14 and (roll if prompt == 'tilt-left' else -roll) >= .24


class MotionChecks:
    """Short-lived, single-worker state. Restarts invalidate outstanding checks."""
    def __init__(self, clock=time.monotonic, *, enrollment=False):
        self.enrollment = enrollment
        self.clock = clock
        self.lock = threading.Lock()
        self.pending = {}

    def _forget(self, key):
        state = self.pending.pop(key, None)
        if state and self.enrollment:
            state['timer'].cancel()
            state['samples'].clear()
            state.pop('sealed', None)

    def _schedule_expiry(self, key, state):
        # Also drop abandoned enrollment data when there are no further requests.
        def expire():
            with self.lock:
                if self.pending.get(key) is state and state['timer'] is timer:
                    self._forget(key)
        if 'timer' in state:
            state['timer'].cancel()
        timer = threading.Timer(max(0, state['until'] - self.clock()), expire)
        timer.daemon = True
        state['timer'] = timer
        timer.start()

    def cancel(self, session_id, token):
        with self.lock:
            state = self.pending.get(session_id)
            if state and token and state['token'] == token:
                self._forget(session_id)

    def start(self, session_id, binding):
        with self.lock:
            now = self.clock()
            for key in list(self.pending):
                if key == session_id or self.pending[key]['until'] <= now:
                    self._forget(key)
            moves = ['left', 'right', 'tilt-left', 'tilt-right']
            secrets.SystemRandom().shuffle(moves)
            state = dict(binding=binding, moves=['center', *moves, 'center'], seen=set(),
                         issued=now, until=now+20, token=secrets.token_urlsafe(24))
            self.pending[session_id] = state
            if self.enrollment:
                state['samples'] = []
                self._schedule_expiry(session_id, state)
            return self.prompt(state)

    @staticmethod
    def prompt(state):
        return dict(token=state['token'], prompt=state['moves'][0],
                    step=len(state['seen'])+1, total=6)

    def advance(self, session_id, binding, token, engine, image, template):
        with self.lock:
            state = self.pending.get(session_id)
            if (not state or not state['moves'] or not state['token'] or
                    token != state['token'] or binding != state['binding']):
                raise FaceError('Start a new motion check for this pass.')
            now = self.clock()
            # Consume the nonce before inference. A failed step cannot be retried.
            state['token'] = None
            if now >= state['until'] or now-state['issued'] < .55:
                self._forget(session_id)
                raise FaceError('Capture outside the time window. Restart the check.')
            samples = tuple(state.get('samples', ()))
        try:
            vector, pose = engine.observation(image)
            if self.enrollment:
                # The first pose establishes the candidate. Every subsequent
                # pose must match all earlier ones for this one challenge.
                vectors = [engine.np.frombuffer(engine.cipher.decrypt(item), dtype='<f4')
                           for item in samples]
                if any(float(previous @ vector) < engine.threshold for previous in vectors):
                    raise FaceError('Face changed during enrollment. Start again with one person.')
            else:
                result = engine.compare_vector(vector, template['template'], template['model_id'])
                if not result['match']:
                    raise FaceError('Face does not match the enrolled passenger. Check physical proof.')
            fingerprint = hashlib.sha256(vector.tobytes()).digest()
            if fingerprint in state['seen'] or not correct_pose(state['moves'][0], *pose):
                raise FaceError('Movement did not match. Restart and follow each prompt.')
            if self.enrollment:
                sealed = (engine.seal_vectors([*vectors, vector]) if len(state['moves']) == 1
                          else engine.cipher.encrypt(vector.astype('<f4').tobytes()))
        except Exception:
            with self.lock:
                if self.pending.get(session_id) is state:
                    self._forget(session_id)
            raise
        with self.lock:
            if self.pending.get(session_id) is not state or self.clock() >= state['until']:
                raise FaceError('Check expired or replaced. Start again.')
            state['seen'].add(fingerprint)
            state['moves'].pop(0)
            state['issued'] = self.clock()
            state['token'] = secrets.token_urlsafe(24)
            state['until'] = state['issued'] + (20 if state['moves'] else 45)
            if self.enrollment:
                if state['moves']:
                    state['samples'].append(sealed)
                else:
                    state['samples'].clear()
                    state['sealed'] = sealed
                self._schedule_expiry(session_id, state)
            if state['moves']:
                return self.prompt(state)
            state['seen'].clear()
            return dict(proof=state['token'], expires_in=45)

    def consume(self, session_id, binding, proof):
        with self.lock:
            state = self.pending.get(session_id)
            if (not state or state['moves'] or self.clock() >= state['until']
                    or state['binding'] != binding or not proof or state['token'] != proof):
                return False
            result = state['sealed'] if self.enrollment else True
            self._forget(session_id)
            return result
