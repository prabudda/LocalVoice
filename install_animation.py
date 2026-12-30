"""One-time downloads for local NVIDIA animation, separate from the speech runtime."""
import concurrent.futures
import hashlib
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'speech'/'studio'
DATA.mkdir(exist_ok=True,parents=True)
REV='f567da0a86b57301dea69c4dcaea398771e431d5'
BASE='https://huggingface.co/talkyon/scribis_models/resolve/'+REV+'/avatar/onnx/'
MESH='https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task'
FILES={
    MESH:'64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
    'joyvasa-template.json':'be529ab740983998b4ed623a4f365250f1b637c26e9e6cc0c6cf058b1237aff5',
    'joyvasa.json':'31d5510c809876ccfc89361d847cd221f10239849cafd966f007a77fefdfedfc',
    'audio_encoder.onnx':'85a4c4cb3f60516d19f0d7e494c78397eebb0f827d82fb9189c67979328eb2ea',
    'motion_generator.onnx':'3e4f3c3c60e05e1117411cab4879c2678c60c27af6e14ff2df7b89973a6054a2',
    'liveportrait_onnx/appearance_feature_extractor.onnx':'d070afccca7f528ffb0ef5052b21588b42225a996661833f7bdede562d1ab921',
    'liveportrait_onnx/motion_extractor.onnx':'219a46174297b2b411bb3c5dce48d3a8c8e07a9d82120a0da21f49f58b67fca6',
    'liveportrait_onnx/stitching.onnx':'8e33658425e3f1014dc35b28f60ca7459189e8f78f20540262a2fe5ac1dc6ec7',
    'liveportrait_onnx/stitching_eye.onnx':'b9a2086c4d757c9be71b9b290d020678406da6a33c6247252c4bb0aeeff48afc',
    'liveportrait_onnx/warping_spade.onnx':'30d96c14544b927a5177c69d03b239623b4a211d460a5b52dcb26a04f968c5a6'
}


def fetch(name):
    dest=DATA/Path(name).name
    tmp=dest.with_suffix(dest.suffix+'.download')
    if not dest.exists():
        if '--verify' in sys.argv:raise FileNotFoundError(dest)
        subprocess.run(['curl.exe','-fsSL','--retry','3',MESH if name==MESH else BASE+name,'-o',str(tmp)],check=True)
    with (dest if dest.exists() else tmp).open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=FILES[name]:
            raise ValueError('Checksum mismatch: '+name)
    if not dest.exists():tmp.replace(dest)
    print(dest.name,'verified',flush=True)


if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch,FILES))
    if '--verify' not in sys.argv:
        packages=['onnxruntime-gpu==1.32.0','opencv-python-headless==4.12.0.88']
        subprocess.run([sys.executable,'-m','pip','install','--no-deps','--only-binary=:all:',
                        '--target',str(DATA/'runtime'),*packages],check=True)
        subprocess.run([sys.executable,'-m','pip','install','--no-deps','--only-binary=:all:',
                        '--target',str(DATA/'build'),'onnx==1.19.1','ml_dtypes==0.5.3',
                        'typing_extensions==4.15.0'],check=True)
        subprocess.run([sys.executable,str(ROOT/'optimize_animation.py')],check=True)
        mesh=['mediapipe==0.10.35','certifi==2025.11.12','absl-py==2.3.1','flatbuffers==25.12.19',
              'matplotlib==3.10.8','contourpy','cycler','fonttools','kiwisolver','packaging',
              'pillow','pyparsing','python-dateutil','six']
        subprocess.run([sys.executable,'-m','pip','install','--no-deps','--only-binary=:all:',
                        '--target',str(DATA/'mesh'),*mesh],check=True)
        subprocess.run([sys.executable,str(ROOT/'calibrate_faces.py')],check=True)
