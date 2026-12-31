"""YouTube-ready 1080p MP4 podcast recorder with animated avatars, captions and studio audio."""
from datetime import datetime
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time
import wave

import numpy as np
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import (
    QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QTextOption
)

from discussion_markdown import filename as safe_stem

WIDTH=1920
HEIGHT=1080
FPS=30
AUDIO_RATE=48000


_cached_codec=None


def _choose_codec(exe):
    global _cached_codec
    if _cached_codec is not None:return _cached_codec
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    try:
        probe=subprocess.run([
            exe,'-hide_banner','-loglevel','error','-y',
            '-f','lavfi','-i','color=c=black:s=128x128:r=30:d=0.05','-frames:v','1',
            '-c:v','h264_nvenc','-preset','p4','-pix_fmt','yuv420p','-f','null','-'
        ],capture_output=True,creationflags=flags,timeout=8)
        if probe.returncode==0:
            _cached_codec=['-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq','20','-b:v','0']
            return _cached_codec
    except (OSError,subprocess.SubprocessError):pass
    _cached_codec=['-c:v','libx264','-preset','veryfast','-crf','20']
    return _cached_codec


def ffmpeg_path():
    return shutil.which('ffmpeg')


def output_path(folder,topic,started=None):
    dest=Path(folder)
    dest.mkdir(parents=True,exist_ok=True)
    stamp=(started or datetime.now()).strftime('%Y-%m-%d %H-%M-%S')
    base=f'{safe_stem(topic)} - {stamp}'
    candidate=dest/(base+'.mp4')
    n=2
    while candidate.exists():
        candidate=dest/f'{base} ({n}).mp4'
        n+=1
    return candidate


def _tile_rects(seats,active,area):
    """Compute balanced 16:9 broadcast tile rectangles for 2-11 visible seats."""
    n=len(seats)
    x0,y0,w,h=area.x(),area.y(),area.width(),area.height()
    gap=18
    if n==0:return []
    if n==1:return [(seats[0],QRectF(x0,y0,w,h))]
    if n==2:
        cw=(w-gap)/2
        return [(seats[0],QRectF(x0,y0,cw,h)),(seats[1],QRectF(x0+cw+gap,y0,cw,h))]
    if n==3:
        # Featured active speaker (or seat 0) large hero card + two tall full-bleed guest cards.
        lead=active if active in seats else seats[0]
        guests=[s for s in seats if s!=lead]
        lead_w=(w-gap*2)*.44
        guest_w=(w-gap*2-lead_w)/2
        return [
            (lead,QRectF(x0,y0,lead_w,h)),
            (guests[0],QRectF(x0+lead_w+gap,y0,guest_w,h)),
            (guests[1],QRectF(x0+lead_w+gap+guest_w+gap,y0,guest_w,h)),
        ]
    cols=2 if n<=4 else 3 if n<=6 else 4
    rows=(n+cols-1)//cols
    # Keep wide cards near natural portrait/studio aspect so faces fill edge-to-edge without over-cropping.
    max_cw=min((w-gap*(cols-1))/cols, ((h-gap*(rows-1))/rows)*1.42)
    cw=max_cw
    ch=(h-gap*(rows-1))/rows
    grid_w=cols*cw+gap*(cols-1)
    x_pad=(w-grid_w)/2
    out=[]
    for idx,seat in enumerate(seats):
        r,c=divmod(idx,cols)
        in_row=n-r*cols if r==rows-1 else cols
        row_offset=x_pad+(cols-in_row)*(cw+gap)/2
        out.append((seat,QRectF(x0+row_offset+c*(cw+gap),y0+r*(ch+gap),cw,ch)))
    return out


class PodcastRecorder:
    """Composes 1920x1080 30fps avatar video + synced 48kHz studio audio into YouTube MP4."""

    def __init__(self,folder,topic,panel,seats):
        exe=ffmpeg_path()
        if not exe:
            raise RuntimeError('FFmpeg was not found on PATH. Install FFmpeg to record YouTube MP4 videos.')
        self.ffmpeg=exe
        self.topic=topic.strip() or 'LocalVoice Podcast'
        self.panel=panel
        self.seats=list(seats)
        self.final_path=output_path(folder,self.topic)
        self.video_tmp=self.final_path.with_suffix('.video.tmp.mp4')
        self.audio_tmp=self.final_path.with_suffix('.audio.tmp.wav')

        self.canvas=QImage(WIDTH,HEIGHT,QImage.Format_RGB888)
        self.t0=time.monotonic()
        self.active_seat=None
        self.caption_speaker=''
        self.caption_color='#f3b886'
        self.caption_text=''
        self.waveform_track=None

        self._lock=threading.Lock()
        self._closed=False
        self._latest_frame=None
        self._frames_written=0
        self._video_error=None
        self._audio_samples=0

        self._wav=wave.open(str(self.audio_tmp),'wb')
        self._wav.setparams((1,2,AUDIO_RATE,0,'NONE',''))

        self._proc=self._start_encoder()
        self._queue=queue.Queue(maxsize=32)
        self._writer=threading.Thread(target=self._encode_loop,daemon=True,name='podcast-video-enc')
        self._writer.start()

    def _start_encoder(self):
        codec=_choose_codec(self.ffmpeg)
        cmd=[
            self.ffmpeg,'-hide_banner','-loglevel','error','-y',
            '-f','rawvideo','-pix_fmt','rgb24','-s',f'{WIDTH}x{HEIGHT}','-r',str(FPS),'-i','pipe:0',
            '-an','-pix_fmt','yuv420p',*codec,str(self.video_tmp),
        ]
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
        return subprocess.Popen(
            cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
            creationflags=flags,
        )

    def set_speaker(self,seat,text=None,append=False):
        self.active_seat=seat
        if seat is not None:
            self.caption_speaker=self.panel.names[seat]
            self.caption_color=self.panel.people[seat].accent
        if text is not None:
            self.caption_text=(self.caption_text+' '+text).strip() if append and self.caption_text else text.strip()

    def set_waveform(self,track):
        self.waveform_track=track

    def add_audio(self,samples,rate,start_monotonic):
        """Write exact played studio PCM into the 48kHz WAV timeline at start_monotonic."""
        if self._closed or len(samples)==0:return
        # Resample float32 [-1, 1] mono audio cleanly to 48 kHz int16.
        if rate!=AUDIO_RATE:
            positions=np.arange(0,len(samples),rate/AUDIO_RATE)
            resampled=np.interp(positions,np.arange(len(samples)),samples)
        else:
            resampled=samples
        pcm=(np.clip(resampled,-1.,1.)*32767).astype('<i2')
        with self._lock:
            if self._closed or self._wav is None:return
            target=max(0,round((start_monotonic-self.t0)*AUDIO_RATE))
            if target>self._audio_samples:
                gap=target-self._audio_samples
                # Write silence in bounded chunks to avoid large allocations.
                zero=bytes(min(gap,AUDIO_RATE)*2)
                while gap>0:
                    step=min(gap,AUDIO_RATE)
                    self._wav.writeframes(zero if step==AUDIO_RATE else bytes(step*2))
                    gap-=step
                    self._audio_samples+=step
            elif target<self._audio_samples:
                skip=self._audio_samples-target
                if skip>=len(pcm):return
                pcm=pcm[skip:]
            self._wav.writeframes(pcm.tobytes())
            self._audio_samples+=len(pcm)

    def _draw_canvas(self,faces,now):
        p=QPainter(self.canvas)
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform|QPainter.TextAntialiasing)
        bg=QLinearGradient(0,0,0,HEIGHT)
        bg.setColorAt(0.,QColor('#141924'))
        bg.setColorAt(1.,QColor('#0d1018'))
        p.fillRect(0,0,WIDTH,HEIGHT,bg)

        # --- Top Studio Header ---
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#1a202d'))
        p.drawRoundedRect(QRectF(44,20,WIDTH-88,62),14,14)

        f_brand=QFont('Segoe UI',14,QFont.Bold)
        p.setFont(f_brand)
        p.setPen(QColor('#f7f4ef'))
        p.drawText(QRectF(68,20,220,62),Qt.AlignVCenter|Qt.AlignLeft,'LocalVoice Studio')

        # REC / PODCAST badge
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#4e222a'))
        p.drawRoundedRect(QRectF(274,35,122,32),11,11)
        p.setBrush(QColor('#ff6b78'))
        p.drawEllipse(QRectF(288,46,10,10))
        p.setFont(QFont('Segoe UI',10,QFont.Bold))
        p.setPen(QColor('#ffd6da'))
        p.drawText(QRectF(304,35,88,32),Qt.AlignVCenter|Qt.AlignLeft,'PODCAST')

        # Topic
        f_topic=QFont('Segoe UI',14,QFont.DemiBold)
        p.setFont(f_topic)
        p.setPen(QColor('#dfe6f2'))
        topic_rect=QRectF(420,20,WIDTH-640,62)
        metrics=p.fontMetrics()
        topic_elided=metrics.elidedText(self.topic,Qt.ElideRight,int(topic_rect.width()))
        p.drawText(topic_rect,Qt.AlignVCenter|Qt.AlignLeft,topic_elided)

        # Elapsed clock
        elapsed=max(0,int(now-self.t0))
        clock=f'{elapsed//3600:02}:{elapsed//60%60:02}:{elapsed%60:02}'
        p.setFont(QFont('Consolas',14,QFont.Bold))
        p.setPen(QColor('#f3b886'))
        p.drawText(QRectF(WIDTH-210,20,142,62),Qt.AlignVCenter|Qt.AlignRight,clock)

        # --- Main Avatar Stage ---
        stage_area=QRectF(44,98,WIDTH-88,800)
        for seat,rect in _tile_rects(self.seats,self.active_seat,stage_area):
            face=faces[seat]
            is_active=(seat==self.active_seat)
            accent=self.panel.people[seat].accent

            card_path=QPainterPath()
            card_path.addRoundedRect(rect,18,18)
            p.save()
            p.setClipPath(card_path)
            p.fillPath(card_path,QColor('#161b25'))

            # Full-bleed edge-to-edge cover-fit preserving aspect ratio with gentle headroom.
            frame=getattr(face,'rendered_frame',None)
            overlay=getattr(face,'rendered_overlay',None)
            side=max(rect.width(),rect.height())*1.02
            y_bias=(side-rect.height())*.18
            img_rect=QRectF(rect.center().x()-side/2,rect.center().y()-side/2+y_bias,side,side)
            if frame is not None:
                p.drawImage(img_rect,frame)
                if overlay:
                    ov_img,ov_w=overlay
                    p.setOpacity(ov_w)
                    p.drawImage(img_rect,ov_img)
                    p.setOpacity(1.)
            else:
                p.drawPixmap(img_rect,face.camera,QRectF(face.camera.rect()))

            # Soft bottom gradient for legible nameplate
            grad=QLinearGradient(0,rect.bottom()-86,0,rect.bottom())
            grad.setColorAt(0.,QColor(12,15,22,0))
            grad.setColorAt(1.,QColor(12,15,22,215))
            p.fillRect(QRectF(rect.left(),rect.bottom()-86,rect.width(),86),grad)

            # Nameplate pill
            name=self.panel.names[seat]
            p.setFont(QFont('Segoe UI',15 if len(self.seats)<=4 else 12,QFont.Bold))
            tw=p.fontMetrics().horizontalAdvance(name)+(38 if is_active else 24)
            pill=QRectF(rect.left()+16,rect.bottom()-48,min(rect.width()-32,tw+12),34)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(18,22,31,210))
            p.drawRoundedRect(pill,11,11)
            if is_active:
                p.setBrush(QColor(accent))
                p.drawEllipse(QRectF(pill.left()+12,pill.center().y()-5,10,10))
                p.setPen(QColor(accent))
                p.drawText(pill.adjusted(28,0,-8,0),Qt.AlignVCenter|Qt.AlignLeft,name)
            else:
                p.setPen(QColor('#dce4f0'))
                p.drawText(pill.adjusted(14,0,-8,0),Qt.AlignVCenter|Qt.AlignLeft,name)
            p.restore()

            # Active speaker glow border vs subtle resting frame
            if is_active:
                glow=QColor(accent);glow.setAlpha(85)
                p.setPen(QPen(glow,7))
                p.setBrush(Qt.NoBrush);p.drawPath(card_path)
                p.setPen(QPen(QColor(accent),3.2))
                p.drawPath(card_path)
            else:
                p.setPen(QPen(QColor('#283143'),1.5))
                p.setBrush(Qt.NoBrush);p.drawPath(card_path)

        # --- Bottom Caption & Waveform Bar ---
        bar=QRectF(44,914,WIDTH-88,142)
        p.setPen(QPen(QColor('#273042'),1.5))
        p.setBrush(QColor('#171c26'))
        p.drawRoundedRect(bar,16,16)

        if self.caption_speaker:
            p.setFont(QFont('Segoe UI',12,QFont.Bold))
            p.setPen(QColor(self.caption_color))
            p.drawText(QRectF(72,926,420,28),Qt.AlignVCenter|Qt.AlignLeft,self.caption_speaker)
        caption=self.caption_text
        if len(caption)>190:
            caption='…'+caption[-189:].lstrip()
        p.setFont(QFont('Segoe UI',15,QFont.Normal))
        p.setPen(QColor('#eef2f8'))
        opt=QTextOption(Qt.AlignLeft|Qt.AlignTop)
        opt.setWrapMode(QTextOption.WordWrap)
        p.drawText(QRectF(72,956,WIDTH-520,88),caption or 'Starting local podcast…',opt)

        # Live rolling waveform on right of caption bar
        wf_x,wf_y,wf_w,wf_h=WIDTH-414,936,342,98
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#121620'))
        p.drawRoundedRect(QRectF(wf_x,wf_y,wf_w,wf_h),12,12)
        bars=46
        frames=[]
        w_idx=0
        if self.waveform_track:
            frames,origin=self.waveform_track
            w_idx=int((now-origin)*50)
        for n in range(bars):
            pos=w_idx+n-bars//2
            lvl=float(frames[pos,0]) if 0<=pos<len(frames) else 0.
            bh=4.+lvl*70.
            col=self.caption_color if (lvl and pos<=w_idx) else '#5c697b' if lvl else '#2d3748'
            p.setBrush(QColor(col))
            p.drawRoundedRect(QRectF(wf_x+16+n*6.8,wf_y+wf_h/2-bh/2,4.0,bh),2.,2.)
        p.end()

    def capture(self,faces):
        """Render current 1080p frame on Qt thread and queue non-blocking for FFmpeg."""
        if self._closed or self._video_error:return
        now=time.monotonic()
        target_index=max(0,int((now-self.t0)*FPS))
        self._draw_canvas(faces,now)
        raw=bytes(self.canvas.constBits())
        try:
            self._queue.put_nowait((target_index,raw))
        except queue.Full:
            # Drop intermediate capture; writer preserves wall-clock sync via target_index.
            try:self._queue.get_nowait()
            except queue.Empty:pass
            try:self._queue.put_nowait((target_index,raw))
            except queue.Full:pass

    def _encode_loop(self):
        last_raw=None
        try:
            while True:
                item=self._queue.get()
                if item is None:break
                target_index,raw=item
                last_raw=raw
                # Emit exact frame count up to target_index so A/V stays locked to wall clock.
                while self._frames_written<=target_index:
                    self._proc.stdin.write(last_raw)
                    self._frames_written+=1
        except OSError as exc:
            self._video_error=str(exc)
        finally:
            try:
                if self._proc and self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:pass

    def finish(self):
        """Finalize video + audio into a YouTube-ready +faststart MP4 and return its Path."""
        with self._lock:
            if self._closed:return self.final_path
            self._closed=True
        self._queue.put(None)
        self._writer.join(timeout=30)
        rc=self._proc.wait(timeout=30) if self._proc else -1
        stderr_text=''
        try:
            if self._proc and self._proc.stderr:
                stderr_text=self._proc.stderr.read().decode('utf8','replace').strip()
        except OSError:pass

        # Pad WAV tail to match exact video duration so audio & video end together.
        video_seconds=max(1/FPS,self._frames_written/FPS)
        target_samples=round(video_seconds*AUDIO_RATE)
        with self._lock:
            if self._wav is not None:
                if target_samples>self._audio_samples:
                    rem=target_samples-self._audio_samples
                    zero=bytes(min(rem,AUDIO_RATE)*2)
                    while rem>0:
                        step=min(rem,AUDIO_RATE)
                        self._wav.writeframes(zero if step==AUDIO_RATE else bytes(step*2))
                        rem-=step
                        self._audio_samples+=step
                self._wav.close()
                self._wav=None

        try:
            if self._video_error or rc!=0 or self._frames_written==0:
                raise RuntimeError(self._video_error or stderr_text or 'Video encoding failed.')
            flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
            mux=subprocess.run([
                self.ffmpeg,'-hide_banner','-loglevel','error','-y',
                '-i',str(self.video_tmp),'-i',str(self.audio_tmp),
                '-c:v','copy','-c:a','aac','-b:a','192k','-ar',str(AUDIO_RATE),'-ac','2',
                '-movflags','+faststart','-shortest',str(self.final_path),
            ],capture_output=True,text=True,creationflags=flags,timeout=180)
            if mux.returncode!=0:
                raise RuntimeError(mux.stderr.strip() or 'Could not mux recorded audio and video.')
            return self.final_path
        finally:
            self.video_tmp.unlink(missing_ok=True)
            self.audio_tmp.unlink(missing_ok=True)
