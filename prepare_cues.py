"""Pre-render contextual phrases with the local voices, never user audio."""
from pathlib import Path
import base64,io,wave,runpy,sys
import numpy as np
sys.path.append(str(Path(__file__).resolve().parent))
from cues import PHRASES,path

def prepare():
    c=runpy.run_path(str(Path(__file__).with_name('conversation.py')))
    try:
        for kind,voices in PHRASES.items():
            for lang,phrases in voices.items():
                for i,text in enumerate(phrases):
                    dest=path(lang,kind,i)
                    if dest.exists():continue
                    wav=base64.b64decode(c['worker'](lang,text))
                    with wave.open(io.BytesIO(wav)) as f:
                        x=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
                        print(dest.name,round(len(x)/f.getframerate(),2),int(np.std(x)),flush=True)
                        if len(x)>3500 and np.std(x)>150:dest.write_bytes(wav)
    finally:
        for p in c['processes'].values():p.terminate()
if __name__=='__main__':prepare()
