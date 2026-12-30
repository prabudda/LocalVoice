"""Experimental CPU-only AVTR-1 motion inference for the LocalVoice Windows renderer.

Model interface: https://github.com/avaturn-live/avtr-1 (eb1e5a89).
No proprietary checkpoint, TensorRT plugin or upstream rendering code is bundled.
"""
import os
import sys
from pathlib import Path
import time
import hashlib
import json
import struct
os.environ['CUDA_VISIBLE_DEVICES']=''
sys.path.append(str(Path(__file__).resolve().parent))
from avtr_link import DATA,ROOT,Ring,HEADER
import numpy as np

WEIGHTS={'avtr1.scripted.pt':612501988,'hubert-lbs-avtr1.onnx':1262266208}

DIGESTS={'avtr1.scripted.pt':'c345fb1e84eabee3c247533b74e020f918eeec86febe5928fe16f8935572aed3',
         'hubert-lbs-avtr1.onnx':'c6c44581d52a4b67a535a48f2df8db014179c29ec915a6d429a497780c2b968d'}

def import_downloads():
    # Only the explicit setup command can copy user-supplied weights.
    import shutil
    DATA.mkdir(parents=True,exist_ok=True)
    for name,size in WEIGHTS.items():
        dest=DATA/name
        if dest.exists():continue
        src=Path.home()/'Downloads'/name
        if src.is_file() and src.stat().st_size==size:
            tmp=dest.with_suffix('.importing')
            shutil.copyfile(src,tmp)
            tmp.replace(dest)

def fingerprints(prior=False):
    hashes={}
    for name,size in WEIGHTS.items():
        if prior and name.endswith(".onnx"):continue
        path=DATA/name
        if not path.is_file() or path.stat().st_size!=size:
            raise SystemExit(f'Missing or incomplete official model: {path}')
        with path.open('rb') as fp:hashes[name]=hashlib.file_digest(fp,'sha256').hexdigest()
        if hashes[name]!=DIGESTS[name]:raise SystemExit(f'Official SHA-256 mismatch: {path}')
    return hashes

class Driver:
    def __init__(self,prior=False):
        import torch
        import onnxruntime as ort
        sys.path.insert(0,str(DATA.parent/'runtime'))
        import cv2
        from neural_studio import rotation,degrees
        torch.set_num_threads(2)
        torch.set_num_interop_threads(1)
        torch.set_grad_enabled(False)
        cv2.setNumThreads(1)
        self.t=torch
        self.model=torch.jit.load(str(DATA/'avtr1.scripted.pt'),map_location='cpu').eval()
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=2
        opts.add_session_config_entry('session.intra_op.allow_spinning','0')
        def session(file):
            return ort.InferenceSession(str(file),opts,providers=['CPUExecutionProvider'])
        self.hubert=None if prior else session(DATA/'hubert-lbs-avtr1.onnx')
        self.faces=[]
        photo=cv2.cvtColor(cv2.imread(str(ROOT/'studio.png')),cv2.COLOR_BGR2RGB)
        extract=session(DATA.parent/'motion_extractor.onnx')
        for tile in range(12):
            y,x=divmod(tile,4)
            crop=photo[362*y+2:362*y+360,362*x+2:362*x+360]
            rgb=cv2.resize(crop,(256,256),interpolation=cv2.INTER_AREA)
            raw=rgb.transpose(2,0,1)[None].astype('f')/255
            p,yaw,r,_,exp,_,kp=extract.run(None,{extract.get_inputs()[0].name:raw})
            rot=rotation(*map(degrees,(p,yaw,r)))
            self.faces.append(self.condition(kp,exp,rot,cv2.Rodrigues(rot)[0]))
        self.guidance=[torch.full((512,),x) for x in ((0.,0.,3.) if prior else (2.,2.,3.))]
        self.times=torch.ones(1,15,1)

    def condition(self,kp,exp,rot,vec):
        m,t=self.model,self.t
        angle=(t.tensor(vec.flatten())-m.offset_so3)/m.scale_so3
        key=(t.tensor(kp.reshape(21,3))-m.offset_kp)/m.scale_kp
        expr=(t.tensor(exp.reshape(21,3)@rot.T)-m.offset_exp)/m.scale_exp
        expr=expr.flatten().clamp(-5,5)
        ident=t.cat((angle,key.flatten().clamp(-5,5),expr)).view(1,1,129)
        neutral=t.cat((angle,expr[m.lipsync_coords.long()])).view(1,1,42)
        return ident,neutral.repeat(1,75,1)

    def step(self,state,new):
        m,t=self.model,self.t
        ident,past,history,prev=state
        audio=t.cat((history,new),dim=1)
        k,c,last,a,b=m.encode_conditions(past_cond=past,audio_cond=audio,kp_cond=ident,past_times=self.times)
        noise=[]
        for _ in range(5):
            prev=t.randn(1,42) if prev is None else (2*prev+t.randn_like(prev))/(5**.5)
            prev=prev.clamp(-1.2,1.2)
            noise.append(prev)
        v=t.stack(noise,dim=1)
        for j in range(4):
            velocity=m(x=v,kp=k,past_context=c,past_last=last,audio_self=a,audio_other=b,
                       t=t.full((1,1),j*.25),self_weights=self.guidance[0],
                       other_weights=self.guidance[1],kp_weights=self.guidance[2])
            v=v+.25*velocity
        state[1]=t.cat((past[:,5:],v),1)
        state[2]=audio[:,5:80].contiguous()
        state[3]=prev
        motion=v[0]*m.motion_scale+m.motion_offset
        exp=t.zeros((5,63))
        exp[:,m.lipsync_coords.long()]=motion[:,3:]
        angles=motion[:,:3]*(-180/np.pi)
        gaze=(exp[:,33]+exp[:,45])*.5
        return t.cat((angles,exp[:,[4,7,34,40,46,49]],gaze[:,None]),1).numpy()

    def chunks(self,pcm,tile,peer):
        # One shared audio analysis; swap the self and other channels for the listener.
        states=[[*self.faces[i],self.t.zeros(1,75,2048),None] for i in (tile,peer)]
        if self.hubert is None:
            # Audio guidance is masked out. Generate one independent portrait
            # trajectory per tile, then pair different portraits during setup.
            empty=self.t.zeros(1,10,2048)
            for _ in range(0,len(pcm),3200):
                yield self.step(states[0],empty)
            return
        padded=np.pad(pcm,(1920,6480))
        center=None
        for pos in range(0,len(pcm),3200):
            block=np.zeros((2,8400),dtype='f')
            block[0]=padded[pos:pos+8400]
            output=self.hubert.run(None,{self.hubert.get_inputs()[0].name:block})[0]
            f=self.t.tensor(output[:,-20:]).reshape(2,10,2,1024).mean(2)
            tracks=[self.t.cat((f[i],f[1-i]),1).unsqueeze(0) for i in (0,1)]
            raw=np.hstack([self.step(s,track) for s,track in zip(states,tracks)])
            if not np.isfinite(raw).all():raise ValueError('Nonfinite motion')
            if center is None:center=raw.mean(axis=0)
            center=.95*center+.05*raw.mean(axis=0)
            yield raw-center


def benchmark(driver):
    # Test paired motion (speaker AND listener) using a deterministic calibration signal.
    samples=np.arange(16000*5,dtype=np.float32)/16000
    pcm=(.12*np.sin(1160*samples)*np.maximum(0,np.sin(17*samples))).astype('f')
    costs=[]
    start=time.perf_counter()
    for block in driver.chunks(pcm,0,1):
        if block.shape!=(5,20):raise ValueError('Unexpected motion dimensions')
        now=time.perf_counter()
        costs.append((now-start)*1000)
        start=now
    ms=float(np.percentile(costs[5:],95))
    print(f'Local paired motion: p95 {ms:.1f} ms per 200 ms chunk',flush=True)
    return ms

def run(driver,ring):
    stream=sys.stdin.buffer
    while True:
        header=stream.read(HEADER.size)
        if len(header)!=HEADER.size:return
        epoch,tile,peer,start,size=HEADER.unpack(header)
        data=stream.read(size)
        if len(data)!=size:return
        def current():return struct.unpack_from('<I',ring.data)[0]==epoch
        if not current():continue
        pcm=np.frombuffer(data,'<f4')
        n=0
        for frames in driver.chunks(pcm,tile,peer):
            if not current():break
            for row in frames:
                if start+(n+5)/25>time.monotonic():ring.publish(epoch,n,row)
                n+=1
            # Fall back to the native renderer if motion misses repeated deadlines.
            if time.monotonic()-start>n/25+.35:
                print('Late motion dropped',flush=True)
                break
            while current() and start+n/25>time.monotonic()+1.4:time.sleep(.025)

if __name__=='__main__':
    marker=DATA/'enabled.json'
    action=sys.argv[1] if len(sys.argv)>1 else '--check'
    if action=='--disable':
        marker.unlink(missing_ok=True)
        sys.exit(0)
    if action=='--check':
        config=json.loads(marker.read_text()) if marker.exists() else {}
        if 'cache' in config and hashlib.sha256((DATA/'paired.npy').read_bytes()).hexdigest()!=config['cache']:
            raise SystemExit('Motion library changed')
        print('Verified:',list(fingerprints(config.get('prior'))),'enabled:',marker.exists(),'motion only:',bool(config.get('prior')))
        sys.exit(0)
    cache=DATA/'paired.npy'
    if action in ('--enable','--cache','--prior'):

        import_downloads()
        prior=action=='--prior'
        hashes=fingerprints(prior)
        driver=Driver(prior)
        live=benchmark(driver) if action=='--enable' else None
        config=dict(prior=prior,python=sys.executable,hashes=hashes,live_p95_ms=live)
        if live is None or live>160:
            import wave
            from avtr_cache import build,Cached
            print('Generating portrait motion' if prior else 'Building local motion library from synthesized speech',flush=True)
            clips=[np.zeros(38400,'f')] if prior else []
            for file in ([] if prior else sorted(DATA.parent.parent.glob('ack-*.wav'))):
                with wave.open(str(file)) as audio:
                    if audio.getsampwidth()!=2:continue
                    samples=np.frombuffer(audio.readframes(audio.getnframes()),'<i2').reshape(-1,audio.getnchannels()).mean(1)/32768.
                    clips.append(np.interp(np.arange(0,len(samples),audio.getframerate()/16000),np.arange(len(samples)),samples))
            if not clips:raise SystemExit('Generate local acknowledgement voices before setup.')
            build(driver,np.concatenate(clips).astype('f'),cache,prior)
            config['cache']=hashlib.sha256(cache.read_bytes()).hexdigest()
            config['cache_p95_ms']=benchmark(Cached(cache))
            if config['cache_p95_ms']>160:raise SystemExit('Cache too slow')
        tmp=marker.with_suffix('.tmp')
        tmp.write_text(json.dumps(config))
        tmp.replace(marker)
        print('Enabled. Restart LocalVoice.')
    elif action.startswith('LocalVoice_'):
        config=json.loads(marker.read_text())
        if 'cache' in config:
            from avtr_cache import Cached
            if hashlib.sha256(cache.read_bytes()).hexdigest()!=config['cache']:raise SystemExit('Motion library changed')
            driver=Cached(cache)
        else:
            if fingerprints()!=config['hashes']:raise SystemExit('Model files changed')
            driver=Driver()
        for _ in driver.chunks(np.zeros(16000,'f'),0,1):pass
        ring=Ring(action)
        struct.pack_into('<I',ring.data,4,3 if config.get('prior') else 2 if 'cache' in config else 1)
        print('AVTR-1 motion only ready' if config.get('prior') else 'AVTR-1 paired motion ready',flush=True)
        run(driver,ring)
    else:raise SystemExit('Use --check, --enable or --disable')

