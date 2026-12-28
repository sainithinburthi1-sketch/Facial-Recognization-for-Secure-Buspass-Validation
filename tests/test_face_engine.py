"""Unit tests use mocked features, not claimed real recognition accuracy."""
import numpy as np
import pytest
from cryptography.fernet import Fernet
from face_engine import FaceEngine, FaceError


def engine():
    f=FaceEngine()
    f.available=True
    f.np=np
    f.cipher=Fernet(Fernet.generate_key())
    f.threshold=.8
    f.model_id='test-model'
    return f


def test_encrypt_and_compare_without_retaining_frames():
    f=engine();a=np.zeros(128,dtype=np.float32);a[0]=1
    b=np.zeros(128,dtype=np.float32);b[1]=1
    left, right = a.copy(), a.copy()
    left[1], right[1] = .02, -.02
    f.embedding=lambda sample: {'a':a,'b':b,'left':left/np.linalg.norm(left),
                                'right':right/np.linalg.norm(right)}[sample]
    encrypted=f.enroll(['left','a','right'])
    assert encrypted!=a.tobytes()
    assert f.compare('a',encrypted,'test-model')==dict(similarity=1.0,match=True,advisory=True,liveness_verified=False)
    assert not f.compare('b',encrypted,'test-model')['match']
    with pytest.raises(FaceError): f.compare('a',encrypted,'old-model')
    with pytest.raises(FaceError, match='inconsistent'): f.enroll(['a','b','left'])
    with pytest.raises(FaceError, match='Repeated'): f.enroll(['a','left','a'])
    for invalid in (a*2, a*0, a[:5], a*np.nan):
        with pytest.raises(FaceError, match='sample'):
            f.compare_vector(invalid, encrypted, f.model_id)
        with pytest.raises(FaceError, match='template'):
            f.compare_vector(a, f.cipher.encrypt(invalid.tobytes()), f.model_id)
    with pytest.raises(FaceError): f.enroll(['a'])


def test_disabled_engine_fails_closed():
    f=FaceEngine()
    assert not f.available
    with pytest.raises(FaceError): f.embedding('image')
    with pytest.raises(FaceError): f.compare('image',b'fake','model')


def test_validation_only_calibration():
    from evaluate_faces import calibrate,evaluate
    validation=[(.9,True),(.8,True),(.2,False),(.3,False)]
    threshold=calibrate(validation,0)
    assert evaluate(validation,threshold)['false_match_rate']==0
    test=[(.9,True),(.1,True),(.95,False),(.2,False)]
    assert evaluate(test,threshold)['false_match_rate']==.5
    assert evaluate(test,threshold)['false_nonmatch_rate']==.5


def test_manifest_rejects_subject_and_image_leakage(tmp_path):
    from evaluate_faces import read_pairs
    for name in ('a','b','c','d'): (tmp_path/name).write_bytes(name.encode())
    p=tmp_path/'pairs.csv'
    header='split,left,right,same,left_subject,right_subject\n'
    p.write_text(header+'validation,a,b,1,person1,person1\ntest,c,d,0,person1,person2\n')
    with pytest.raises(ValueError,match='Subject leakage'): list(read_pairs(p))
    p.write_text(header+'validation,a,a,1,person1,person1\n')
    with pytest.raises(ValueError,match='Identical capture'): list(read_pairs(p))
    p.write_text(header+'validation,a,b,1,person1,person1\ntest,c,d,0,person2,person3\n')
    assert len(list(read_pairs(p)))==2


def test_presentation_screen_rejects_spoof_and_invalid_scores():
    import cv2
    f = engine()
    f.cv2 = cv2

    class Network:
        def setInput(self, value):
            assert value.shape == (1,3,128,128)
            assert np.allclose(value[0,:,0,0],
                               (np.array([30,20,10])-[151.2405,119.595,107.8395]) /
                               [63.0105,56.457,55.0035])

        def forward(self):
            return np.array(self.scores)

    f.presentation = Network()
    crop = np.full((140,120,3),[10,20,30],dtype=np.uint8)
    for scores in ([0.1,0.9],[0.5,0.5],[np.nan,0.0],[1,1],[1],[-1,2]):
        f.presentation.scores = scores
        with pytest.raises(FaceError):
            f.screen(crop)
    f.presentation.scores = [.9,.1]
    f.screen(crop)
