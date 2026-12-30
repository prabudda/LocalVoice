"""Native podcast cameras. The original photo sheet stays intact and offline."""
from pathlib import Path
import math
import random
import time

import numpy as np
from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget
from studio_link import animation
from listener_frames import index as listener_index

class Face(QWidget):
    sheet=None

    def __init__(self,identity=None):
        super().__init__()
        if Face.sheet is None:
            Face.sheet=QPixmap(str(Path(__file__).with_name('studio.png')))
            if Face.sheet.isNull():raise RuntimeError('Missing podcast portraits: studio.png')
        self.setMinimumSize(225,210)
        self.pose=np.zeros(3)
        self._track=None
        self.epoch=None
        self.nod_start=-10
        self.active=False
        self.listening_live=False
        self.accent='#ffbe7e'
        self.corner_radius=14
        self.set_identity(identity)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.start(40)

    def set_identity(self,identity):
        self.identity=identity
        self.tile=11 if identity is None else identity
        w,h=self.sheet.width()//4,self.sheet.height()//3
        self.camera=self.sheet.copy(w*(self.tile%4)+2,h*(self.tile//4)+2,w-4,h-4)
        self.phase=self.tile*.73
        self.next_blink=time.monotonic()+random.uniform(1.2,5.6)
        self.reset_feeling()
        self.next_nod=time.monotonic()+random.uniform(1,6)
        self.reaction_length=.7
        self.nod_start=-10
        self.update()

    @property
    def track(self):
        return self._track

    @track.setter
    def track(self,value):
        if value is not None or (self._track is not None and self.epoch and self.epoch==animation.epoch):
            self.epoch=animation.submit(self.tile,value)
        self._track=value
        self.timer.setInterval(16 if value else 40)

    def reset_feeling(self):
        self.feeling=(2,0.)
        self.group=2
        self.amount=0.
        self.changed=time.monotonic()
        self.overlay=None
        self.avtr_motion=np.zeros(3)

    def listening(self,now):
        # Ease toward a personal baseline. Switching valence passes through
        # neutral, while blinks and nods keep the current expression.
        group,target=self.feeling
        dt=min(.12,max(0,now-self.changed))
        self.changed=now
        if group!=self.group:
            if self.amount<.04:self.group=group
            else:target=0.
        self.amount+=(target-self.amount)*(1-math.exp(-dt*4.2))
        blink=0
        t=now-self.next_blink
        if 0<=t<.22:
            phase=t/.08 if t<.08 else (.22-t)/.14
            blink=round(4*math.sin(math.pi*phase/2))
        elif t>=.22:self.next_blink=now+random.uniform(2.6,6.8)
        if not self.track and animation.frames and now>=self.next_nod:
            self.next_nod=now+random.uniform(5,14)
            self.nod_start=now
            self.reaction_length=random.uniform(.65,1.05)
        u=(now-self.nod_start)/self.reaction_length
        pulse=math.sin(u*math.pi)**2 if 0<u<1 else 0.
        intensity=self.amount*(1+.055*math.sin(now*1.58+self.phase))
        if pulse and not self.track:intensity+=.12*pulse
        if animation.avtr:
            sample=animation.avtr.listener(now,self.tile) if not self.track else None
            response=np.zeros(3)
            if sample is not None:
                # AVTR motion supplies timing and amplitude; local context supplies valence.
                pitch,yaw,roll,left,right,eye1,_,eye2,_,gaze=sample
                response=np.clip([pitch*.85,yaw*.58+gaze*190,(left-right)*14+abs(pitch)*.027],
                                 [-3.,-2.5,-.11],[3.,2.5,.18])
                if eye1+eye2>.012:blink=max(blink,min(4,round((eye1+eye2)*145)))
            self.avtr_motion+=.35*(response-self.avtr_motion)
            intensity+=self.avtr_motion[2]
        strength=min(5.,max(0.,intensity*5))
        def cached(level):
            return animation.idle.get(listener_index(self.tile,self.group,level,blink))
        low=int(strength)
        high=min(5,low+1)
        # At rest keep the mood visible even while the optional cache is warming.
        first=cached(low)
        second=cached(high)
        if blink and (first is None or second is None):
            blink=0
            first,second=cached(low),cached(high)
        self.overlay=(second,strength-low) if second is not None and strength>low else None
        if first is not None:return first
        if second is not None:return second
        return animation.idle.get(listener_index(self.tile,0,0))

    def meter(self,p,rect,index):
        bars=19
        left=rect.left()+16
        bottom=rect.bottom()-24
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(14,17,24,185))
        p.drawRoundedRect(QRectF(left-7,bottom-14,bars*4+12,28),10,10)
        p.setBrush(QColor(self.accent))
        for n in range(bars):
            k=index-bars+1+n
            v=self.track[0][k,0] if self.track and 0<=k<len(self.track[0]) else 0.
            h=2+17*v
            p.drawRoundedRect(QRectF(left+n*4,bottom-h/2,2.6,h),1.3,1.3)

    def paintEvent(self,event):
        now=time.monotonic()
        index=-1
        target=0.
        if self.track:
            frames,start=self.track
            index=int((now-start)*50)
            if 0<=index<len(frames):target=frames[index]
        self.pose+=.6*(target-self.pose)
        p=QPainter(self)
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        rect=QRectF(self.rect()).adjusted(2,2,-2,-2)
        if rect.height()>rect.width()*1.36:
            inset=(rect.height()-rect.width()*1.36)/2
            rect.adjust(0,inset,0,-inset)
        if rect.width()>rect.height()*1.35:
            inset=(rect.width()-rect.height()*1.35)/2
            rect.adjust(inset,0,-inset,0)
        outline=QPainterPath();outline.addRoundedRect(rect,self.corner_radius,self.corner_radius)
        p.setClipPath(outline)
        p.fillPath(outline,QColor('#11151d'))
        # Fixed lens with a small breathing motion. Preserve the face aspect ratio.
        size=max(rect.width(),rect.height())
        size*=1.018
        nod=(now-self.nod_start)/self.reaction_length
        shift=math.sin((now+self.phase)*1.6)*.85
        if 0<nod<1 and not self.track:shift+=2.6*math.sin(nod*math.pi)**2
        p.save()
        dy,dx=(self.avtr_motion[:2] if animation.avtr and not self.track else (0.,0.))
        p.translate(rect.center().x()-size/2+dx,rect.center().y()-size/2+shift+dy)
        p.scale(size/358,size/358)
        frame=animation.image(self.epoch,index) if self.track else None
        self.overlay=None
        if frame is None:frame=self.listening(now)
        if frame is None:
            p.drawPixmap(QRectF(0,0,358,358),self.camera,QRectF(self.camera.rect()))
        else:
            p.drawImage(QRectF(0,0,358,358),frame)
            if self.overlay:
                overlay,weight=self.overlay
                p.setOpacity(weight)
                p.drawImage(QRectF(0,0,358,358),overlay)
        p.restore()
        live=self.active or (self.identity is None and self.track is not None)
        if live:
            self.meter(p,rect,index)
            p.setClipping(False)
            glow=QColor(self.accent)
            glow.setAlpha(70)
            p.setPen(QPen(glow,6))
            p.setBrush(Qt.NoBrush);p.drawPath(outline)
            p.setPen(QPen(QColor(self.accent),2.6))
            p.drawPath(outline)
        elif self.listening_live:
            p.setClipping(False)
            pulse=int(130+70*math.sin(now*3.2))
            ring=QColor('#7ee0c2')
            ring.setAlpha(pulse)
            p.setPen(QPen(ring,2.6))
            p.setBrush(Qt.NoBrush);p.drawPath(outline)
        else:
            p.setClipping(False)
            p.setPen(QPen(QColor('#2a3242'),1.2))
            p.setBrush(Qt.NoBrush);p.drawPath(outline)
        p.end()

class Waveform(QWidget):
    """A rolling view of the amplitude of the current speaker's actual speech."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(63)
        self.setMinimumWidth(190)
        self.track=None
        self.name=''
        self.timer=QTimer(self);self.timer.timeout.connect(self.update);self.timer.start(48)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#191f28'))
        p.drawRoundedRect(QRectF(self.rect()),11,11)
        p.setPen(QColor('#ffc78a'))
        font=p.font();font.setBold(True);font.setPointSize(10);p.setFont(font)
        p.drawText(17,37,self.name or 'Studio mix')
        p.setPen(Qt.NoPen)
        start=122
        bars=max(1,(self.width()-start-14)//4)
        frames=[]
        index=0
        if self.track:
            frames,origin=self.track
            index=int((time.monotonic()-origin)*50)
        for n in range(bars):
            pos=index+n-bars//2
            level=frames[pos,0] if 0<=pos<len(frames) else 0
            h=3+level*40
            p.setBrush(QColor('#ffc78a' if level and pos<=index else '#5c697b' if level else '#394655'))
            p.drawRoundedRect(QRectF(start+n*4,31-h/2,2.5,h),1.25,1.25)
        if self.track:
            p.setBrush(QColor('#fff1ce'))
            p.drawRect(QRectF(start+bars//2*4,8,2,47))
        p.end()

