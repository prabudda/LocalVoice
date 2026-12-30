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

SHAKE_CUE=re.compile(
    r"(?<!\w)(?:no\b|not really|disagree|don.t think|do not think|not sure|never|wrong|"
    r"unlikely|unfortunately|can.t|cannot|won.t|wouldn.t|hardly|doubt|skeptic|mistaken|"
    r"doesn.t work|won.t work|problem is|එකඟ නැ|නැහැ|වැරදි|බෑ|සැක)",re.I)
NOD_CUE=re.compile(
    r"(?<!\w)(?:yes\b|yeah\b|exactly|right\b|agree|absolutely|definitely|of course|"
    r"great point|good point|well said|true\b|totally|certainly|sure\b|"
    r"ඔව්|හරියටම|එකඟ|හොඳ අදහස)",re.I)
CONTRAST_CUE=re.compile(
    r"(?<!\w)(?:but|however|although|whereas|versus|instead|on the other hand|otherwise|නමුත්|හැබැයි)(?!\w)",re.I)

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

def express(delta,head,tile,pose,fit=None,gaze=0.,v_gaze=0.):
    if fit is not None:pose=pose*fit.gain
    smile,brow,eyes,pitch,tilt=pose
    warmth,lift,beat,side=STYLE[tile]
    smile*=warmth
    brow*=lift
    # Paired brow landmarks have opposite local axes. Preserve the jaw aperture.
    bias=fit.asymmetry if fit is not None else 0.
    delta[11,0]+=.0038*gaze
    delta[15,0]+=.0038*gaze
    if v_gaze:
        delta[11,1]+=.0035*v_gaze
        delta[15,1]+=.0035*v_gaze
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
    """Map clauses to nearby quiet gaps, then shape natural nods, shakes, glances and emphasis."""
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
    v_gaze=np.zeros(n)
    tones=np.zeros(n,dtype=np.uint8)
    start=0
    gaps=[]
    turn_side=rng.choice((-1,1))

    # Gentle organic conversational sway so the head is never statue-still between gestures.
    if n>8:
        t_sec=frames/25.0
        p1,p2,p3=rng.uniform(0,6.28),rng.uniform(0,6.28),rng.uniform(0,6.28)
        beats[:,1]+=2.2*np.sin(t_sec*0.75+p1)+1.1*np.sin(t_sec*1.35+p2)
        beats[:,2]+=1.3*np.sin(t_sec*0.62+p2)
        beats[:,0]+=0.7*np.sin(t_sec*0.95+p3)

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
        length=end-start
        targets[start:end]=np.array(POSE[kind])*strength
        tones[start:end]=MOODS.index(kind)
        # Let a smile build and soften. Questions peak late, surprise fades early.
        phase=(span-start)/max(1,length)
        peak=.78 if kind=='curious' else .18 if kind=='surprised' else rng.uniform(.28,.63)
        envelope=.59+.43*np.exp(-.5*((phase-peak)/.255)**2)
        targets[start:end]*=envelope[:,None]

        # Context-appropriate head shake on disagreement, negation, doubt or concern.
        has_shake=(kind in ('doubtful','concerned','somber') or bool(SHAKE_CUE.search(phrase))) and kind not in ('warm','delighted')
        has_nod=(kind in ('warm','delighted') or bool(NOD_CUE.search(phrase))) and not has_shake
        if has_shake and length>=18:
            dur=min(length,rng.randrange(22,36))
            c0=start+min(max(0,length-dur),rng.randrange(2,max(3,length//3)))
            c1=min(end,c0+dur)
            u=(frames[c0:c1]-c0)/max(1,c1-c0)
            env=np.sin(np.pi*u)**1.4
            amp=rng.uniform(3.8,5.8) if kind=='somber' else rng.uniform(5.8,8.8)
            cycles=1.5 if kind=='somber' else rng.uniform(1.6,2.1)
            shake_dir=rng.choice((-1,1))
            wave=np.sin(2*np.pi*cycles*u)*env*shake_dir
            beats[c0:c1,1]+=amp*wave
            beats[c0:c1,2]-=.22*amp*wave
            gaze[c0:c1]+=-.45*wave
        elif has_nod and length>=14:
            dur=min(length,rng.randrange(16,28))
            c0=start+min(max(0,length-dur),rng.randrange(2,max(3,length//3)))
            c1=min(end,c0+dur)
            u=(frames[c0:c1]-c0)/max(1,c1-c0)
            env=np.sin(np.pi*u)**1.2
            amp=rng.uniform(4.2,6.4)
            nods=2 if dur>=22 and rng.random()<.65 else 1
            pulse=(.5-.5*np.cos(2*np.pi*nods*u))*env
            beats[c0:c1,0]+=amp*pulse
            beats[c0:c1,2]+=rng.uniform(-.9,.9)*env

        # Natural conversational head turn / looking aside during transitions, contrasts, or longer clauses.
        if CONTRAST_CUE.search(phrase):
            turn_side=-turn_side
        if length>=26 and not has_shake and rng.random()<.72:
            # Look slightly aside while formulating, then return eye contact smoothly.
            dur=min(length-4,rng.randrange(18,min(54,max(19,length))))
            c0=start+rng.randrange(0,max(1,min(10,length-dur)))
            c1=min(end,c0+dur)
            u=(frames[c0:c1]-c0)/max(1,c1-c0)
            # Smooth plateau: ease in, hold briefly, ease back to eye contact.
            plateau=np.sin(np.pi*np.clip(u*2.8,0,.5))*np.sin(np.pi*np.clip((1-u)*2.8,0,.5))
            yaw_mag=rng.uniform(6.0,10.2)
            # Remember: +yaw turns toward viewer-left, -gaze looks viewer-left (same direction).
            beats[c0:c1,1]+=turn_side*yaw_mag*plateau
            beats[c0:c1,2]+=-turn_side*rng.uniform(1.4,2.8)*plateau
            gaze[c0:c1]+=-turn_side*rng.uniform(.55,.92)*plateau
            if kind in ('neutral','curious') and rng.random()<.55:
                # Thoughtful upward-aside glance while recalling an idea.
                beats[c0:c1,0]-=rng.uniform(2.0,3.8)*plateau
                v_gaze[c0:c1]-=rng.uniform(.45,.85)*plateau
            turn_side=-turn_side if rng.random()<.65 else turn_side

        # Curious head tilt toward the end of a question.
        if kind=='curious' and length>=12:
            q_env=np.exp(-.5*((phase-.82)/.24)**2)
            beats[start:end,2]+=turn_side*rng.uniform(2.2,3.8)*q_env
            beats[start:end,0]-=rng.uniform(1.0,2.2)*q_env

        # Emphasize louder syllables with organic beats.
        pos=start+rng.randrange(2,12)
        while pos<end:
            peak_i=pos+int(activity[pos:min(end,pos+12)].argmax())
            if activity[peak_i]>.35 and rng.random()<.78:
                width=rng.uniform(3.2,6.2)
                curve=np.exp(-.5*((span-peak_i)/width)**2)
                beats[start:end,0]+=curve*rng.uniform(.7,2.1)*(-1 if kind in ('curious','surprised') else 1)
                beats[start:end,1]+=curve*rng.uniform(-1.8,1.8)
                targets[start:end,1]+=curve*rng.uniform(.06,.28)
            pos=peak_i+rng.randrange(18,43)
        start=end

    # Smooth changes across punctuation instead of snapping between expressions.
    kernel=np.hanning(15);kernel/=kernel.sum()
    for c in range(5):
        targets[:,c]=np.convolve(np.pad(targets[:,c],7,mode='edge'),kernel,'valid')
    if n>=7:
        bk=np.hanning(7);bk/=bk.sum()
        for c in range(3):
            beats[:,c]=np.convolve(np.pad(beats[:,c],3,mode='edge'),bk,'valid')
    # Short natural off-axis glances with coordinated slight head turn between fixations.
    pos=rng.randrange(15,60)
    while pos<n:
        hold=rng.randrange(8,22)
        end=min(n,pos+hold)
        direction=rng.choice((-1,1))
        ramp=np.minimum(1,np.minimum(frames[pos:end]-pos,end-1-frames[pos:end])/3)
        mag=rng.uniform(.42,.95)
        gaze[pos:end]+=direction*mag*ramp
        # Head follows eye glance gently in the matching direction (-gaze == +yaw).
        beats[pos:end,1]+=-direction*mag*rng.uniform(2.5,5.0)*ramp
        pos=end+rng.randrange(36,105)
    gaze=np.clip(gaze,-1.,1.)
    v_gaze=np.clip(v_gaze,-1.,1.)
    if performance is not None:performance.update(gaze=gaze,v_gaze=v_gaze,tones=tones)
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
