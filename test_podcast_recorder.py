"""Verify YouTube-ready 1080p MP4 podcast recording with animated avatars and synced audio."""
import base64
import io
import json
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent))
import desktop as d
from panel_profiles import Panel, MOD
from podcast_recorder import PodcastRecorder, ffmpeg_path, output_path


def tone_wav(seconds=0.8, rate=24000, freq=440.0):
    t=np.arange(int(rate*seconds),dtype='f')/rate
    pcm=(0.25*np.sin(2*np.pi*freq*t)*32767).astype('<i2')
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setparams((1,2,rate,0,'NONE',''))
        w.writeframes(pcm.tobytes())
    return buf.getvalue(), (pcm.astype('f')/32768.0), rate


def probe(mp4_path):
    ffprobe=str(Path(ffmpeg_path()).with_name('ffprobe.exe'))
    out=subprocess.check_output([
        ffprobe,'-v','error','-show_streams','-show_format','-of','json',str(mp4_path)
    ])
    return json.loads(out)


def test_direct_recorder_mp4():
    app=d.QApplication.instance() or d.QApplication([])
    panel=Panel((3,9,0,1,2,4,5,6,7,8,10))  # Ava, Eli, Maya, ...
    faces=[d.Face(panel.order[i]) for i in range(len(panel.names))]
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        rec=PodcastRecorder(folder,'Future of local AI podcasts',panel,[0,1,MOD])
        _,samples,rate=tone_wav(0.6)
        env=d.shapes(samples,rate)
        t_audio=time.monotonic()
        rec.set_speaker(0,'Welcome to LocalVoice Studio! Today we are exploring local AI podcasts.')
        rec.set_waveform((env,t_audio))
        rec.add_audio(samples,rate,t_audio)
        for _ in range(18):
            rec.capture(faces)
            time.sleep(1/30)
        rec.set_speaker(1,'It feels great to have real-time avatars and voices running right on your desk.')
        t2=time.monotonic()
        rec.set_waveform((env,t2))
        rec.add_audio(samples,rate,t2)
        for _ in range(18):
            rec.capture(faces)
            time.sleep(1/30)
        saved=rec.finish()
        assert saved.is_file() and saved.suffix=='.mp4'
        assert not rec.video_tmp.exists() and not rec.audio_tmp.exists()
        info=probe(saved)
        streams={s['codec_type']:s for s in info['streams']}
        assert 'video' in streams and 'audio' in streams
        v,a=streams['video'],streams['audio']
        assert v['codec_name']=='h264' and v['width']==1920 and v['height']==1080 and v['pix_fmt']=='yuv420p'
        assert a['codec_name']=='aac' and int(a['sample_rate'])==48000 and int(a['channels'])==2
        dur=float(info['format']['duration'])
        assert dur>=0.8, dur
        # Collision avoidance produces unique filenames
        second=output_path(folder,'Future of local AI podcasts')
        assert second!=saved


def test_desktop_record_ui():
    app=d.QApplication.instance() or d.QApplication([])
    wav_bytes,_,_=tone_wav(0.35)
    wav_b64=base64.b64encode(wav_bytes).decode()

    class ShortPanel(d.discussion.Discussion):
        def check_models(self):pass
        def generate(self,side,retry):return f'Great observation from turn {self.number}.'
        def structured(self,side,task,data,fields,tokens):
            if 'vote' in fields:return {'vote':'agree'}
            return dict(summary='Summary.',proposal='Continue.')

    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        prefs=d.QSettings(str(root/'s.ini'),d.QSettings.IniFormat)
        prefs.setValue('discussionFolder',tmp)
        d.core.memory=d.core.Memory(root/'m.sqlite3')
        with patch.object(d,'QSettings',return_value=prefs), \
             patch.object(d.core,'installed',return_value=['m']), \
             patch.object(d.discussion,'Discussion',ShortPanel), \
             patch.object(d.core,'worker',return_value=wav_b64), \
             patch.object(d,'playback',lambda a,e,s:s.wait(.25)):
            w=d.Window()
            w.setAttribute(d.Qt.WA_DontShowOnScreen)
            w.show();w.mode.setCurrentIndex(1)
            def until(cond):
                end=time.monotonic()+15
                while not cond():
                    app.processEvents()
                    assert time.monotonic()<end,w.duo_status.text()
                    time.sleep(.01)
            until(lambda:not w.busy)
            w.text_only.setChecked(True)
            assert not w.record_video.isEnabled()
            w.text_only.setChecked(False)
            assert w.record_video.isEnabled()
            w.record_video.setChecked(True)
            assert prefs.value('discussionRecordVideo',type=bool) is True
            w.duo_web.setCurrentText('Off')
            w.topic.setText('YouTube recording test')
            w.begin.click()
            assert w.recorder is not None and 'REC' in w.broadcast.text()
            until(lambda:'Great observation from turn 0.' in w.dialogue.toPlainText())
            time.sleep(.25);app.processEvents()
            w.halt.click()
            until(lambda:not w.busy and not w.finalizing_recording)
            mp4s=list(root.glob('YouTube recording test*.mp4'))
            assert len(mp4s)==1 and mp4s[0].stat().st_size>10000
            info=probe(mp4s[0])
            assert {s['codec_type'] for s in info['streams']}=={'video','audio'}
            w.close()


if __name__=='__main__':
    assert ffmpeg_path(), 'FFmpeg required'
    test_direct_recorder_mp4()
    test_desktop_record_ui()
    print('YouTube 1080p MP4 podcast recording, A/V muxing and native UI passed.')
