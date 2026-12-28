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
    f.embedding=lambda sample: {'a':a,'b':b}[sample]
    encrypted=f.enroll(['a','a','a'])
    assert encrypted!=a.tobytes()
    assert f.compare('a',encrypted,'test-model')==dict(similarity=1.0,match=True,advisory=True,liveness_verified=False)
    assert not f.compare('b',encrypted,'test-model')['match']
    with pytest.raises(FaceError): f.compare('a',encrypted,'old-model')
    with pytest.raises(FaceError): f.enroll(['a','b','a'])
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
