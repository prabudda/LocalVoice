"""Reusable neural listener poses: expressions, blinks and dense zero-blur 3D motion strips."""
import numpy as np
from expression import POSE, STYLE, express

BASE_STRIDE=44
# Five continuous 3D motion strips per avatar, all passing through exact 0-deg neutral.
# Spec: name -> (offset_in_motion_block, count, center_index, key_count, signed_range)
STRIPS={
    'yaw':     ( 0, 25, 12, 9, True),   # -12..+12 deg yaw (viewer-right..viewer-left), 1.0 deg/frame
    'skeptic': (25, 19,  9, 7, True),   # -9.6..+9.6 deg skeptical head shake, 1.06 deg/frame
    'pitch':   (44, 17,  8, 5, True),   # curious lift (-1) .. neutral (0) .. 3D nod down (+1)
    'think_l': (61, 13,  0, 4, False),  # 0..1 thoughtful glance up & viewer-left
    'think_r': (74, 13,  0, 4, False),  # 0..1 thoughtful glance up & viewer-right
}
MOTION_COUNT=sum(spec[1] for spec in STRIPS.values())
STRIDE=BASE_STRIDE+MOTION_COUNT
GROUPS=('warm','concerned','curious')


def index(tile,group,level,blink=0):
    base=tile*STRIDE
    if group==3:return base+BASE_STRIDE+level
    if not level:return base+blink
    if not blink:return base+5+group*5+level-1
    return base+20+group*8+int(level>=4)*4+blink-1


def strip_slot(tile,name,pos):
    """Map continuous strip position (-1..1 for signed strips, 0..1 for unsigned) to exact frame slot."""
    off,count,center,_,signed=STRIPS[name]
    if signed:
        u=max(-1.,min(1.,float(pos)))
        idx=round(center+u*(count-1-center))
    else:
        u=max(0.,min(1.,float(pos)))
        idx=round(u*(count-1))
    idx=max(0,min(count-1,idx))
    return index(tile,3,off+idx,0)


def _strip_params(name,u):
    """Return (pitch, yaw, roll, smile, brow, eyes, gaze, v_gaze) for normalized position u."""
    if name=='yaw':
        # u in [-1, 1]: -1 = viewer-right (-12 deg yaw, +gaze), +1 = viewer-left (+12 deg yaw, -gaze)
        a=abs(u)
        return (0.2*a, 12.0*u, -2.2*u, 0.14*a, 0.08*a, 0.0, -0.95*u, 0.0)
    if name=='skeptic':
        a=abs(u)
        return (1.2*a, 9.6*u, 1.3*u, -0.38*a, -0.46*a, -0.14*a, -0.65*u, 0.0)
    if name=='pitch':
        if u>=0:
            # Affirmative 3D nod down
            return (7.2*u, 0.0, 0.6*u, 0.24*u, 0.08*u, -0.10*u, 0.0, 0.40*u)
        a=-u
        # Curious slight chin lift & head tilt
        return (-3.6*a, 2.8*a, -4.6*a, 0.06*a, 0.48*a, 0.22*a, -0.28*a, 0.0)
    if name=='think_l':
        return (-4.6*u, 10.5*u, -2.6*u, 0.0, 0.24*u, 0.12*u, -0.95*u, -0.85*u)
    if name=='think_r':
        return (-4.6*u, -10.5*u, 2.6*u, 0.0, 0.24*u, 0.12*u, 0.95*u, -0.85*u)
    return (0.,)*8


def _render_motion_u(face,tile,name,u):
    face.select(tile)
    delta=np.zeros((21,3),'f')
    p,y,r,smile,brow,eyes,gaze,v_gaze=_strip_params(name,u)
    head=np.array([p,y,r],'f')
    express(delta,head,tile,np.array([smile,brow,eyes,0.,0.],'f'),face.fit,gaze,v_gaze)
    return face.frame(delta,head,0.)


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
    for tile in [11,*range(11)]:
        for slot in range(MOTION_COUNT):
            yield tile,3,slot,0


def render(face,tile,group,level,blink):
    face.select(tile)
    if group==3:
        for name,(off,count,center,_,signed) in STRIPS.items():
            if off<=level<off+count:
                i=level-off
                u=(i-center)/max(1,count-1-center) if signed else i/max(1,count-1)
                return _render_motion_u(face,tile,name,u)
    delta=np.zeros((21,3),'f')
    head=np.zeros(3,'f')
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
    path=data/'listeners_dense.npy'
    key=signature(root,data)
    stamp=data/'listeners_dense.key'
    try:
        if stamp.read_bytes()==key:
            frames=np.load(path,mmap_mode='r',allow_pickle=False)
            if frames.shape==(12*STRIDE,358,358,3) and frames.dtype==np.uint8:return frames
    except (OSError,ValueError,EOFError):pass
    return None


def _expand_strip(keyframes,total_count,flow,grid):
    """Expand sparse 3D keyframes into razor-sharp dense frames using optical flow."""
    import cv2
    out=[None]*total_count
    spans=len(keyframes)-1
    positions=[round(i*(total_count-1)/spans) for i in range(len(keyframes))]
    for pos,img in zip(positions,keyframes):
        out[pos]=img
    def gray(im):
        return cv2.resize(cv2.cvtColor(im,cv2.COLOR_RGB2GRAY),(179,179),interpolation=cv2.INTER_AREA)
    for i in range(spans):
        p0,p1=positions[i],positions[i+1]
        if p1-p0<=1:continue
        im0,im1=keyframes[i],keyframes[i+1]
        g0,g1=gray(im0),gray(im1)
        fwd=cv2.resize(flow.calc(g0,g1,None),(358,358))*2
        bwd=cv2.resize(flow.calc(g1,g0,None),(358,358))*2
        for k in range(p0+1,p1):
            t=(k-p0)/(p1-p0)
            left=cv2.remap(im0,grid-fwd*t,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
            right=cv2.remap(im1,grid-bwd*(1-t),None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
            out[k]=cv2.addWeighted(left,1-t,right,t,0)
    return out


def build(root,data,face):
    import cv2
    flow=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    flow.setFinestScale(1)
    grid=np.indices((358,358),dtype=np.float32)[::-1].transpose(1,2,0).copy()
    tmp=data/'listeners.tmp'
    frames=np.lib.format.open_memmap(tmp,mode='w+',dtype=np.uint8,shape=(12*STRIDE,358,358,3))
    # 1. Base mood & blink poses (slots 0..43)
    for levels in ((0,), (2,4,1,3,5), (2,4)):
        for tile in [11,*range(11)]:
            if levels==(0,):
                for blink in range(5):
                    frames[index(tile,0,0,blink)]=render(face,tile,0,0,blink)
            else:
                for group in range(3):
                    for level in levels:
                        for blink in (range(1,5) if levels==(2,4) else (0,)):
                            frames[index(tile,group,level,blink)]=render(face,tile,group,level,blink)
    # 2. Dense optical-flow-expanded 3D motion strips (slots 44..130)
    for tile in [11,*range(11)]:
        neutral=frames[index(tile,0,0,0)].copy()
        for name,(off,count,center,key_count,signed) in STRIPS.items():
            us=np.linspace(-1.,1.,key_count) if signed else np.linspace(0.,1.,key_count)
            keys=[neutral if abs(u)<1e-6 else _render_motion_u(face,tile,name,float(u)) for u in us]
            dense=_expand_strip(keys,count,flow,grid)
            for i,img in enumerate(dense):
                frames[index(tile,3,off+i,0)]=img
    frames.flush()
    del frames
    tmp.replace(data/'listeners_dense.npy')
    (data/'listeners_dense.key').write_bytes(signature(root,data))
