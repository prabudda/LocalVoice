"""Mixed panel allocation, local speech identity and bilingual direct addressing."""
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.append(str(Path(__file__).resolve().parent))
import desktop as ui
from panel_profiles import Panel, PEOPLE, MOD
from turn_taking import Floor
from discussion_markdown import render

assert len({person.voice for person in PEOPLE})==11
for _ in range(40):
    panel=Panel()
    assert panel.order[-1]==MOD and len(set(panel.order))==11
    for size in range(2,11):
        assert abs(2*sum(p.male for p in panel.people[:size])-size)<=1
        for i in range(size):
            other=(i+1)%size
            for name in (panel.names[i],panel.si[i]):
                f=Floor(size,panel.order)
                f.record(other,name+', what do you think?')
                assert f.called==f.next==i
            data=panel.delivery(i,other)
            assert data==panel.delivery(i,other) and PEOPLE[data['speaker']].name==panel.names[i]
            assert .95<data['pace']<1.06
    assert len(set(panel.lenses))==10

with patch.object(ui.core,'worker',return_value='YQ==') as synth:
    p=ui.discussion.Discussion('Gardens',['a']*10,'si','off','a',panel=panel)
    for i in range(11):
        assert p.audio(i,'Hello')==b'a'
        assert synth.call_args.args[1]['speaker']==panel.order[i]
        if i!=MOD:
            system=p.messages(i)[0]['content']
            assert panel.names[i] in system and panel.si[i] in system
            p.record(i,'Line '+str(i))
    assert p.names==panel.names[:10]
stamp='2026-12-30 12:34:56'
for name in ('Leah','Sofia','Kai','Ravi'):
    assert 'Earlier line' in render([(stamp,'Topic','Example'),(stamp,name,'Earlier line')])

app=ui.QApplication([])
with patch.object(ui.core,'installed',return_value=['m']):
    w=ui.Window()
    w.setAttribute(ui.Qt.WA_DontShowOnScreen)
    w.show();w.mode.setCurrentIndex(1)
    for i in range(15):app.processEvents()
    before=w.panel.order[:2]
    w.shuffle.click()
    assert before!=w.panel.order[:2]
    for i,face in enumerate(w.speakers):
        assert not face.camera.isNull()
        assert face.identity==w.panel.order[i] and w.labels[i].text()==w.panel.names[i]
    w.close()
print('Balanced panels, voice IDs, bilingual routing, archive compatibility and shuffled Windows portraits passed.')
