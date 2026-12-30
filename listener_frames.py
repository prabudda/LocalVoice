"""Reusable neural listener poses. Blinks preserve the cheeks, brows and mouth."""
import numpy as np
from expression import POSE, STYLE, express

STRIDE=44
GROUPS=('warm','concerned','curious')
# A neutral blink plus five intensities and two blink sequences per mood.
def index(tile,group,level,blink=0):
    base=tile*STRIDE
    if not level:return base+blink
    if not blink:return base+5+group*5+level-1
    return base+20+group*8+int(level>=4)*4+blink-1

def poses():
    for levels in ((0,), (2,4,1,3,5), (2,4)):
        for tile in [11,*range(11)]:
            if levels==(0,):
                for blink in range(5):yield tile,0,0,blink
            else:
                for group in range(3):
                    for level in levels:
                        for blink in (range(1,5) if levels==(2,4) else (0,)):
                            yield tile,group,level,blink

def render(face,tile,group,level,blink):
    face.select(tile)
    delta=np.zeros((21,3),'f')
    head=np.zeros(3)
    if level:
        u=level/5
        pose=np.array(POSE[GROUPS[group]])
        if group==0:pose=pose*(1-u)+np.array(POSE['delighted'])*u
        if group==1:
            # Counter the original portrait smile without forming a speech shape.
            pose=np.array([-.98,-.96,-.32,2.6,1.35])
        express(delta,head,tile,pose*u,face.fit,.28*u if group==1 else 0.)
    return face.frame(delta,head,blink*.25)


def signature(root,data):
    # Only fictional portraits and fixed poses are cached, never session moods.
    import hashlib
    digest=hashlib.sha256()
    for path in [root/'studio.png',root/'listener_frames.py',root/'expression.py',
                 root/'neural_studio.py',data/'calibration.json']:
        if path.is_file():digest.update(path.read_bytes())
    return digest.digest()

def cache(root,data):
    path=data/'listeners.npy'
    key=signature(root,data)
    stamp=data/'listeners.key'
    try:
        if stamp.read_bytes()==key:
            frames=np.load(path,mmap_mode='r',allow_pickle=False)
            if frames.shape==(12*STRIDE,358,358,3) and frames.dtype==np.uint8:return frames
    except (OSError,ValueError,EOFError):pass
    return None

def build(root,data,face):
    tmp=data/'listeners.tmp'
    frames=np.lib.format.open_memmap(tmp,mode='w+',dtype=np.uint8,shape=(12*STRIDE,358,358,3))
    for item in poses():frames[index(*item)]=render(face,*item)
    frames.flush()
    del frames
    tmp.replace(data/'listeners.npy')
    (data/'listeners.key').write_bytes(signature(root,data))

