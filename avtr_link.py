"""Optional Windows motion sidecar. No sockets, model downloads or frame waits."""
from pathlib import Path
import mmap
import queue
import struct
import subprocess
import threading
import time
import uuid
import numpy as np

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'speech'/'studio'/'avtr1'
HEADER=struct.Struct('<IIIdI')
# 2 roles x (pitch, yaw, roll, 6 paired vertical expression offsets, gaze)
ENTRY=struct.Struct('<II20f')
COUNT=256
SIZE=8+COUNT*ENTRY.size

class Ring:
    def __init__(self,name):
        self.data=mmap.mmap(-1,SIZE,tagname=name)
    def publish(self,epoch,index,values):
        pos=8+index%COUNT*ENTRY.size
        # Invalidate first. Consumers reject overwritten and incomplete entries.
        ENTRY.pack_into(self.data,pos,0,index,*values)
        struct.pack_into('<I',self.data,pos,epoch)
    def read(self,epoch,index):
        if not epoch or index<0:return
        pos=8+index%COUNT*ENTRY.size
        tag,n,*values=ENTRY.unpack_from(self.data,pos)
        if tag==epoch and n==index and struct.unpack_from('<I',self.data,pos)[0]==tag:
            return values

def apply_motion(delta,head,v):
    # Leave lips and learned blink closure to the existing renderer.
    head[:]=head*.72+np.clip(v[:3],-5.,5.)*.28
    delta[[1,2,11,13,15,16],1]+=np.clip(v[3:9],-.006,.006)*.42
    delta[[11,15],0]+=max(-.003,min(.003,v[9]))*.4

class Sidecar:
    def __init__(self):
        self.name='LocalVoice_'+uuid.uuid4().hex
        self.ring=Ring(self.name)
        self.queue=queue.Queue()
        self.epoch=0
        self.origin=0.
        self.last=None
        self.personal=None
        self.process=None
        self.closed=False

    def start(self):
        threading.Thread(target=self.run,daemon=True,name='avtr-input').start()

    def run(self):
        try:
            import json
            config=json.loads((DATA/'enabled.json').read_text())
            interpreter=config['python']
            if config.get('prior'):
                import hashlib
                from avtr_cache import Cached
                path=DATA/'paired.npy'
                if hashlib.sha256(path.read_bytes()).hexdigest()!=config['cache']:return
                self.personal=Cached(path).moves[:,:,0:10]
            with (DATA/'worker.log').open('w') as log:
                child=subprocess.Popen([interpreter,'-X','utf8',str(ROOT/'avtr_worker.py'),self.name],
                    stdin=subprocess.PIPE,stdout=log,stderr=log,cwd=ROOT,
                    creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                self.process=child
                while not self.closed and child.poll() is None:
                    try:item=self.queue.get(timeout=.5)
                    except queue.Empty:continue
                    if item is None:break
                    epoch,tile,peer,start,pcm=item
                    if epoch!=self.epoch:continue
                    child.stdin.write(HEADER.pack(epoch,tile,peer,start,len(pcm)))
                    child.stdin.write(pcm)
                    child.stdin.flush()
        except (OSError,KeyError,ValueError):pass
        finally:self.close()

    def submit(self,epoch,tile,start,pcm):
        self.epoch=epoch
        self.origin=start
        struct.pack_into('<I',self.ring.data,0,epoch)
        if pcm and not self.closed:
            peer=self.last if self.last is not None and self.last!=tile else (tile+1)%10
            self.queue.put((epoch,tile,peer,start,pcm))
            self.last=tile

    def listener(self,now,tile):
        if self.closed or not self.origin:return
        # Stagger reactions slightly across the panel; emotional state remains private.
        i=int((now-self.origin)*25)-2-(tile*7%6)
        v=self.ring.read(self.epoch,i)
        if v is None:return
        if self.personal is None:return v[10:]
        # Mix the common beat with a portrait-specific motion path. Reverse
        # smoothly at the ends to avoid any jump across a loop boundary.
        phase=(i*(1.+(tile%5-2)*.059)+tile*17+self.epoch*11)%118
        pos=59-abs(59-phase)
        n=int(pos)
        track=self.personal[tile]
        own=track[n]+(pos-n)*(track[min(n+1,59)]-track[n])
        return own*.68+np.asarray(v[10:])*.32

    def close(self):
        self.closed=True
        self.queue.put(None)
        if self.process and self.process.poll() is None:self.process.terminate()

