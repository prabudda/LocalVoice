"""No GPU, audio device, network, or conversation archive required."""
import sys
import random
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent))
import numpy as np
from expression import Line, express, mood, plan, POSE, STYLE

line=Line('[warm] Thank you!')
assert line=='Thank you!' and line.tone=='warm'
assert Line('[thoughtful] I see.')=='I see.'
assert Line('[unexpected cue] How?')=='How?'
assert Line('[skeptical] Really?').tone=='doubtful'
assert Line('[curious] SEARCH: train times')=='SEARCH: train times'
assert mood('I am worried about this.',tone='delighted')=='concerned'
assert mood('What could change?')=='curious'
assert mood('ඇයි එහෙම වෙන්නේ?')=='curious'
assert mood('මේක අවදානම්')=='concerned'
assert mood('Great point.',topic='coping with grief')=='somber'
pcm=np.zeros(16000*6,'f')
pcm[3200:41000]=.1
pcm[54000:90000]=.1
def trial(seed):
    return plan(pcm,'Wonderful news! But there is a risk.',rng=random.Random(seed))
targets,beats,blink=trial(12)
assert targets[25,0]>.4 and targets[120,0]<-.2
assert not np.array_equal(beats,trial(44)[1])
assert np.max(abs(np.diff(targets[:,0])))<.2
assert 0<=blink.min()<=blink.max()<=1
assert plan(pcm[:100],'Hello!')[0].shape==(1,5)
styles=[]
for i in range(len(STYLE)):
    delta=np.zeros((21,3),'f')
    angles=np.zeros(3)
    express(delta,angles,i,POSE['delighted'])
    assert not delta[19].any()
    styles.append((*delta.ravel(),*angles))
assert len(set(styles))==12
print('Tone cues, sensitive topics, bilingual text, smooth transitions and individual motion passed.')

from face_fit import load_profiles
from tempfile import TemporaryDirectory
from unittest.mock import patch
from discussion import Discussion
with TemporaryDirectory() as tmp:
    assert load_profiles(Path(tmp))=={}
profiles=load_profiles(Path(__file__).resolve().parent)
if '--mesh' in sys.argv:
    assert len(profiles)==12
    assert len({tuple(f.eyes) for f in profiles.values()})==12
    for fit in profiles.values():
        d=np.zeros((21,3))
        express(d,np.zeros(3),0,np.array(POSE['warm']),fit,.5)
        assert np.isfinite(d).all() and d[11,0]>0 and not d[19].any()
    print('All twelve calibrated profiles loaded.')
performance={}
plan(pcm,'Wonderful news! But there is a risk.',rng=random.Random(12),performance=performance)
from expression import MOODS
assert MOODS[performance['tones'][15]]=='delighted'
assert MOODS[performance['tones'][120]]=='concerned'
assert np.max(abs(performance['gaze']))<=1
assert np.max(abs(performance['v_gaze']))<=1
# Context-appropriate head motion: disagreement shakes (yaw swing), agreement nods (pitch dip).
neg_perf={}
_,neg_beats,_=plan(pcm,'No, I disagree with that plan because it will not work.',rng=random.Random(7),performance=neg_perf)
assert np.max(abs(neg_beats[:,1]))>4.5, np.max(abs(neg_beats[:,1]))
pos_perf={}
_,pos_beats,_=plan(pcm,'Yes, exactly right, that is a great point and I agree.',rng=random.Random(7),performance=pos_perf)
assert np.max(pos_beats[:,0])>3.5, np.max(pos_beats[:,0])
panel=Discussion('Test',['A','A'],'en','off',voice=False)
panel.record(0,'What changed?')
with patch.object(panel,'generate',return_value='The train leaves earlier.') as generate:
    panel.prepare()
    generate.assert_called_once()
print('Clause cues, gaze limits and single-pass conversational answers passed.')

