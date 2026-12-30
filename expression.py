"""Offline delivery cues, keyed to speech pauses and emphasis. No transcript storage."""
import re
import random
import numpy as np

MOODS=('neutral','warm','delighted','curious','surprised','doubtful','concerned','somber')
TAG=re.compile(r'\[('+'|'.join(MOODS)+r')\]',re.I)

PREFIX=re.compile(r'^\s*(?:\[\s*([^\]\n]{1,45})\s*\]\s*[:,-]?\s*)+')
ALIASES={'thoughtful':'neutral','serious':'somber','sad':'somber','worried':'concerned',
         'skeptical':'doubtful','excited':'delighted','happy':'delighted','friendly':'warm',
         'inquisitive':'curious','amazed':'surprised'}

class Line(str):
    """A silent cue travels with the text until the audio is queued."""
    def __new__(cls,text):
        prefix=PREFIX.match(text)
        match=prefix or TAG.search(text)
        clean=text[prefix.end():] if prefix else text
        obj=super().__new__(cls,TAG.sub('',clean).strip())
        cue=match[1].strip().casefold() if match else ''
        obj.tone=cue if cue in MOODS else ALIASES.get(cue,'')
        return obj

def mood(text,topic='',tone=''):
    s=' '+text.casefold()
    def has(words):
        return re.search(r'(?<!\w)(?:'+words+r')',s)
    if has('grief|deaths?|died|tragic|traged|devastat|mourning|bereav|heartbreak|funeral|killed|මරණ|මිය ගි|ශෝක|දුක'):return 'somber'
    if has('risk|danger|harm|worr|concern|struggl|crisis|threat|unsafe|suffer|afraid|fear|unfortunately|pain|අවදාන|බිය|පීඩ|ගැටලු|අනතුර'):return 'concerned'
    if has("disagree|doubt|skeptic|not (?:so |a )?(?:sure|great|good|convinced)|doesn.t add up|සැක|එකඟ නැ"):return 'doubtful'
    if tone in ('somber','concerned'):return tone
    if re.search(r'\b(war|death|grief|abuse|suicide|disaster|trauma|famine)\b|මරණ|යුද්ධ',topic.casefold()):return 'somber'
    if has('surpris|unexpected|wow\\b|astonish|පුදුම'):return 'surprised'
    if '?' in s or has('why |how |wonder |ඇයි|කොහොම'):return 'curious'
    if has('fantastic|delight|amazing|excited|wonderful|brilliant|congrat|celebrat|සතුට|නියමයි'):return 'delighted'
    if has('thank|great|glad|love |excellent|agree|welcome|good point|promising|ස්තුති|හොඳ|එකඟ'):return 'warm'
    return tone if tone in MOODS else 'neutral'

# Each presenter has an individual range of cheek lift, brows, head beats and tilt.
STYLE=((1.05,.9,.8,1.1),(.75,1.2,.7,-.9),(.85,.8,1.1,.65),
       (1.2,1.,1.,-.7),(.95,1.15,.95,1.3),(.8,1.,1.18,-.6),
       (.8,1.18,.75,1.),(1.1,.82,1.05,-1.25),(.9,.9,.74,-.8),
       (1.18,1.05,1.15,.8),(.7,.85,.7,-.65),(1.,1.,.9,.95))
# Smile, eyebrow lift, eyelid opening, pitch, tilt.
POSE=dict(neutral=(0,0,0,0,0),warm=(.42,.17,-.16,.45,.55),
          delighted=(.72,.32,-.24,-.6,1.1),curious=(.04,.72,.42,-1.2,2.35),
          surprised=(.07,.95,.85,-2.2,.4),doubtful=(-.09,-.68,-.35,-.65,2.1),
          concerned=(-.36,-.65,.12,.85,.9),somber=(-.42,-.28,-.45,1.85,.52))

def express(delta,head,tile,pose,fit=None,gaze=0.):
    if fit is not None:pose=pose*fit.gain
    smile,brow,eyes,pitch,tilt=pose
    warmth,lift,beat,side=STYLE[tile]
    smile*=warmth
    brow*=lift
    # Paired brow landmarks have opposite local axes. Preserve the jaw aperture.
    bias=fit.asymmetry if fit is not None else 0.
    delta[11,0]+=.0022*gaze
    delta[15,0]+=.0022*gaze
    delta[1,1]+=.006*brow*(1+bias)
    delta[2,1]-=.005*brow*(1-bias)
    pinch=max(0.,-brow)*.005
    delta[1,0]+=pinch
    delta[2,0]-=pinch
    delta[[11,15],1]-=.004*eyes
    delta[[13,16],1]+=.0015*eyes-.003*smile
    delta[[3,7],1]-=.004*smile
    delta[14,1]-=.016*smile
    delta[20,1]-=.009*smile
    delta[17,1]+=.005*smile
    head[0]+=pitch*beat
    head[2]+=tilt*side

def plan(pcm,text='',topic='',tone='',rng=None,performance=None):
    """Map clauses to nearby quiet gaps, then shape gestures around stressed syllables."""
    rng=rng or random.Random()
    power=np.sqrt(np.mean(np.pad(pcm,(0,(-len(pcm))%640)).reshape(-1,640)**2,axis=1))
    n=len(power)
    loud=np.maximum(.008,np.percentile(power,85))
    activity=np.minimum(power/loud,1.)
    cumulative=np.cumsum(.1+activity)
    parts=re.findall(r'[^.!?,;…।]+[.!?,;…।]*',text) or ['']
    parts=[p.strip() for p in parts if p.strip()] or ['']
    weights=np.cumsum([max(3,len(p)) for p in parts])
    targets=np.zeros((n,5))
    beats=np.zeros((n,3))
    blink=np.zeros(n)
    frames=np.arange(n)
    gaze=np.zeros(n)
    tones=np.zeros(n,dtype=np.uint8)
    start=0
    gaps=[]
    for phrase,w in zip(parts,weights):
        if start>=n:break
        end=int(np.searchsorted(cumulative,cumulative[-1]*(w/weights[-1])))+1
        if w==weights[-1]:end=n
        else:
            options=np.arange(max(start+1,end-6),min(n,end+7))
            if not len(options):continue
            end=int(options[np.argmin(activity[options]+.06*abs(options-end))])
            gaps.append(end)
        kind=mood(phrase,topic,tone)
        strength=rng.uniform(.76,1.07)
        span=frames[start:end]
        targets[start:end]=np.array(POSE[kind])*strength
        tones[start:end]=MOODS.index(kind)
        # Let a smile build and soften. Questions peak late, surprise fades early.
        phase=(span-start)/max(1,end-start)
        peak=.78 if kind=='curious' else .18 if kind=='surprised' else rng.uniform(.28,.63)
        envelope=.59+.43*np.exp(-.5*((phase-peak)/.255)**2)
        targets[start:end]*=envelope[:,None]
        # Some beats are deliberately left quiet. Favour louder syllables.
        pos=start+rng.randrange(2,12)
        while pos<end:
            peak=pos+int(activity[pos:min(end,pos+12)].argmax())
            if activity[peak]>.35 and rng.random()<.78:
                width=rng.uniform(3,6)
                curve=np.exp(-.5*((span-peak)/width)**2)
                beats[start:end,0]+=curve*rng.uniform(.5,1.8)*(-1 if kind in ('curious','surprised') else 1)
                beats[start:end,1]+=curve*rng.uniform(-1.35,1.35)
                targets[start:end,1]+=curve*rng.uniform(.06,.28)
            pos=peak+rng.randrange(18,43)
        start=end
    # Smooth changes across punctuation instead of snapping between expressions.
    kernel=np.hanning(15);kernel/=kernel.sum()
    for c in range(5):
        targets[:,c]=np.convolve(np.pad(targets[:,c],7,mode='edge'),kernel,'valid')
    # Short off-axis glances with a steady fixation between eye movements.
    pos=rng.randrange(15,65)
    while pos<n:
        hold=rng.randrange(6,17)
        end=min(n,pos+hold)
        gaze[pos:end]=rng.choice((-1,1))*rng.uniform(.38,1.)*np.minimum(1,np.minimum(
            frames[pos:end]-pos,end-1-frames[pos:end])/2)
        pos=end+rng.randrange(36,112)
    if performance is not None:performance.update(gaze=gaze,tones=tones)
    due=rng.randrange(13,135)
    while due<n:
        center=next((i for i in gaps if due<=i<due+15),due)
        width=rng.uniform(2.2,3.4)
        region=slice(max(0,center-4),center+5)
        # Lids close more quickly than they reopen.
        offset=frames[region]-center
        blink[region]=.5+.5*np.cos(np.pi*np.clip(offset/np.where(offset<0,width*.73,width*1.22),-1,1))
        due=center+rng.randrange(65,161)
    return targets,beats,blink

