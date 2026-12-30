"""Listener reactions use spoken statements and private context, never draft turns."""
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).resolve().parent))
from listener import Listeners
from panel_profiles import Panel,MOD
from listener_frames import STRIDE,index,strip_slot,poses,cache

panel=Panel((6,2,0,1,3,4,5,7,8,9,10))
contexts=[[('','We should expand protected bicycle lanes.')],[],[('','We need traffic lights.')]]
group=Listeners(panel,3,True)
def hear(side,text,continuation=False):
    cues=group.cues(side,text,'','',contexts,continuation)
    for _,seat,signal,attention in cues:
        group.state[seat].hear(signal,attention)
    return {seat:signal for _,seat,signal,_ in cues if signal}

assert hear(1,'Maya, I disagree with your idea. But Ravi, great point!')[2]<0
assert group.state[0].value>0 and not group.state[MOD].value
v=group.state[2].value
hear(0,'Maya, your plan is unrealistic.')
assert group.state[2].value<v
v=group.state[2].value
hear(0,'I disagree with Maya.',True)
assert group.state[2].value==v
hear(1,'Let us consider the budget.')
assert v<group.state[2].value<-.5
hear(0,'Maya, I think you are right.')
assert group.state[2].value>v
hear(1,'I agree with Maya.')
assert group.state[2].value>0
assert hear(2,'I reject the protected bicycle lanes.')[0]<0
assert hear(1,'රවි, මම ඔයාට එකඟ නැහැ.')[0]<0
assert hear(2,'රවි, හොඳ අදහසක්.')[0]>0
assert 2 not in hear(1,'I support education.')
assert 2 not in hear(0,'Maya, do you agree?')
assert 2 not in hear(1,'Maya, I do not disagree with you.')
assert hear(2,'I disagree.')[1]<0
assert all(s.value==0 for s in Listeners(panel,3,True).state.values())
assert {index(*item) for item in poses()}==set(range(12*STRIDE))
if '--cache' in sys.argv:
    root=Path(__file__).resolve().parent
    frames=cache(root,root/'speech'/'studio')
    assert frames is not None
    for tile in range(12):
        for blink in (0,4):
            a,b=(frames[index(tile,g,4,blink)] for g in (0,1))
            assert (a!=b).any()
        left,right=frames[strip_slot(tile,'yaw',1.0)],frames[strip_slot(tile,'yaw',-1.0)]
        center=frames[strip_slot(tile,'yaw',0.0)]
        neutral=frames[index(tile,0,0,0)]
        assert (left!=right).any() and (center==neutral).all()
print('Personal reactions, recovery, shuffled names, context, Sinhala, blinks and new sessions passed.')

