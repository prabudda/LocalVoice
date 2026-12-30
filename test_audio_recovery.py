"""Simulate a lost Windows output without playing sound."""
import base64
import io
import tempfile
import sys
import threading
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parent))
import desktop as ui


class Stop(threading.Event):
    def wait(self,seconds=None):
        return self.is_set()


def fail():
    raise ui.sd.PortAudioError('Unanticipated host error',-9999,(0,6,'There is no driver installed on your system.'))


buf=io.BytesIO()
with wave.open(buf,'wb') as wav:
    wav.setparams((1,2,24000,0,'NONE',''))
    wav.writeframes(ui.np.arange(8500,dtype='<i2').tobytes())
audio=buf.getvalue()
hosts=[dict(name='Windows WASAPI',default_output_device=6),
       dict(name='Windows DirectSound',default_output_device=3)]
events=[]
def emit(event,value):
    events.append(event)
stop=Stop()
routes=[]
written=[]


class FakeStream:
    latency=.05
    def __init__(self,**options):
        self.device=options.get('device')
        routes.append(self.device)
        if self.device==6:fail()

    def __enter__(self):return self
    def __exit__(self,*args):pass
    def write(self,block):
        if self.device==3 and len(written)==6:fail()
        written.append(block.copy())


with patch.object(ui.sd,'query_hostapis',return_value=hosts):
    with patch.object(ui.sd,'OutputStream',FakeStream):
        ui.discussion_playback(audio,emit,stop)
        assert routes==[6,3,None]
        assert 'audio_unavailable' not in events
        expected=ui.np.pad(ui.np.arange(8500,dtype='f')/32768,(4000,0))
        ui.np.testing.assert_array_equal(ui.np.concatenate(written),expected)

    with patch.object(ui.sd,'OutputStream',side_effect=lambda **kwargs:fail()) as output:
        ui.discussion_playback(audio,emit,stop)
        assert output.call_count==3 and events[-1]=='audio_unavailable'
        stop.set()
        ui.discussion_playback(audio,emit,stop)
        assert output.call_count==3

    # A later turn can open a stream normally again.
    stop.clear()
    with patch.object(ui.sd,'OutputStream',FakeStream):
        ui.discussion_playback(audio,emit,stop)
    assert events[-1]=='play' and events.count('audio_unavailable')==1
class Panel(ui.discussion.Discussion):
    def check_models(self):pass
    def generate(self,side,retry):return f'Point {self.number}?'
    def structured(self,side,task,data,fields,tokens):
        return dict(vote='agree',comment='My final point.',summary='Both spoke.',proposal='Continue.')

with tempfile.TemporaryDirectory() as tmp, patch('conversation.worker',return_value=base64.b64encode(audio)), \
        patch.object(ui.sd,'query_hostapis',return_value=hosts), \
        patch.object(ui.sd,'OutputStream',side_effect=lambda **kwargs:fail()):
    archive=ui.Archive(ui.core.Memory(Path(tmp)/'history.sqlite3'))
    panel=Panel('Silent panel',['a','b'],'en','off','c',archive=archive,folder=tmp)
    panel.playback_stop=Stop()
    events.clear()
    def conclude(event,value):
        events.append(event)
        if event=='line' and value[-1]==2:panel.request_finish()
    panel.run(conclude,Stop(),ui.discussion_playback)
    assert events.count('audio_unavailable')==6 and panel.summary_saved
    content=next(Path(tmp).glob('*.md')).read_text(encoding='utf8')
    assert 'Completed' in content and 'Everyone agreed' in content
print('Device open failure, mid-turn recovery, text fallback, Stop and reconnection passed.')
