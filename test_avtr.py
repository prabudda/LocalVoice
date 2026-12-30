"""Contract tests without gated weights. Run --driver in the local PyTorch environment."""
import os
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent))
import numpy as np
from avtr_link import Ring,Sidecar,COUNT,apply_motion

def bridge_test():
    link=Sidecar()
    peer=Ring(link.name)
    import subprocess
    subprocess.run([sys.executable,'-c',
        "import sys,os;sys.path.append(os.getcwd());from avtr_link import Ring;"
        "Ring(sys.argv[1]).publish(7,2,[.25]*20)",link.name],
        check=True,cwd=Path(__file__).resolve().parent)
    assert link.ring.read(7,2)==[.25]*20
    values=np.arange(20,dtype=np.float32)*.001
    link.submit(9,0,1.,b'pcm')
    peer.publish(9,3,values)
    assert peer.read(9,2) is None and peer.read(8,3) is None
    np.testing.assert_allclose(link.listener(1.21,0),values[10:])
    delta=np.zeros((21,3),'f')
    head=np.zeros(3)
    apply_motion(delta,head,link.ring.read(9,3))
    assert np.any(delta[11]) and not np.any(delta[[14,17,19,20]])
    peer.publish(9,3+COUNT,values)
    assert link.ring.read(9,3) is None
    link.submit(10,1,3.,b'pcm')
    assert link.listener(3.21,0) is None
    link.close()
    print('Passed Windows motion sharing, late-frame fallback, cancellation and lip isolation.')

def driver_test():
    from unittest.mock import patch
    from avtr_worker import Driver
    import torch
    import onnxruntime as ort
    class Model:
        def eval(self):return self
        offset_so3=torch.zeros(3)
        scale_so3=torch.ones(3)
        offset_exp=offset_kp=torch.zeros(21,3)
        scale_exp=scale_kp=torch.ones(21,3)
        motion_scale=torch.ones(42)
        motion_offset=torch.zeros(42)
        lipsync_coords=torch.arange(39)
        def encode_conditions(self,past_cond,audio_cond,kp_cond,past_times):
            assert past_cond.shape==(1,75,42) and kp_cond.shape==(1,1,129)
            assert past_times.shape==(1,15,1) and audio_cond.shape==(1,85,2048)
            return kp_cond,past_cond,None,audio_cond[:,:,:1024],audio_cond[:,:,1024:]
        def __call__(self,**args):
            assert args['x'].shape==(1,5,42) and args['t'].shape==(1,1)
            assert args['kp_weights'].shape==(512,)
            seen.append(float(args['audio_self'].sum())>0)
            return torch.zeros_like(args['x'])
    class Encoder:
        name='input_values'
        def get_inputs(self):return [self]
        def run(self,names,feed):
            assert feed[self.name].shape==(2,8400)
            result=np.zeros((2,26,1024),'f')
            result[0]=1
            return [result]
    original=ort.InferenceSession
    def session(path,*args,**kw):
        if 'hubert' in path:return Encoder()
        return original(path,*args,**kw)
    seen=[]
    with patch.object(torch.jit,'load',return_value=Model()),patch.object(ort,'InferenceSession',session):
        driver=Driver()
        assert len(driver.faces)==12
        result=list(driver.chunks(np.zeros(9600,'f'),3,6))
        assert len(result)==3 and all(x.shape==(5,20) for x in result)
        assert seen==([True]*4+[False]*4)*3
    print('Passed 12 real portrait inputs and paired channel routing with stand-in model interfaces.')

def cache_test():
    from avtr_cache import Cached,rhythm
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'motion.npy'
        values=np.zeros((12,60,21),'f')
        values[:6,:,0]=rhythm(np.full(640,.18,'f'))[0]
        values[:6,:,1]=1.
        values[6:,:,11]=1.
        np.save(path,values)
        matcher=Cached(path)
        pcm=np.repeat(np.array([.18,0,.18],'f'),40*640)
        track=np.vstack(list(matcher.chunks(pcm,1,6)))
        assert track.shape==(120,20)
        assert track[0,0]==1 and track[50,10]==1 and track[90,0]==1
        assert np.max(np.abs(np.diff(track[:,0])))<.2
        assert len(list(matcher.chunks(pcm[:1],0,1)))==1
        values[0,0,0]=np.nan
        np.save(path,values)
        try:Cached(path)
        except ValueError:pass
        else:raise AssertionError('invalid cache accepted')
    print('Motion matching, blended transitions, short clips and corrupted cache passed.')

if __name__=='__main__':
    cache_test()
    bridge_test()
    if '--driver' in sys.argv:driver_test()

