"""Offline Sinhala speech worker, using the embedded Python and ONNX Runtime."""
import base64
import io
import json
from pathlib import Path
import re
import sys
import wave

import numpy as np
import onnxruntime as ort

sys.path.append(str(Path(__file__).resolve().parent))
from panel_profiles import PEOPLE

ROOT = Path('speech/si')
opts = ort.SessionOptions()
opts.intra_op_num_threads = 5
opts.add_session_config_entry('session.intra_op.allow_spinning', '0')


def load(name):
    return ort.InferenceSession(str(ROOT / (name+'.onnx')), opts, providers=['CPUExecutionProvider'])


class Speaker:
    def __init__(self,male=False):
        from kokoro_onnx.tokenizer import Tokenizer
        name = 'model' if male else 'si_LK-sinhala-medium'
        cfg = json.loads((ROOT / (name+'.onnx.json')).read_text(encoding='utf8'))
        self.ids = cfg['phoneme_id_map']
        self.rate = cfg['audio']['sample_rate']
        self.tokenizer = Tokenizer(vocab=self.ids)
        self.model = load(name)

    def speak(self, text, pitch=1., pace=1.):
        text = re.sub(r'https?://\S+|[`*#]|\[\d+\]', '', text).strip() or 'තිරය බලන්න.'
        phones = self.tokenizer.phonemize(text,lang='si')
        tokens = self.ids['^'][:]
        for phone in phones:
            tokens.extend(self.ids[phone])
            tokens.extend(self.ids['_'])
        tokens.extend(self.ids['$'])
        inputs = {'input': np.array([tokens],np.int64),
                  'input_lengths':np.array([len(tokens)],np.int64),
                  'scales':np.array([0.55,(1.0 if self.rate==16000 else 1.12)*pitch/pace,0.65],np.float32)}
        samples = self.model.run(None,inputs)[0].reshape(-1)
        # Match LocalVoice's shared 24 kHz mono playback queue.
        x = np.interp(np.arange(0,len(samples),self.rate*pitch/24000),np.arange(len(samples)),samples)
        buf = io.BytesIO()
        with wave.open(buf,'wb') as w:
            w.setparams((1,2,24000,0,'NONE',''))
            w.writeframes((x.clip(-1,1)*32000).astype('<i2').tobytes())
        return base64.b64encode(buf.getvalue()).decode()


def filters():
    # Slaney mel scale, 80 bands spanning zero to 8 kHz.
    m = np.linspace(0,15+np.log(8)*27/np.log(6.4),82)
    hz = np.where(m<15,m*200/3,1000*np.exp((m-15)*np.log(6.4)/27))
    d = np.diff(hz)
    ramps = hz[:,None]-np.arange(201)*40
    bank = np.maximum(0,np.minimum(-ramps[:-2]/d[:-1,None],ramps[2:]/d[1:,None]))
    return (bank*2/(hz[2:]-hz[:-2])[:,None]).astype('f')


def features(pcm):
    audio = np.frombuffer(pcm,dtype='<i2').astype('f')[:480000]/32768
    padded = np.pad(np.pad(audio,(0,480000-len(audio))),200,mode='reflect')
    frames = np.lib.stride_tricks.sliding_window_view(padded,400)[:-1:160]
    power = abs(np.fft.rfft(frames*np.hanning(401)[:-1].astype('f')))**2
    log = np.log10(np.maximum(filters()@power.T,1e-10))
    return ((np.maximum(log,log.max()-8)+4)/4)[None].astype('f')


class Listener:
    def __init__(self):
        self.encoder=load('encoder_model_quantized')
        self.first=load('decoder_model_quantized')
        self.step=load('decoder_with_past_model_quantized')
        vocab=json.loads((ROOT/'tokenizer.json').read_text(encoding='utf8'))['model']['vocab']
        # Invert Whisper's byte-level BPE without a tokenizer runtime.
        direct=list(range(33,127))+list(range(161,173))+list(range(174,256))
        table={chr(i):i for i in direct}
        table.update({chr(256+i):b for i,b in enumerate(sorted(set(range(256))-set(direct)))})
        self.words={i:bytes(table[c] for c in word) for word,i in vocab.items() if i<50257}

    def listen(self, pcm):
        hidden=self.encoder.run(None,{'input_features':features(pcm)})[0]
        values={'encoder_hidden_states':hidden}
        model=self.first
        ids=[50258,50322,50359,50363] # start, Sinhala, transcribe, no timestamps
        generated=[]
        for _ in range(420):
            values['input_ids']=np.array([ids],np.int64)
            outputs=model.run(None,{x.name:values[x.name] for x in model.get_inputs()})
            token=int(outputs[0][0,-1,:50258].argmax())
            if token==50257:break
            generated.append(token)
            if len(generated)>=24 and generated[-8:]==generated[-16:-8]==generated[-24:-16]:
                generated=generated[:-16]
                break
            for info,out in zip(model.get_outputs()[1:],outputs[1:]):
                values[info.name.replace('present.','past_key_values.')]=out
            model=self.step
            ids=[token]
        return b''.join(self.words[i] for i in generated).decode('utf8','ignore').strip()


if __name__=='__main__':
    speakers={}
    listener=None
    for line in sys.stdin:
        try:
            msg=json.loads(line)
            if isinstance(msg,str) and msg.startswith('PCM:'):
                if listener is None: listener=Listener()
                result=listener.listen(base64.b64decode(msg[4:])) or '[silence]'
            else:
                data=msg if isinstance(msg,dict) else dict(text=msg)
                person=PEOPLE[data.get('speaker',0)]
                if person.male not in speakers:speakers[person.male]=Speaker(person.male)
                result=speakers[person.male].speak(data['text'],person.pitch,data.get('pace',1.))
            print(json.dumps(result),flush=True)
        except Exception as err:
            print(json.dumps("ERROR "+str(err)),flush=True)
