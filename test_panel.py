"""Offline panel tests. Use only temporary encrypted storage."""
import sys
import pathlib
import threading
import tempfile
import time
from unittest.mock import patch

sys.path.append(str(pathlib.Path(__file__).resolve().parent))
import desktop as ui
from discussion import Discussion, MOD
from discussion_archive import Archive


class Panel(Discussion):
    def check_models(self): pass

    def generate(self,side,retry):
        return f'Question {self.number} by {side}?'

    def structured(self,side,task,data,fields,tokens):
        if 'comment' in fields:return dict(comment=f'Final point from speaker {side}.')
        if 'progress' in fields:
            return dict(summary='Early points',progress='drifting',intervention='Try a concrete test?')
        if 'vote' in fields:
            return dict(vote='disagree' if side==self.dissent else 'agree')
        return dict(summary='The panel discussed cost.',proposal='Try a pilot.')

class FastStop(threading.Event):
    def wait(self,timeout=None):
        return super().wait(.002)


with tempfile.TemporaryDirectory() as folder, patch('conversation.worker',return_value='YQ=='):
    path=pathlib.Path(folder)/'sessions.sqlite3'
    ui.core.memory=ui.core.Memory(path)
    archive=Archive(ui.core.memory)
    for dissent in [None,8]:
        p=Panel('Private test',['same']*10,'en','off','same',0,archive)
        p.dissent=dissent
        lines=[]
        def event(kind,value):
            if kind=='line':
                lines.append(value)
                if len(lines)==12:p.request_finish()
        p.run(event,FastStop(),lambda *args:None)
        order=[s for s,_,_ in lines]
        assert sorted(order[:10])==list(range(10))
        assert order[10]==order[-1]==MOD and order[11]!=MOD
        assert order[12:]==[MOD,*range(10),MOD]
        assert ('Everyone agreed' in lines[-1][1])==(dissent is None)
        assert len(set(map(id,p.contexts)))==10
        for i in range(10):
            own=[m['content'] for m in p.messages(i) if m['role']=='assistant']
            assert own and all(f'by {i}?' in s for s in own)
        rows=Archive(ui.core.Memory(path)).read(p.key)
        assert len([r for r in rows if r[1].startswith('Vote')])==10
        assert rows[-2][2]==lines[-1][1] and rows[-1][-1]=='Completed'
        assert 'Private test'.encode() not in path.read_bytes()
    assert len(archive.sessions())==2 and not ui.core.memory.notes()
    archive.delete(p.key)
    assert len(archive.sessions())==1 and not archive.read(p.key)
    p=Panel('Timed',['same']*2,'en','off',None,.015,archive)
    p.dissent=None
    lines=[]
    start=time.monotonic()
    p.run(lambda k,v:lines.append(v) if k=='line' else None,FastStop(),lambda *a:time.sleep(.05))
    assert .45<time.monotonic()-start<1.5 and p.summary_saved
    assert all(s!=MOD for s,_,_ in lines) and lines[-1][0]==0
    # Accelerate playback while keeping real turn ordering and prefetch threads.
    for minutes in (60,120):
        now=[0.]
        p=Panel('Long discussion',['same']*10,'en','off','same',minutes,archive)
        p.dissent=None
        def played(audio,forward,stop):
            now[0]+=6 if p.closing_started else 12
        with patch('discussion.time',monotonic=lambda:now[0]),patch.object(p,'seconds',side_effect=lambda _:6 if p.closing_started else 12):
            p.run(lambda *args:None,FastStop(),played)
        assert minutes*60-60<=now[0]<=minutes*60
        assert p.summary_saved and p.number>200 and len(p.pending)<=10
        assert all(len(window)==4 for window in p.contexts)
        record=archive.read(p.key)
        assert len(p.final_comments)==10 and sum(label.startswith('Vote · ') and text=='agree' for _,label,text in record)==10
        assert any(phrase in record[-2][-1] for phrase in ('Everyone agreed','All agreed')), record[-2:]
        archive.delete(p.key)
    app=ui.QApplication([])
    with patch('conversation.installed',return_value=['same']):
        w=ui.Window()
        w.setAttribute(ui.Qt.WA_DontShowOnScreen)
        w.show()
        w.mode.setCurrentIndex(1)
        for i in range(15):app.processEvents()
        w.agents.setCurrentText('10');w.moderated.setChecked(True)
        w.pick_time(4);app.processEvents()
        assert w.duration.value()==120 and all(c.isVisible() for c in w.cards)
        w.highlight(MOD)
        assert w.stage.horizontalScrollBar().value()>0 or w.stage.verticalScrollBar().value()>0 or w.stage.viewport().height()>=w.stage.widget().height()
        w.agents.setCurrentText('2');w.moderated.setChecked(False)
        assert sum(c.isVisible() for c in w.cards)==2
        def search():
            dialog=app.activeModalWidget()
            dialog.findChild(ui.QLineEdit).setText('private test')
            def verify():
                global matches
                matches=dialog.findChild(ui.QListWidget).count()
                dialog.accept()
            ui.QTimer.singleShot(450,verify)
        ui.QTimer.singleShot(50,search)
        w.show_history()
        assert matches==1
        w.close()
print('Panel, moderation, ballots, deadline, local history and native UI passed.')
