"""Private local animation worker. No network or file writes during playback."""
import os
import sys
from pathlib import Path
import json
import math
import time
import threading
import struct
import queue

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'speech'/'studio'
sys.path.insert(0,str(DATA/'runtime'))
sys.path.append(str(ROOT))
import numpy as np
from face_fit import load_profiles
from expression import express, plan, STYLE, POSE
import onnxruntime as ort


def gpu():
    # Reuse an existing CUDA 13 runtime or a local install. Never change system PATH.
    folders=[DATA/'runtime'/'torch'/'lib',
             Path.home()/'Documents'/'LocalVoiceAgent'/'.venv'/'Lib'/'site-packages'/'torch'/'lib']
    folders+=list((DATA/'runtime'/'nvidia').glob('*/bin*'))
    if os.getenv('LOCALVOICE_CUDA_BIN'):
        folders.append(Path(os.environ['LOCALVOICE_CUDA_BIN']).resolve())
    global dll_handles
    dll_handles=[]
    for path in folders:
        if path.is_dir():
            os.environ['PATH']=str(path)+os.pathsep+os.environ['PATH']
            dll_handles.append(os.add_dll_directory(str(path)))
    if 'CUDAExecutionProvider' not in ort.get_available_providers():
        raise RuntimeError('GPU runtime unavailable')


def model(name,device=True):
    opt=ort.SessionOptions()
    opt.intra_op_num_threads=3
    opt.log_severity_level=3
    opt.add_session_config_entry('session.intra_op.allow_spinning','0')
    providers=['CPUExecutionProvider']
    if device:
        cuda_opts=dict(cudnn_conv_algo_search='HEURISTIC',prefer_nhwc='1' if name=='camera16' else '0')
        if name=='camera16':
            cuda_opts['enable_cuda_graph']='1'
        providers.insert(0,('CUDAExecutionProvider',cuda_opts))
    net=ort.InferenceSession(str(DATA/(name+'.onnx')),opt,providers=providers)
    if device and net.get_providers()[0]!='CUDAExecutionProvider':
        raise RuntimeError('Could not start CUDA for '+name)
    return net


def predict(net,*args):
    return net.run(None,{inp.name:np.ascontiguousarray(value) for inp,value in zip(net.get_inputs(),args)})


def rotation(pitch,yaw,roll):
    p,y,r=np.radians([pitch,yaw,roll])
    a,b,c=np.cos([p,y,r])
    x,u,z=np.sin([p,y,r])
    return np.array([[c*b,c*u*x-z*a,c*u*a+z*x],[z*b,z*u*x+c*a,z*u*a-c*x],
                     [-u,b*x,b*a]],np.float32).T


def degrees(logits):
    weights=np.exp(logits-logits.max())
    return (weights.ravel()@np.arange(66))/weights.sum()*3-97.5


class SpeechMotion:
    def __init__(self):
        self.encoder=model('audio_encoder')
        self.denoise=model('motion_generator')
        params=json.loads((DATA/'joyvasa.json').read_text())['initialState']
        self.start=[np.array(params[k],'f').reshape(1,10,-1) for k in ('startMotionFeat','startAudioFeat')]
        self.null=np.array(params['nullAudioFeat'],'f').reshape(1,1,-1)
        self.stats={k:np.array(v,'f') for k,v in json.loads((DATA/'joyvasa-template.json').read_text()).items()}
        self.alpha=np.cos(((np.arange(51)/50+.008)/1.008)*math.pi/2)**2
        self.alpha/=self.alpha[0]

    def window(self,samples,context,rng):
        features=predict(self.encoder,samples[None,:])[0].reshape(1,100,256)
        audio=np.concatenate([np.broadcast_to(self.null,features.shape),features])
        previous=[np.repeat(v,2,axis=0) for v in context]
        state=rng.standard_normal((1,100,73),dtype=np.float32)
        # Deterministic implicit diffusion sampling, with conditional audio guidance.
        steps=[50,46,40,34,28,22,16,11,7,4,2,1,0]
        for t,nxt in zip(steps,steps[1:]):
            target=predict(self.denoise,np.repeat(state,2,axis=0),audio,*previous,np.array([t,t],np.int64))[0][:,-100:]
            clean=target[:1]+2.25*(target[1:]-target[:1])
            coeff=math.sqrt((1-self.alpha[nxt])/(1-self.alpha[t]))
            state=(coeff*state+(math.sqrt(self.alpha[nxt])-coeff*math.sqrt(self.alpha[t]))*clean).astype('f')
        return state[0],features

    def sequence(self,pcm):
        # Four-second windows, 25 fps. Overlap for coarticulation across boundaries.
        rng=np.random.default_rng()
        context=self.start
        frames=math.ceil(len(pcm)/640)
        padded=np.pad(pcm,(0,64000))
        last=None
        for offset in range(0,frames,90):
            x,features=self.window(padded[offset*640:offset*640+64000],context,rng)
            context=[x[None,80:90],features[:,80:90]]
            if last is not None:
                a=np.linspace(0,1,10,dtype='f')[:,None]
                x[:10]=last*(1-a)+x[:10]*a
            last=x[90:].copy()
            yield offset,x[:min(90,frames-offset)]

    def pose(self,vector):
        stats=self.stats
        exp=(vector[:63]*stats['std_exp']+stats['mean_exp']).reshape(21,3)
        angles=np.array([stats['min_'+k][0]+vector[67+i]*(stats['max_'+k][0]-stats['min_'+k][0])
                         for i,k in enumerate(('pitch','yaw','roll'))])
        return exp,angles


class Portrait:
    def __init__(self):
        import cv2
        self.cv=cv2
        cv2.setNumThreads(1)
        self.photo=cv2.cvtColor(cv2.imread(str(ROOT/'studio.png')),cv2.COLOR_BGR2RGB)
        self.features=model('appearance_feature_extractor')
        self.motion=model('motion_extractor')
        self.stitch=model('stitching',False)
        self.eyes=model('stitching_eye',False)
        self.fast=(DATA/'camera16.onnx').exists()
        self.render=model('camera16' if self.fast else 'warping_spade')
        self.io=self.render.io_binding()
        self.inputs=[]
        for spec in self.render.get_inputs():
            buffer=ort.OrtValue.ortvalue_from_numpy(np.zeros(spec.shape,'f'),'cuda',0)
            self.inputs.append(buffer)
            self.io.bind_ortvalue_input(spec.name,buffer)
        spec=self.render.get_outputs()[0]
        self.output=ort.OrtValue.ortvalue_from_shape_and_type(spec.shape,np.uint8 if self.fast else np.float32,'cuda',0)
        self.io.bind_ortvalue_output(spec.name,self.output)
        self.tile=None
        self.profiles=load_profiles(ROOT)
        self.masks={}
        self.yy,self.xx=np.mgrid[:358,:358]

    def select(self,tile):
        if self.tile==tile:return
        cv=self.cv
        y,x=divmod(tile,4)
        self.base=self.photo[362*y+2:362*y+360,362*x+2:362*x+360]
        image=cv.resize(self.base,(256,256),interpolation=cv.INTER_AREA)
        tensor=image.transpose(2,0,1)[None].astype('f')/255
        pitch,yaw,roll,t,exp,scale,kp=predict(self.motion,tensor)
        self.kp=kp.reshape(1,21,3)
        self.exp=exp.reshape(1,21,3)
        self.scale=scale.item()
        self.angles=np.array(list(map(degrees,(pitch,yaw,roll))))
        self.t=t.reshape(1,1,3).copy()
        self.t[:,:,2]=0
        self.source=self.transform(self.exp,self.angles)
        self.inputs[0].update_inplace(predict(self.features,tensor)[0])
        self.inputs[2].update_inplace(np.ascontiguousarray(self.source))
        self.fit=self.profiles.get(tile)
        eyes=self.fit.eyes if self.fit else (.33,.33)
        eye_input=np.concatenate([self.source.ravel(),[*eyes,.01]]).astype('f')
        self.blink=predict(self.eyes,eye_input[None])[0].reshape(1,21,3)
        if tile not in self.masks:
            cx,cy=self.fit.center if self.fit else (185,167)
            rx,ry=self.fit.radius if self.fit else (135,160)
            radius=((self.xx-cx)/rx)**2+((self.yy-cy)/ry)**2
            mask=np.clip((1.06-radius)*3.2,0,1).astype('f')
            self.masks[tile]=(mask,1-mask)
        self.weights=self.masks[tile]
        self.tile=tile

    def transform(self,exp,angles):
        return self.scale*(self.kp@rotation(*angles)+exp)+self.t

    def frame(self,expression,angles,blink=0.):
        target=self.transform(self.exp+expression,self.angles+angles)
        joined=np.concatenate([self.source.ravel(),target.ravel()])
        residual=predict(self.stitch,joined[None])[0]
        target+=residual[:,:63].reshape(1,21,3)
        target[:,:,:2]+=residual[:,None,63:]
        target+=self.blink*blink
        self.inputs[1].update_inplace(np.ascontiguousarray(target))
        self.render.run_with_iobinding(self.io)
        pixels=self.output.numpy()
        if self.fast:face=pixels[0]
        else:
            pixels=np.clip(pixels[0].transpose(1,2,0)*255,0,255).astype(np.uint8)
            face=self.cv.resize(pixels,(358,358),interpolation=self.cv.INTER_AREA)
        return self.cv.blendLinear(face,self.base,*self.weights)


class Actor:
    def __init__(self):
        self.face=Portrait()
        self.speech=SpeechMotion()
        self.avtr=None
        if '--motion-ring' in sys.argv:
            from avtr_link import Ring
            self.avtr=Ring(sys.argv[sys.argv.index('--motion-ring')+1])

    def animate(self,tile,pcm,active,delivery=()):
        performance={}
        targets,beats,blinks=plan(pcm,*delivery,performance=performance)
        self.tones=performance['tones']
        self.face.select(tile)
        baseline=None
        # Reference the first few silent frames of this recording. Keep the
        # source person's own expression, while transferring the speech delta.
        for offset,vectors in self.speech.sequence(pcm):
            if not active():return
            if baseline is None:
                baseline=self.speech.pose(vectors[:3].mean(0))
            for j,vector in enumerate(vectors):
                if not active():return
                idx=offset+j
                exp,angles=self.speech.pose(vector)
                delta=(exp-baseline[0])*.70
                # Diffusion sometimes starts mid-blink. Bound the resulting
                # eye/brow drift before applying intentional cues and blinks.
                upper=[1,2,11,13,15,16]
                delta[upper,:2]=.0032*np.tanh(delta[upper,:2]/.0055)
                lips=[6,12,14,17,19,20]
                # Mouth shape is absolute. The first diffusion frame can be
                # an open vowel even in leading silence, not a rest reference.
                center=idx*640
                loud=np.sqrt(np.mean(pcm[max(0,center-850):center+850]**2))
                speech=min(1.,loud/.015)
                delta[lips]=(exp[lips]-self.face.exp[0,lips])*(.18+.74*speech)
                t=idx/25
                ease=min(1.,t*7,max(0.,(len(pcm)/16000-t)*6))
                head=np.clip((angles-baseline[1])*.78,-6.5,6.5)
                # The blinks use the learned eyelid retargeting model.
                head+=beats[idx]*STYLE[tile][2]
                express(delta,head,tile,targets[idx],self.face.fit,
                        performance['gaze'][idx],performance.get('v_gaze',np.zeros(1))[idx] if 'v_gaze' in performance else 0.)
                if self.avtr is not None:
                    sample=self.avtr.read(self.epoch,idx)
                    if sample is not None:
                        from avtr_link import apply_motion
                        apply_motion(delta,head,sample)
                head=np.clip(head,[-8.5,-13.5,-7.5],[8.5,13.5,7.5])
                blink=blinks[idx]
                yield idx,delta*ease,head*ease,blink*ease


def serve():
    gpu()
    actor=Actor()
    # Warm up the kernels before the first spoken turn.
    actor.face.select(0)
    actor.face.frame(np.zeros((21,3),'f'),np.zeros(3))
    next(actor.speech.sequence(np.zeros(6400,'f')))
    jobs=queue.Queue()
    latest=[0]
    def receive():
        stream=sys.stdin.buffer
        while True:
            head=stream.read(24)
            if len(head)!=24:break
            epoch,tile,start,size,length=struct.unpack('<IIdII',head)
            delivery=json.loads(stream.read(length))
            raw=stream.read(size)
            if len(raw)!=size:break
            latest[0]=epoch
            if size:jobs.put((epoch,tile,start,np.frombuffer(raw,'<f4'),delivery))
        latest[0]=-1
        jobs.put(None)
    threading.Thread(target=receive,daemon=True).start()
    output=sys.stdout.buffer
    output.write(b'MESH\n' if actor.face.profiles else b'READY\n')
    output.flush()
    import listener_frames as listen
    skip_idle='--skip-idle' in sys.argv
    idle=iter(()) if skip_idle else listen.poses()
    cached=None if skip_idle else listen.cache(ROOT,DATA)
    out_fps=75
    if '--fps' in sys.argv:
        try:out_fps=max(50,min(120,int(sys.argv[sys.argv.index('--fps')+1])))
        except (ValueError,IndexError):pass
    def send(epoch,index,frame):
        raw=frame.tobytes()
        tone=int(actor.tones[min(len(actor.tones)-1,int(index*25/out_fps))]) if epoch else 0
        output.write(struct.pack('<IIIB',epoch,index,len(raw),tone))
        output.write(raw)
        output.flush()
    from motion_frames import Smooth
    smooth=Smooth(out_fps)
    pending=queue.Queue(maxsize=4)
    def present():
        while True:
            args=pending.get()
            if args is None:return
            try:
                if args[0]():smooth.emit(send,*args)
            finally:pending.task_done()
    threading.Thread(target=present,daemon=True).start()
    render_time=.040
    while True:
        if jobs.empty():
            pending.join()
            item=next(idle,None)
            if item:
                slot=listen.index(*item)
                send(0,slot,cached[slot] if cached is not None else listen.render(actor.face,*item))
                continue
        job=jobs.get()
        if job is None:break
        epoch,tile,start,pcm,delivery=job
        actor.epoch=epoch
        active=lambda epoch=epoch:latest[0]==epoch
        if not active():continue
        pending.join()  # Finish the prior timeline before switching its delivery cues.
        last_key_time=-1.
        for index,exp,angles,blink in actor.animate(tile,pcm,active,delivery):
            t_frame=index/25
            due=start+t_frame
            # Pace GPU keyframes smoothly to match real hardware speed so we never stutter or drop bursts.
            min_step=max(.04,render_time*1.08)
            if last_key_time>=0 and (t_frame-last_key_time)<min_step-.002:
                continue
            lead=min(.085,.005+index*.008) if index<10 else .085
            if due<time.monotonic()+lead:continue
            wait=due-time.monotonic()-.28
            if wait>0:time.sleep(wait)
            if not active():break
            t0=time.perf_counter()
            frame=actor.face.frame(exp,angles,blink)
            render_time=render_time*.8+(time.perf_counter()-t0)*.2
            last_key_time=t_frame
            pending.put((active,epoch,start,index,frame))


if __name__=='__main__':
    if '--cache-listeners' in sys.argv:
        import listener_frames as listen
        gpu()
        listen.build(ROOT,DATA,Portrait())
    else:serve()

