"""Offline turn selection and handoff regression tests."""
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.append(str(Path(__file__).resolve().parent))
from discussion import Discussion, MOD, NAMES, Panel
fixed=Panel(tuple(range(11)))
from turn_taking import addressed, Floor

for phrase,want in [
    ('Nina, would you test that?',2),
    ('What do you think, Ava?',3),
    ('Tara raised a good point. Nina — your thoughts?',2),
    ('Nina, do you agree with Tara?',2),
    ('Over to you, Tara.',1),
    ('Let’s hear from Ava.',3),
    ('Could Nina explain that?',2),
    ('What does Tara think?',1),
    ('Nina said this yesterday. Thoughts?',None),
    ('I agree with Tara, what do you think?',None),
    ('How should we test Nina’s idea?',None),
    ('She asked “Ava, why?” yesterday.',None),
    ('Maya, please explain.',None),
    ('Sofia, do you agree?',None),
    ('ඒවා, ඔයා මොකද හිතන්නේ?',3),
    ('නීනා ඔයාට පුළුවන්ද මේ ගැන කියන්න?',2),
    ('තාරා කියපු දේ ගැන මම එකඟයි.',None),
]:
    assert addressed(phrase,0,4)==want,phrase

with patch('conversation.worker',return_value='YQ=='):
    for enabled in (None,'m'):
        p=Discussion('Public parks',['m']*4,'en','off',enabled,panel=fixed)
        p.structured=lambda *args:dict(progress='exploring',summary='Costs remain open.')
        questions=['Ava, what does this cost?', 'Maya, would we need volunteers?',
                   'Ava, can we use existing land?', 'Maya, how do we find funding?',
                   'Ava, what about opening times?', 'A new point.']
        p.generate=lambda side,retry:questions[p.number]
        for expected in (0,3,0,3,0):
            side,text,*_=p.next_turn()
            assert side==expected
            if p.number:assert 'invited by name' in p.messages(side)[0]['content']
            p.record(side,text)
        assert not all(p.floor.counts)
        if enabled:
            side,text,*_=p.next_turn()
            assert side==MOD and 'Tara' in text
            p.record(side,text)
        assert p.next_turn()[0]==1
    p=Discussion('Public parks',['m']*4,'en','off','m',panel=fixed)
    p.structured=lambda *args:dict(progress='repeating',summary='Costs')
    for side in [0,3,0,3]:p.record(side,'Ava, how much?' if side==0 else 'Maya, how much?')
    side,text,*_=p.next_turn()
    assert side==MOD and 'Tara' in text
    p.record(side,text)
    assert p.floor.next==1
    # A direct address on a review boundary should survive an intervening refocus.
    p=Discussion('Gardens',['m']*4,'en','off','m',panel=fixed)
    p.structured=lambda *args:dict(progress='drifting',summary='Costs',intervention='Back to costs?')
    for i in range(4):p.record(i,'A point.' if i<3 else 'Nina, any ideas?')
    side,text,*_=p.next_turn()
    assert side==MOD
    p.record(side,text)
    assert p.floor.next==2
    p.structured=lambda *args:dict(summary='Partial.',proposal='Grow herbs.')
    p.floor.counts=[2,2,0,0]
    assert 'not confirm unanimous' in p.closing(lambda *args:None)[1]

for size in range(2,11):
    f=Floor(size)
    for i in range(200):
        s=f.next
        assert not f.recent or s!=f.recent[-1]
        f.record(s,'Any other ideas?')
        assert max(f.counts)-min(f.counts)<=1
    # Even three agents continually naming each other cannot lock out the rest.
    f=Floor(size)
    for i in range(300):
        s=f.next
        f.record(s,NAMES[(s+1)%min(3,size)]+', what about you?')
        if f.invite is not None:f.record(MOD,f.invitation('si'))
    assert min(f.counts)>0
print('Direct addresses, quiet speakers, moderator handoffs and 2–10 seat balance passed.')
