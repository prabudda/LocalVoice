"""One-time CPU measurement of the local presenter sheet. No camera or audio."""
from pathlib import Path
import hashlib
import sys
import json
import numpy as np

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'speech'/'studio'

def measure(points):
    xy=np.array([(p.x,p.y) for p in points])*358
    def dist(i,j):return np.linalg.norm(xy[i]-xy[j])
    def aperture(a,b,c,d):return dist(a,b)/dist(c,d)
    width=dist(33,263)
    return dict(eyes=[aperture(159,145,33,133),aperture(386,374,362,263)],
                brows=[dist(105,159)/width,dist(334,386)/width],
                mouth=dist(61,291)/width,
                center=((xy[234]+xy[454])*.5).tolist(),
                size=[dist(234,454),dist(10,152)])

def main():
    sys.path[:0]=[str(DATA/'mesh'),str(DATA/'runtime')]
    import mediapipe as mp
    import cv2
    vision=mp.tasks.vision
    model=DATA/'face_landmarker.task'
    options=vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_buffer=model.read_bytes()))
    sheet=ROOT/'studio.png'
    image=cv2.cvtColor(cv2.imread(str(sheet)),cv2.COLOR_BGR2RGB)
    profiles=[]
    with vision.FaceLandmarker.create_from_options(options) as detector:
        for i in range(12):
            y,x=divmod(i,4)
            photo=image[362*y+2:362*y+360,362*x+2:362*x+360].copy()
            result=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=photo))
            if not result.face_landmarks:raise RuntimeError(f'No face found on tile {i}')
            profile=measure(result.face_landmarks[0])
            profiles.append(profile)
            print(i,np.round([*profile['eyes'],*profile['brows'],profile['mouth'],*profile['center'],*profile['size']],3))
    data=dict(sheet=hashlib.sha256(sheet.read_bytes()).hexdigest(),profiles=profiles)
    tmp=DATA/'calibration.tmp'
    tmp.write_text(json.dumps(data,allow_nan=False),encoding='utf8')
    tmp.replace(DATA/'calibration.json')

if __name__=='__main__':main()

