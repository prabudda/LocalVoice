"""Runtime coefficients from the offline MediaPipe calibration. No model imports."""
import hashlib
import json
import numpy as np

def load_profiles(root):
    try:
        data=json.loads((root/'speech'/'studio'/'calibration.json').read_text(encoding='utf8'))
        if data['sheet']!=hashlib.sha256((root/'studio.png').read_bytes()).hexdigest():return {}
        profiles=data['profiles']
        if len(profiles)!=12:return {}
        return {i:Fit(p) for i,p in enumerate(profiles)}
    except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError):
        return {}

class Fit:
    def __init__(self,p):
        eyes,brows,center,size=np.asarray([p[k] for k in ('eyes','brows','center','size')],float)
        mouth=float(p['mouth'])
        if eyes.shape!=(2,) or not np.isfinite([*eyes,*brows,*center,*size,mouth]).all():
            raise ValueError('Invalid calibration')
        self.eyes=np.clip(eyes,.23,.40)
        self.center=np.clip(center,[160,140],[210,180])
        self.radius=np.clip(size*.90,[125,150],[148,173])
        # Keep brow travel proportional to clearance. Leave the actual jaw and
        # speech aperture to the audio model, scaling only expression offsets.
        self.gain=np.array([np.clip(.71/max(mouth,.45),.89,1.11),
                            np.clip(brows.mean()/.245,.84,1.16),
                            np.clip(.31/self.eyes.mean(),.86,1.14),1.,1.])
        self.asymmetry=float(np.clip((brows[0]-brows[1])*3,-.06,.06))

