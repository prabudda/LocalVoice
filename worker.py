"""Private pipe worker. Only search mode has network access by design."""
import base64, io, json, re, sys, wave

from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent))
from panel_profiles import PEOPLE

_styles={}


def voice_style(speaker):
    cached=_styles.get(speaker)
    if cached is not None:return cached
    person=PEOPLE[speaker]
    if person.blend:
        vec=None
        for name,weight in person.blend:
            part=engine.get_voice_style(name)*weight
            vec=part if vec is None else vec+part
        style=vec.astype('float32')
    else:
        style=person.voice
    _styles[speaker]=style
    return style


def regional_phonemes(text,lang,style):
    phonemes=engine.tokenizer.phonemize(text,lang=lang)
    if style=='za':
        # General South African English vowel color over non-rhotic Commonwealth phonemes.
        phonemes=phonemes.replace('æ','ɛ').replace('əʊ','oʊ').replace('eə','ɛː')
    return phonemes


def audio(text):
    data=text if isinstance(text,dict) else dict(text=text)
    speaker=data.get('speaker',0)
    if not 0<=speaker<len(PEOPLE):speaker=0
    person=PEOPLE[speaker]
    voice=voice_style(speaker)
    speed=person.speed*data.get('pace',1.)
    text=data['text']
    text = re.sub(r'https?://\S+|[`*#]', '', text).strip() or 'See the link on screen.'
    if person.phoneme_style:
        phonemes=regional_phonemes(text,person.lang,person.phoneme_style)
        if phonemes:
            samples, rate = engine.create(phonemes, voice=voice, speed=speed, is_phonemes=True)
        else:
            samples, rate = engine.create(text, voice=voice, speed=speed, lang=person.lang)
    else:
        samples, rate = engine.create(text, voice=voice, speed=speed, lang=person.lang)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setparams((1,2,rate,0,'NONE',''))
        w.writeframes((samples.clip(-1,1)*32000).astype('<i2').tobytes())
    return base64.b64encode(buf.getvalue()).decode()

if __name__ == '__main__':
    online = '--web' in sys.argv
    if online:
        import runpy
        search = runpy.run_path("web_reader.py")["research"]
    else:
        from kokoro_onnx import Kokoro
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 6
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        session = ort.InferenceSession('speech/kokoro-v1.0.int8.onnx', opts)
        engine = Kokoro.from_session(session, 'speech/voices-v1.0.bin')
        audio("Hi.")
    for line in sys.stdin:
        try:
            value = json.loads(line)
            result=search(value) if online else audio(value)
        except Exception as e:
            result="ERROR "+str(e)
        try:
            print(json.dumps(result),flush=True)
        except OSError:
            # A parent can close the pipe while a prefetched clip is rendering.
            sys.stdout=None
            break
