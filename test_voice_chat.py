"""Offline tests for streaming voice chat, avatar selection and humane UI state."""
import base64
import io
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent))
import conversation as core
import desktop as d
import voice_chat


def sample_wav():
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setparams((1,2,24000,0,'NONE',''))
        w.writeframes(np.full(1200,1200,'<i2').tobytes())
    return buf.getvalue()


def test_whisper_ctx_and_split():
    assert core.whisper_audio_ctx(32000)==192
    assert core.whisper_audio_ctx(32000*4)==320
    assert core.whisper_audio_ctx(32000*35)==1500

    chunk,off=voice_chat.split_ready('Dr. Smith arrived early. Next sentence',0)
    assert chunk=='Dr. Smith arrived early.' and off==len(chunk)

    chunk,off=voice_chat.split_ready('First line here\nSecond line starts',0)
    assert chunk=='First line here' and off>len(chunk)

    long_clause=(
        'When you think about how local models run on a home computer without any cloud servers, '
        'everything stays private and responsive right on your desk'
    )
    chunk,off=voice_chat.split_ready(long_clause,0)
    assert chunk and chunk.endswith(',') and off<len(long_clause)


def test_respond_streaming():
    wav_b64=base64.b64encode(sample_wav()).decode()
    played=[]
    emitted=[]
    ready=threading.Event()
    stop=threading.Event()
    release=threading.Event()

    def fake_call(req,progress=None,stop=None):
        progress('Hello there! ')
        progress('Hello there! Let us test streaming.')
        assert ready.wait(2)
        assert release.wait(2)
        return dict(answer='Hello there! Let us test streaming.',sources='')

    def fake_play(audio,text,continuation=False):
        played.append((text,continuation))
        if len(played)==1:release.set()

    with patch.object(core,'call',side_effect=fake_call), \
         patch.object(core,'worker',side_effect=lambda lang,data:None if data is None else wav_b64):
        voice_chat.respond(dict(action='chat',text='hi',lang='en',model='m',web='off',history=[]),
                           3,lambda k,v:emitted.append((k,v)),stop,ready,fake_play)

    assert played==[('Hello there!',False),('Let us test streaming.',True)],played
    assert any(k=='LocalVoiceStream' for k,_ in emitted)
    assert ('LocalVoice','Hello there! Let us test streaming.') in emitted


def test_avatar_picker_and_stream_ui():
    app=d.QApplication.instance() or d.QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        prefs=d.QSettings(str(root/'settings.ini'),d.QSettings.IniFormat)
        d.core.memory=d.core.Memory(root/'test.sqlite3')
        with patch.object(d,'QSettings',return_value=prefs), \
             patch.object(d.core,'installed',return_value=['qwen3.5:9b']):
            w=d.Window()
            w.setAttribute(d.Qt.WA_DontShowOnScreen)
            w.show()
            end=time.monotonic()+5
            while w.busy:
                app.processEvents()
                assert time.monotonic()<end
                time.sleep(.01)
            # Default companion is Ava (tile 3)
            assert w.avatar.currentText()=='Ava' and w.face.tile==3
            assert w.companion_name.text()=='Ava'
            assert len(w.avatar_buttons)==12

            # Clicking Tara (tile 1) updates portrait, companion label, placeholder and saved preference
            w.avatar_buttons[1].click()
            app.processEvents()
            assert w.avatar.currentText()=='Tara' and w.face.tile==1
            assert w.companion_name.text()=='Tara'
            assert 'Tara' in w.text.placeholderText()
            assert prefs.value('voiceAvatar')=='Tara'

            # Live stream followed by final message should render once under Tara's name
            w.receive(w.gen,'LocalVoiceStream','First part')
            w.receive(w.gen,'LocalVoiceStream','First part and second.')
            w.receive(w.gen,'LocalVoice','First part and second.')
            plain=w.log.toPlainText()
            assert 'Tara' in plain and plain.count('First part and second.')==1
            w.close()


def test_regional_profiles():
    from panel_profiles import PEOPLE
    for person in PEOPLE:
        assert person.origin, person.name
        assert person.lang, person.name
        assert person.blend, person.name
        assert abs(sum(w for _,w in person.blend)-1.0)<1e-6, person.name
    # Verify real worker synthesis for Maya (Indian), Ava (velvety European) and Eli (South African)
    try:
        for idx in (0,3,9):
            raw=base64.b64decode(core.worker('en',dict(speaker=idx,text='Hello, let us take a closer look.')))
            with wave.open(io.BytesIO(raw)) as w:
                assert w.getframerate()==24000 and w.getnframes()>4000, idx
    finally:
        for p in list(core.processes.values()):
            if p.poll() is None:p.terminate()
        core.processes.clear()


if __name__=='__main__':
    test_whisper_ctx_and_split()
    test_respond_streaming()
    test_avatar_picker_and_stream_ui()
    test_regional_profiles()
    print('Voice chat streaming, dynamic Whisper sizing, avatar picker and regional accents passed.')
