"""Offline discussion export tests. All data, settings and outputs are temporary."""
import pathlib
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.append(str(pathlib.Path(__file__).resolve().parent))
import desktop as d
from discussion_markdown import export, filename


class Panel(d.discussion.Discussion):
    def check_models(self):pass

    def generate(self,side,retry):
        return f'Point {self.number}. What next?'

    def structured(self,side,task,data,fields,tokens):
        if 'vote' in fields:return {'vote':'agree'}
        return dict(summary='We need better data.',proposal='Run a pilot.')


with tempfile.TemporaryDirectory() as tmp, patch('conversation.worker',return_value='YQ=='):
    root=pathlib.Path(tmp)
    folder=root/'chosen'/'notes'
    d.core.memory=d.core.Memory(root/'memory.sqlite3')
    a=d.Archive(d.core.memory)
    topic='සිංහල: Should we run a pilot? <test> / cost'
    p=Panel(topic,['a','b'],'en','off','m',0,a,folder)
    def emit(event,value):
        if event=='line' and value[-1]==2:p.request_finish()
    p.run(emit,threading.Event(),lambda *args:None)
    path,=folder.glob('*.md')
    assert path.name.startswith('සිංහල Should') and path.parent==folder
    body=path.read_text(encoding='utf8')
    assert all(t in body for t in ['Completed','Key points',*p.names,'Moderator','Everyone agreed',
        'Point 0.','Point 1.','Run a pilot.','Final summary','Votes','Transcript','&lt;test&gt;'])
    again=a.export(p.key,folder)
    assert again!=path and again.read_bytes()==path.read_bytes()
    assert filename('..//CON.txt')=='_CON.txt'
    assert filename('???')=='Discussion'
    sample=export([('2026-12-30 11:22:33','Topic','../bad:*?'),
                   ('2026-12-30 11:22:34','Moderator · exploring','Two perspectives.'),
                   ('2026-12-30 11:22:35','Sources','https://example.org'),
                   ('2026-12-30 11:22:36','Maya','![image](https://example.org)')],folder)
    data=sample.read_text(encoding='utf8')
    assert 'Two perspectives.' in data and '## Sources' in data and '![' not in data
    events=[]
    bad=Panel(topic,['a','b'],'en','off',archive=a,folder=path)
    def stop_on_line(event,value):
        events.append(event)
        if event=='line':bad.stop()
    bad.run(stop_on_line,threading.Event(),lambda *args:None)
    assert 'export_error' in events and a.read(bad.key)[-1][-1]=='Stopped'
    assert path.read_text(encoding='utf8')==body
    app=d.QApplication([])
    settings=d.QSettings(str(root/'preferences.ini'),d.QSettings.IniFormat)
    with patch.object(d,'QSettings',return_value=settings),patch('conversation.installed',return_value=['a']), \
         patch.object(d.discussion,'Discussion',Panel),patch.object(d,'playback',lambda a,f,e:e.wait(.05)):
        def until(condition):
            deadline=time.monotonic()+5
            while not condition():
                app.processEvents()
                assert time.monotonic()<deadline
                time.sleep(.005)
        for i in range(2):
            w=d.Window()
            w.setAttribute(d.Qt.WA_DontShowOnScreen)
            w.show();w.mode.setCurrentIndex(1)
            until(lambda:not w.busy)
            if i==0:
                with patch.object(d.QFileDialog,'getExistingDirectory',return_value=str(folder)):
                    w.choose_folder.click()
            assert w.export_folder==folder
            w.topic.setText('Wind and solar')
            w.duo_web.setCurrentText('Off')
            w.begin.click()
            until(lambda:'Point 0.' in w.dialogue.toPlainText())
            if i==0:w.halt.click()
            else:w.close()
            until(lambda:not w.busy)
            w.close()
            files=list(folder.glob('Wind and solar*.md'))
            assert len(files)==i+1
            for f in files:
                data=f.read_text(encoding='utf8')
                assert 'Stopped' in data and 'Point 0.' in data and 'No final summary' in data
    settings.sync()
print('Markdown export, collisions, source safety, errors, folder persistence, Stop and Close passed.')
