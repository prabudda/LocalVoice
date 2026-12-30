"""Single asynchronous renderer shared by voice chat and the active podcast camera."""
from pathlib import Path
from collections import deque, OrderedDict
import queue
import json
from expression import mood, MOODS
from listener_frames import cache as load_idle_cache
import threading
import struct
import subprocess
import sys
import numpy as np
from PySide6.QtGui import QImage, QGuiApplication

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'speech'/'studio'


def detect_refresh_rate():
    try:
        app=QGuiApplication.instance()
        screen=app.primaryScreen() if app else None
        if screen:
            hz=round(screen.refreshRate())
            if 50<=hz<=240:return min(120,hz)
    except Exception:pass
    return 60


class Envelope(np.ndarray):
    """The existing meter data plus speech for the local audio encoder."""
    pcm=None


class Animation:
    def __init__(self):
        self.epoch=0
        self.process=None
        self.state='Portrait mode'
        self.fps=60
        self.frames={}
        self._order=deque()
        self._lock=threading.Lock()
        self.jobs=queue.Queue()
        self.idle={}
        self._idle_mmap=None
        self._idle_lru=OrderedDict()
        self.mood='neutral'
        self.enabled=False
        self.avtr=None

    def idle_image(self,slot):
        img=self.idle.get(slot)
        if img is not None:return img
        if self._idle_mmap is None:return None
        img=self._idle_lru.get(slot)
        if img is not None:
            self._idle_lru.move_to_end(slot)
            return img
        arr=self._idle_mmap[slot]
        img=QImage(arr.data,358,358,358*3,QImage.Format_RGB888).copy()
        self._idle_lru[slot]=img
        if len(self._idle_lru)>240:
            self._idle_lru.popitem(last=False)
        return img

    def start(self):
        if self.enabled or not (DATA/'warping_spade.onnx').is_file():return
        self.fps=detect_refresh_rate()
        self._idle_mmap=load_idle_cache(ROOT,DATA)
        self._idle_lru.clear()
        self.enabled=True
        self.state='Loading facial animation…'
        if (DATA/'avtr1'/'enabled.json').is_file():
            try:
                from avtr_link import Sidecar
                self.avtr=Sidecar()
                self.avtr.start()
            except (ImportError,OSError,RuntimeError):self.avtr=None
        threading.Thread(target=self.reader,daemon=True,name='face-output').start()

    def reader(self):
        try:
            with (DATA/'renderer.log').open('w',encoding='utf8') as log:
                p=subprocess.Popen([str(Path(sys.executable).with_name('python.exe')),'-X','utf8',str(ROOT/'neural_studio.py'),
                    '--fps',str(self.fps),
                    *(['--skip-idle'] if self._idle_mmap is not None else []),
                    *(['--motion-ring',self.avtr.name] if self.avtr else [])],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,
                    creationflags=subprocess.CREATE_NO_WINDOW,cwd=ROOT)
                self.process=p
                ready=p.stdout.readline().strip()
                if ready not in (b'MESH',b'READY'):return
                if not self.enabled:return
                self.state=(f'Neural animation · Mesh · {self.fps} fps' if ready==b'MESH' else f'Neural animation · {self.fps} fps')
                threading.Thread(target=self.writer,args=(p,),daemon=True,name='face-input').start()
                while self.enabled:
                    header=p.stdout.read(13)
                    if len(header)!=13:break
                    epoch,index,length,tone=struct.unpack('<IIIB',header)
                    if length!=358*358*3:break
                    raw=p.stdout.read(length)
                    if len(raw)!=length:break
                    if epoch==0 or self.epoch==epoch:
                        image=QImage(raw,358,358,358*3,QImage.Format_RGB888).copy()
                        if epoch==0:self.idle[index]=image
                        else:
                            self.mood=MOODS[tone]
                            with self._lock:
                                if epoch==self.epoch:
                                    self.frames[index]=image
                                    self._order.append(index)
                                    while len(self._order)>240:
                                        old=self._order.popleft()
                                        self.frames.pop(old,None)
        except OSError:pass
        finally:
            self.close()
            self.state='Portrait mode · Check speech/studio/renderer.log'

    def writer(self,p):
        try:
            while self.enabled:
                job=self.jobs.get()
                if job is None:break
                epoch,tile,start,pcm,delivery=job
                if epoch!=self.epoch:continue
                p.stdin.write(struct.pack('<IIdII',epoch,tile,start,len(pcm),len(delivery)))
                p.stdin.write(delivery)
                p.stdin.write(pcm)
                p.stdin.flush()
        except (OSError,ValueError):pass

    def submit(self,tile,track):
        if not self.enabled:return
        self.epoch+=1
        with self._lock:
            self.frames.clear()
            self._order.clear()
        pcm=getattr(track[0],'pcm',None) if track else None
        delivery=(getattr(track[0],'delivery',None) if track else None) or ('','','')
        self.mood=mood(*delivery)
        self.jobs.put((self.epoch,tile,track[1] if track else 0.,pcm or b'',json.dumps(delivery).encode()))
        if self.avtr:self.avtr.submit(self.epoch,tile,track[1] if track else 0.,pcm)
        return self.epoch

    def status(self):
        if self.avtr and not self.avtr.closed and self.avtr.ring.data[4]:
            if self.avtr.ring.data[4]==3:return f'Neural animation · {self.fps} fps · AVTR-1'
            if self.avtr.ring.data[4]==2:return f'Neural animation · {self.fps} fps · AVTR-1 cached'
            return f'Neural animation · {self.fps} fps · AVTR-1 ready'
        return self.state

    def image(self,epoch,index):
        if not epoch or epoch!=self.epoch:return
        with self._lock:
            if not self.frames:return
            img=self.frames.get(index)
            if img is not None:return img
            # Fall back to the closest recent frame within ~250ms to prevent flicker.
            for k in range(index-1,max(-1,index-20),-1):
                img=self.frames.get(k)
                if img is not None:return img

    def close(self):
        self.enabled=False
        if self.avtr:self.avtr.close()
        self.jobs.put(None)
        if self.process and self.process.poll() is None:self.process.terminate()


animation=Animation()
