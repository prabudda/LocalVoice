"""Local AVTR-1 motion matching. Only setup needs PyTorch and HuBERT."""
import numpy as np

def rhythm(pcm):
    samples=np.pad(pcm,(0,-len(pcm)%640)).reshape(-1,640)
    rms=np.sqrt(np.mean(samples**2,axis=1))
    return np.log1p(np.minimum(rms,.25)*50)

def build(driver,pcm,path,prior=False):
    driver.t.manual_seed(124)
    driver.t.set_num_threads(4)
    bank=[]
    for tile in range(12):
        start=(tile*19600)%len(pcm)
        clip=np.take(pcm,np.arange(start,start+38400),mode='wrap')
        result=np.vstack(list(driver.chunks(clip,tile,(tile+1)%12)))
        if prior:
            result-=result.mean(axis=0)
            if not np.isfinite(result).all():raise ValueError('Invalid motion prior')
            # Rank motion by speed so accents in new speech select more active poses.
            speed=np.linalg.norm(np.gradient(result[:,:3],axis=0),axis=1)
            energy=np.minimum(2.,speed/(np.mean(speed)+1e-6))
        else:energy=rhythm(clip)
        bank.append(np.column_stack((energy,result)))
        print(f'Generated motion {tile+1}/12',flush=True)
    if prior:
        bank=[np.column_stack((b,bank[(i+5)%len(bank)][:,1:])) for i,b in enumerate(bank)]
    tmp=path.with_suffix('.tmp.npy')
    np.save(tmp,np.stack(bank).astype('f'))
    Cached(tmp)
    tmp.replace(path)

class Cached:
    def __init__(self,path):
        bank=np.load(path,allow_pickle=False)
        if bank.shape!=(12,60,21) or not np.isfinite(bank).all():
            raise ValueError('Invalid motion library')
        self.energy=bank[:,:,0]
        self.moves=bank[:,:,1:]
        self.turn=0

    def chunks(self,pcm,tile,peer):
        self.turn+=1
        energy=rhythm(pcm)
        rng=np.random.default_rng(self.turn*137+tile*13+peer)
        previous=-1
        tail=None
        for pos in range(0,len(energy),40):
            target=energy[pos:pos+50]
            score=np.mean((self.energy[:,5:5+len(target)]-target)**2,axis=1)
            score+=rng.uniform(0,.23,len(score))
            score[tile]*=.78
            if previous>=0:score[previous]=np.inf
            previous=int(score.argmin())
            block=self.moves[previous,5:55].copy()
            if tail is not None:
                blend=(.5-.5*np.cos(np.linspace(0,np.pi,10)))[:,None]
                block[:10]=tail*(1-blend)+block[:10]*blend
            tail=block[40:]
            for i in range(0,min(len(target),40),5):
                yield block[i:i+5]

