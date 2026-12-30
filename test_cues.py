"""Exercise cue policy and timing with simulated turns. No microphone or output device needed."""
from pathlib import Path
import sys, time, tempfile
sys.path.append(str(Path(__file__).resolve().parent))
import cues

def test_policy():
    for text in ['Hi there','How are you today?', 'What is two plus two?', 'What is research?',
                 'What is my name?', 'What time is it?', 'What is the weather today?',
                 'Thanks!', 'Quickly compare these two cars', 'ඔයාට කොහොමද?', 'දැන් වෙලාව කීයද?']:
        assert cues.classify(text,True) is None,text
    for text,kind in [('Research the latest local news','lookup'),('අද පුවත් හොයලා දෙන්න','lookup'),
                      ('Please compare these two mortgages','compare'),('මේ දෙක සසඳලා බලන්න','compare'),
                      ('Build me a training plan','plan'),('මට සැලැස්මක් හදන්න','plan'),
                      ('Please analyze the root cause of this issue in detail','analysis')]:
        assert cues.classify(text,True)==kind,text
    assert cues.classify('Please search for recent news',False) is None

def test_desktop():
    import desktop as d
    app=d.QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        d.core.memory=d.core.Memory(Path(tmp)/'test.db')
        d.core.installed=lambda:['qwen3.5:9b']
        w=d.Window()
        w.cues.blockSignals(True);w.cues.setChecked(True)
        def wait():
            until=time.monotonic()+10
            while w.busy:
                app.processEvents()
                assert time.monotonic()<until
                time.sleep(.01)
        wait()
        events=[]
        def mock(data,**kwargs):
            if data['action']=='listen':
                time.sleep(.8)
                events.append('heard')
                return text
            if data['action']=='chat':
                time.sleep(delay)
                return {'answer':'Test','sources':''}

        d.core.call=mock
        d.core.worker=lambda lang,data:None if data is None else "UklGRg=="
        def play(audio,emit,stop,cue=False,delivery=None):
            events.append('cue' if cue else 'reply')
            if cue:
                assert audio.startswith(b'RIFF')
                time.sleep(.2)
        d.playback=play
        d.voice_chat.trim_padding=lambda audio:audio
        text='Hello, how are you?';delay=1.2
        w.turn(pcm=b'x');wait()
        assert events==['heard','reply'],events
        text='Compare these two laptop models'
        events.clear();delay=.05
        w.turn(pcm=b'x');wait()
        assert events==['heard','reply'],events
        events.clear();delay=1.2
        w.turn(pcm=b'x');wait()
        assert events==['heard','cue','reply'],events
        events.clear()
        w.turn(pcm=b'x');wait()
        assert events==['heard','reply'],events
        w.last_cue=-100
        events.clear();w.turn(pcm=b'x');time.sleep(.95);w.cancel()
        time.sleep(1.2);app.processEvents()
        assert events==['heard'],events
        w.close()

if __name__=='__main__':
    test_policy();test_desktop()
    print('Cue policy, delay, cooldown and cancellation passed.')
