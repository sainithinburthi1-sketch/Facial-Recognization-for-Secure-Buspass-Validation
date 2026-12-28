from collections import Counter
from types import SimpleNamespace
import numpy as np
import pytest
from camera_lab import measure,summary


@pytest.mark.parametrize('direction,offset,result',[
    (1,0,'motion_failed'),(1,-.2,'motion_failed'),(1,.2,'accepted'),(-1,-.2,'accepted')])
def test_motion_and_direction(direction,offset,result):
    engine=SimpleNamespace(threshold=.75,model_id='fake',
        observation=lambda frame:(np.array([1.,0.]),offset if frame=='turn' else 0),
        compare_vector=lambda *args:{'match':True})
    assert measure(engine,None,['straight','turn'],direction)==result
    assert measure(engine,None,['straight','straight'],direction)=='motion_failed'


def test_report_includes_rejected_trials():
    result=summary({'Genuine':Counter(accepted=2,timeout=1,quality_rejected=1)})
    assert result['Genuine']['accepted_fraction']==.5
    assert result['Video replay']['accepted_fraction'] is None
