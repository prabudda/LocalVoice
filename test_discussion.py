"""Exercise the native mode with a mock audio device and real local generation."""
import sys, pathlib, time, threading, tempfile

sys.path.append(str(pathlib.Path(__file__).resolve().parent))
import desktop as d
# Fifty exchanges without real audio. Check a long session never grows the
# context indefinitely and that no turn is generated after Stop.
class Simulated(d.discussion.Discussion):
    def check_models(self):pass
    def structured(self,*args):return {'summary':'Mock summary'}
    def generate(self,side,retry):
        messages=self.messages(side,retry)
        assert messages[-1]['role']=='user' and len(messages)<=11
        return f'Question {self.number}?'
class FastStop(threading.Event):
    def wait(self,timeout=None):
        return super().wait(.001)
fake=Simulated('Test',['A','B'],'en')
seen=[]
def event(kind,value):
    if kind=='line':
        seen.append(value[0])
        if len(seen)==100:fake.stop()
old_worker=d.core.worker
try:
    d.core.worker=lambda *args:'YQ=='
    fake.run(event,FastStop(),lambda *args:None)
finally:d.core.worker=old_worker
assert seen==[0,1]*50 and len(fake.history)==10
tmp=tempfile.TemporaryDirectory()
d.core.memory=d.core.Memory(pathlib.Path(tmp.name)/'sim.sqlite3')
app=d.QApplication([])
w=d.Window()
w.export_folder=pathlib.Path(tmp.name)/'exports'
w.text_only.blockSignals(True);w.text_only.setChecked(False)
w.setAttribute(d.Qt.WA_DontShowOnScreen)
w.show()
def until(condition,timeout=150):
    start=time.monotonic()
    while not condition():
        app.processEvents()
        if time.monotonic()-start>timeout:raise TimeoutError(w.duo_status.text())
        time.sleep(.015)
until(lambda:not w.busy)
assert w.model.count()
w.mode.setCurrentIndex(1)
w.duo_lang.setCurrentIndex(1 if '--si' in sys.argv else 0)
w.duo_defaults()
app.processEvents()
w.duo_web.blockSignals(True)
w.duo_web.setCurrentText('Auto' if '--web' in sys.argv else 'Off')
w.topic.setText('නගරවල ගස් සිටුවීමේ වාසි මොනවාද?' if '--si' in sys.argv else 'Could cities run entirely on renewable energy?')
if '--web' in sys.argv:w.topic.setText('අද ලංකාවේ පුවත්' if '--si' in sys.argv else 'Latest Australian news')
if '--preview' in sys.argv:w.grab().save('speech/duo.png')
class Muted:
    def __init__(self,**kw):self.latency=0
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def write(self,samples):time.sleep(.007)
d.sd.OutputStream=Muted
lines=[]
def track(i,event,value):
    if event=='line':
        lines.append(value)
        print(value,flush=True)
w.events.change.connect(track)
w.begin.click()
assert w.busy and w.halt.isEnabled() and w.mic is None
until(lambda:len(lines)>=2 or not w.busy)
assert w.busy,w.duo_status.text()
until(lambda:w.speakers[1].pose[0]>.28,10)
if '--preview' in sys.argv:w.grab().save('speech/duo-active.png')
assert w.speakers[0].track is None
if '--web' in sys.argv:
    assert w.sources_button.isEnabled() and 'https://' in w.source_view.toPlainText()
    print('Linked sources verified')
assert [n[0] for n in lines[:2]]==[0,1]
w.halt.click()
until(lambda:not w.busy)
assert not w.busy and not w.halt.isEnabled() and not w.recent
assert all(f.track is None for f in w.speakers)
w.begin.click()
time.sleep(.06)
w.halt.click()
until(lambda:not w.busy)
w.mode.setCurrentIndex(0)

for _ in range(40):
    app.processEvents()
    time.sleep(.025)
assert not w.busy and w.talk.isEnabled() and len(lines)==2
print('Passed',w.duo_status.text())
w.close()
tmp.cleanup()
print('closed',flush=True)
