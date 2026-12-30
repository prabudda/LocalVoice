"""Offline tests for speculative turn ordering and speech continuity."""
import io
import sys
import threading
import wave
from pathlib import Path
import numpy as np

sys.path.append(str(Path(__file__).resolve().parent))
from discussion import Discussion,trim_padding
from turn_buffer import TurnBuffer,join_speech

def sample(sign=1):
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setparams((1,2,16000,0,'NONE',''))
        w.writeframes(np.pad(np.full(1600,sign*3000,'<i2'),4000).tobytes())
    return out.getvalue()

a,b=map(trim_padding,(sample(),sample(-1)))
with wave.open(io.BytesIO(join_speech(a,b))) as f:
    x=np.frombuffer(f.readframes(f.getnframes()),'<i2')
    assert len(x)==8000 and np.count_nonzero(x==3000)==np.count_nonzero(x==-3000)==1600

next_started=threading.Event()
third_ready=threading.Event()
final_started=threading.Event()
spoken=[]
class Panel(Discussion):
    def check_models(self):pass
    def structured(self,*args):return {}
    def generate(self,side,retry):
        if self.number==1:next_started.set()
        if self.number==2:third_ready.set()
        return f'Point {self.number}.'
    def audio(self,side,text):
        if text=='Point 0.':assert next_started.wait(2)
        return a
    def final_comment(self,side,left):
        if side==0:final_started.set()
        return f'Conclusion {side}.'
    def closing(self,emit):
        assert set(self.final_comments)==set(self.names)
        return 0,'All done.'

p=Panel('Topic',['same']*2,'en','off')
def play(audio,emit,stop):
    if not p.closing_started:
        assert third_ready.wait(2)
        assert p.number==1 and len(p.history)==1
        p.request_finish()
    elif not p.final_comments:
        assert final_started.wait(2)
def event(kind,value):
    if kind=='line':spoken.append(value[1])
p.run(event,threading.Event(),play)
assert p.summary_saved and not any(x in spoken for x in ('Point 1.','Point 2.'))
assert p.number==1 and p.history[-1][1]=='Point 0.'

calls=[]
class Sample(Discussion):
    def audio(self,side,text):
        calls.append(text)
        return a if len(calls)==1 else b
buf=TurnBuffer(Sample('Topic',['m','m'],'en','off'))
buf.preview_sentence(0,'SEARCH: Find some facts about London. First')
assert not buf.partial
first='We can try a new traffic light.'
buf.preview_sentence(0,first+' This')
assert buf.synthesize(0,first+' This is useful.').result(2)==join_speech(a,b)
assert calls==[first,'This is useful.']
print('Overlap, sentence assembly, cancellation, no unspoken history and closing handoffs passed.')

# A full first sentence can play before text generation returns. A partial
# handoff must neither repeat the first sentence nor leak the unsaid tail.
class StreamPanel(Panel):
    def generate(self,side,retry):
        if self.number==0:
            self.preview_sentence(side,first+' This')
            assert release.wait(3)
            return first+' This is useful.'
        return f'Future {self.number}.'
    def audio(self,side,text):
        return a if text==first else b

for interrupt in (False,True):
    release=threading.Event()
    streamed=StreamPanel('Topic',['m','m'],'en','off')
    clips=[]
    def listen(audio,emit,stop):
        clips.append(audio)
        if len(clips)==1:
            if interrupt:streamed.stop()
            release.set()
        else:streamed.stop()
    streamed.run(lambda *args:None,threading.Event(),listen)
    assert clips==([a] if interrupt else [a,b])
    assert list(streamed.history)==[(0,first if interrupt else first+' This is useful.')]
print('Early playback and interrupted transcript passed.')

