"""Native podcast cameras. The original photo sheet stays intact and offline."""
from pathlib import Path
import math
import random
import time

import numpy as np
from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget
from studio_link import animation, detect_refresh_rate
from listener_frames import index as listener_index, strip_slot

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
        self.thinking_live=False
        self.rendered_frame=None
        self.rendered_overlay=None
        self.accent='#ffbe7e'
        self.corner_radius=14
        self.set_identity(identity)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.setTimerType(Qt.PreciseTimer)
        self._frame_ms=max(8,int(1000/detect_refresh_rate()))
        self.timer.start(self._frame_ms)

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
        self.timer.setInterval(self._frame_ms)

    def reset_feeling(self):
        self.feeling=(2,0.)
        self.group=2
        self.amount=0.
        self.changed=time.monotonic()
        self.overlay=None
        self.avtr_motion=np.zeros(3)
        self.look_dir=0
        self.active_look=0
        self.look_ready_at=0.
        self.strip='yaw'
        self.pos=0.
        self.vel=0.
        self.gesture=None
        self.pending_gesture=None
        self.next_behavior=time.monotonic()+random.uniform(3.5,8.0)

    def set_look_target(self,direction):
        """Turn smoothly toward the active speaker (-1 viewer-left, +1 viewer-right, 0 center)."""
        direction=-1 if direction<0 else 1 if direction>0 else 0
        if direction!=self.look_dir:
            self.look_dir=direction
            # Hold current pose during natural reaction delay; never snap back to 0.
            self.look_ready_at=time.monotonic()+random.uniform(.22,.72)

    def trigger_gesture(self,kind,direction=0,duration=None):
        """Queue a smooth, zero-jump 3D head gesture (nod, shake, think, glance, tilt)."""
        now=time.monotonic()
        if not direction:
            direction=self.active_look if self.active_look else random.choice((-1,1))
        if duration is None:
            duration={
                'nod':random.uniform(1.05,1.55),
                'shake':random.uniform(1.30,1.80),
                'think':random.uniform(2.0,3.2),
                'glance':random.uniform(1.8,3.0),
                'tilt':random.uniform(1.8,2.8),
            }.get(kind,1.8)
        want_strip={
            'nod':'pitch',
            'tilt':'pitch',
            'shake':'skeptic',
            'think':'think_l' if direction<0 else 'think_r',
            'glance':'yaw',
        }.get(kind,'yaw')
        if want_strip==self.strip or abs(self.pos)<=.05:
            self.strip=want_strip
            if want_strip!='yaw' and abs(self.pos)<=.05:
                self.pos=0.;self.vel=0.
            self.gesture=(kind,now,duration,direction)
            self.pending_gesture=None
        else:
            # Smoothly glide back to neutral 0 first, then enter the new strip seamlessly.
            self.gesture=None
            self.pending_gesture=(kind,want_strip,duration,direction)
        self.next_behavior=now+duration+random.uniform(4.2,9.2)

    def _step_spring(self,target,dt,omega=6.2,zeta=.96):
        dt=min(.035,max(.001,dt))
        acc=omega*omega*(target-self.pos)-2.*zeta*omega*self.vel
        self.vel+=acc*dt
        self.pos+=self.vel*dt
        lo=0. if self.strip in ('think_l','think_r') else -1.
        if self.pos<lo:self.pos=lo;self.vel=0.
        elif self.pos>1.:self.pos=1.;self.vel=0.

    def _choose_motion(self,now,dt):
        """Drive smooth critically-damped 3D listener motion with zero sudden jumps."""
        if now>=self.look_ready_at:
            self.active_look=self.look_dir

        # Schedule organic, mood-appropriate movements during long turns.
        if self.gesture is None and self.pending_gesture is None and not self.track and now>=self.next_behavior:
            if self.thinking_live:
                self.trigger_gesture('think',random.choice((-1,1)),random.uniform(1.9,2.8))
            elif self.listening_live:
                choice=random.choices(('tilt','nod','think'),weights=(42,36,22))[0]
                self.trigger_gesture(choice,random.choice((-1,1)))
                self.next_behavior=now+random.uniform(5.2,10.5)
            elif self.active_look!=0 or animation.frames:
                if self.group==1 and self.amount>.24:
                    choice=random.choices(('shake','think','glance'),weights=(38,38,24))[0]
                elif self.group==0 and self.amount>.20:
                    choice=random.choices(('nod','tilt','glance'),weights=(45,30,25))[0]
                else:
                    choice=random.choices(('think','glance','tilt','nod'),weights=(34,30,20,16))[0]
                side=-self.active_look if (choice in ('think','glance') and self.active_look and random.random()<.65) else (self.active_look or random.choice((-1,1)))
                self.trigger_gesture(choice,side)
            else:
                choice=random.choices(('glance','tilt','think'),weights=(45,35,20))[0]
                self.trigger_gesture(choice,random.choice((-1,1)),random.uniform(1.8,2.8))
                self.next_behavior=now+random.uniform(6.5,13.0)

        # Transition smoothly through 0.0 when switching between orthogonal strips.
        if self.pending_gesture is not None:
            self._step_spring(0.,dt,omega=7.2)
            if abs(self.pos)<=.045:
                kind,want_strip,duration,direction=self.pending_gesture
                self.strip=want_strip
                self.pos=0.;self.vel=0.
                self.gesture=(kind,now,duration,direction)
                self.pending_gesture=None
            return animation.idle_image(strip_slot(self.tile,self.strip,self.pos))

        if self.gesture is not None:
            kind,start,duration,direction=self.gesture
            u=(now-start)/max(.1,duration)
            if u>=1.:
                self.gesture=None
            else:
                if kind=='nod':
                    cycles=2 if duration>=1.3 else 1
                    target=math.sin(math.pi*u)*(.5-.5*math.cos(2*math.pi*cycles*u))*.92
                    self._step_spring(target,dt,omega=10.5,zeta=.9)
                elif kind=='shake':
                    target=math.sin(2*math.pi*1.6*u)*(math.sin(math.pi*u)**1.2)*direction*.92
                    self._step_spring(target,dt,omega=11.0,zeta=.88)
                elif kind=='think':
                    target=math.sin(math.pi*min(.5,u*2.4))*math.sin(math.pi*min(.5,(1-u)*2.4))*.92
                    self._step_spring(target,dt,omega=5.6)
                elif kind=='glance':
                    # Yaw convention: +pos = viewer-left, -pos = viewer-right.
                    sign=1. if direction<0 else -1.
                    target=sign*math.sin(math.pi*min(.5,u*2.5))*math.sin(math.pi*min(.5,(1-u)*2.5))*.86
                    self._step_spring(target,dt,omega=5.8)
                elif kind=='tilt':
                    target=-math.sin(math.pi*min(.5,u*2.3))*math.sin(math.pi*min(.5,(1-u)*2.3))*.88
                    self._step_spring(target,dt,omega=5.6)
                return animation.idle_image(strip_slot(self.tile,self.strip,self.pos))

        # No active gesture: settle smoothly back to the attentive speaker look on 'yaw'.
        if self.strip!='yaw':
            self._step_spring(0.,dt,omega=6.2)
            if abs(self.pos)<=.04:
                self.strip='yaw';self.pos=0.;self.vel=0.
            else:
                return animation.idle_image(strip_slot(self.tile,self.strip,self.pos))

        # Subtle organic breathing drift around the speaker look target on 'yaw'.
        # look_dir -1 (speaker viewer-left) -> positive yaw (+0.76); +1 (viewer-right) -> negative yaw (-0.76).
        base_yaw=-self.active_look*.76
        drift=.055*math.sin(now*.72+self.phase) if self.active_look else 0.
        self._step_spring(base_yaw+drift,dt,omega=4.8)
        if abs(self.pos)>=.035:
            return animation.idle_image(strip_slot(self.tile,'yaw',self.pos))
        return None

    def listening(self,now):
        # Ease toward a personal baseline. Switching valence passes through
        # neutral, while blinks never snap the head away from a turned pose.
        group,target=self.feeling
        dt=min(.08,max(.001,now-self.changed))
        self.changed=now
        if group!=self.group:
            if self.amount<.04:self.group=group
            else:target=0.
        self.amount+=(target-self.amount)*(1-math.exp(-dt*4.2))
        if animation.avtr:
            sample=animation.avtr.listener(now,self.tile) if not self.track else None
            response=np.zeros(3)
            if sample is not None:
                pitch,yaw,roll,left,right,eye1,_,eye2,_,gaze=sample
                response=np.clip([pitch*.85,yaw*.58+gaze*190,(left-right)*14+abs(pitch)*.027],
                                 [-3.,-2.5,-.11],[3.,2.5,.18])
            self.avtr_motion+=.25*(response-self.avtr_motion)

        # 1. Try crisp zero-blur continuous 3D motion strip first.
        motion_frame=self._choose_motion(now,dt)
        if motion_frame is not None:
            self.overlay=None
            # Defer blink naturally until passing near center so head never teleports.
            if now>=self.next_blink:
                self.next_blink=now+.35
            return motion_frame

        # 2. Centered: show personal mood & natural blink seamlessly.
        blink=0
        t=now-self.next_blink
        if 0<=t<.22:
            phase=t/.08 if t<.08 else (.22-t)/.14
            blink=round(4*math.sin(math.pi*phase/2))
        elif t>=.22:self.next_blink=now+random.uniform(2.6,6.8)
        intensity=self.amount*(1+.055*math.sin(now*1.58+self.phase))
        if animation.avtr:intensity+=self.avtr_motion[2]
        strength=min(5.,max(0.,intensity*5))
        def cached(level):
            return animation.idle_image(listener_index(self.tile,self.group,level,blink))
        low=int(strength)
        high=min(5,low+1)
        first=cached(low)
        second=cached(high)
        if blink and (first is None or second is None):
            blink=0
            first,second=cached(low),cached(high)
        self.overlay=(second,strength-low) if second is not None and strength>low else None
        if first is not None:return first
        if second is not None:return second
        return animation.idle_image(listener_index(self.tile,0,0))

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
        video_index=-1
        target=0.
        if self.track:
            frames,start=self.track
            elapsed=now-start
            index=int(elapsed*50)
            video_index=int(elapsed*animation.fps)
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
        # Fixed lens with a gentle breathing motion. Preserve the face aspect ratio.
        size=max(rect.width(),rect.height())
        size*=1.018
        shift=math.sin((now+self.phase)*1.5)*.65
        p.save()
        dy,dx=(self.avtr_motion[:2]*.35 if animation.avtr and not self.track else (0.,0.))
        p.translate(rect.center().x()-size/2+dx,rect.center().y()-size/2+shift+dy)
        p.scale(size/358,size/358)
        frame=animation.image(self.epoch,video_index) if self.track else None
        self.overlay=None
        if frame is None:frame=self.listening(now)
        self.rendered_frame=frame
        self.rendered_overlay=self.overlay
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
        self.timer=QTimer(self);self.timer.setTimerType(Qt.PreciseTimer);self.timer.timeout.connect(self.update)
        self.timer.start(max(8,int(1000/detect_refresh_rate())))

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
