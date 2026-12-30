"""Generate only stock acknowledgments. No user audio or conversation input."""
from pathlib import Path
import base64,io,wave,runpy
import numpy as np

def prepare():
    c=runpy.run_path('conversation.py')
    try:
        for lang,phrases in [('en',('Hmm.','Let me think.','One moment.')),('si',('හරි.','බලමු.','පොඩ්ඩක් ඉන්න.'))]:
            for i,text in enumerate(phrases):
                dest=Path('speech')/f'cue-{lang}-{i}.wav'
                if dest.exists():continue
                wav=base64.b64decode(c['worker'](lang,text))
                with wave.open(io.BytesIO(wav)) as f:
                    x=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
                    print(lang,i,len(x)/f.getframerate(),int(np.std(x)),flush=True)
                    if len(x)>3500 and np.std(x)>150:dest.write_bytes(wav)
    finally:
        for p in c['processes'].values():p.terminate()
if __name__=='__main__':prepare()

