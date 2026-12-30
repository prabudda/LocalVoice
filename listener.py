"""Private, session-only listener reactions. Run only on speech reaching playback."""
from dataclasses import dataclass
import re

from expression import mood
from panel_profiles import MOD
from turn_taking import LOOKUP

# Names are identities in the portrait sheet. Contexts are indexed by shuffled seat.
NAMES=re.compile(r'(?<![\w\u0d80-\u0dff])('+'|'.join(map(re.escape,sorted(LOOKUP,key=len,reverse=True)))+
                 r')(?![\w\u0d80-\u0dff])',re.I)
NEG=re.compile(r"\b(disagree|oppose|reject|dismiss|push back|strongly object|wrong|mistaken|unrealistic|disagreed|opposed|rejected|"
               r"not (?:quite |entirely )?(?:right|true|convinced|feasible|a good idea)|"
               r"(?:don.t|can.t|cannot|do not|can not) (?:fully )?(?:agree|support|accept|endorse|back)|"
               r"(?:won.t|doesn.t|wouldn.t|will not|cannot) work|misses the point|bad idea|flawed)\b"
               r"|එකඟ (?:නැ|වෙන්නේ නෑ|වෙන්න බැ)|විරුද්ධ|වැරදි|ප්‍රතික්ෂේප|හරි නැ",re.I)
POS=re.compile(r"\b(agree|support|endorse|well said|you(?:.re| are) (?:absolutely )?right|is right|makes sense|"
               r"i.m with|i like|i love|thank you|thanks|exactly|(?:excellent|good|great|fair|valid|strong|brilliant|nice)"
               r" (?:idea|suggestion|point|argument|proposal|solution|example)|well done|build on)\b"
               r"|එකඟ|හොඳ (?:අදහස|යෝජනා)|ස්තුති|නිවැරදි|සහය දෙන",re.I)
LINK=re.compile(r"\b(?:you|your|that|this|it|those|previous|earlier|proposal|idea|point|argument)\b|ඔයා|ඔබ|ඒක|අදහස",re.I)
IGNORE=set('about could should would these those think ideas agree disagree support thanks great right really there their where which'.split())

def terms(text):
    return set(re.findall(r'[a-z]{5,}|[\u0d80-\u0dff]{4,}',text.casefold()))-IGNORE

def owner(clause,contexts,speaker):
    """Only attribute an unnamed argument when its vocabulary is distinctive."""
    words=terms(clause)
    scores=sorted(((max((len(words & terms(answer)) for _,answer in ctx),default=0),i)
                   for i,ctx in enumerate(contexts) if i!=speaker),reverse=True)
    if scores and scores[0][0]>=2 and (len(scores)==1 or scores[0][0]>scores[1][0]):
        return scores[0][1]

@dataclass
class Feeling:
    value:float=0.
    attention:float=0.
    def hear(self,signal,attention):
        # An isolated objection softens with later turns. Repetition builds,
        # and a genuine change of stance can repair an earlier disagreement.
        carry=.62 if self.value*signal<0 else .89
        self.value=max(-1.,min(1.,carry*self.value+signal))
        self.attention=max(attention,self.attention*.55)
        return self.pose()

    def pose(self):
        if abs(self.value)>.105:
            return (0 if self.value>0 else 1,min(1.,.16+.88*abs(self.value)))
        return (2,min(.65,self.attention)) if self.attention>.12 else (2,0.)

class Listeners:
    def __init__(self,panel,size,moderated):
        self.seats=list(range(size))+([MOD] if moderated else [])
        self.by_id={panel.order[i]:i for i in self.seats}
        self.state={i:Feeling() for i in self.seats}
        self.previous=None
        self.speaker=None
        self.seen=set()

    def cues(self,side,text,topic,tone,contexts,continuation=False):
        """Yield (fraction, seat, signed feedback, attention) in playback order."""
        if not continuation:
            self.previous=self.speaker
            self.speaker=side
            self.seen.clear()
        cues=[]
        last_named=None
        for part in re.finditer(r'[^.!?;।]+[.!?;।]?',text):
            sentence=part[0]
            for clause in re.finditer(r'.+?(?=\s+(?:but|whereas|however|yet|නමුත්|හැබැයි)\s+|$)',sentence,re.I):
                words=clause[0].strip()
                if not words:continue
                mentions=[(self.by_id.get(LOOKUP[m[1].casefold()]),m.end()) for m in NAMES.finditer(words)]
                names=[s for s,_ in mentions if s is not None and s!=side]
                if names:last_named=names[0]
                negative=NEG.search(words)
                positive=POS.search(words)
                hit=negative or positive
                if re.search(r"\b(?:don.t disagree|do not disagree|not wrong|not against|not sure i agree)\b",words,re.I):
                    hit=None
                if '?' in words and re.search(r'\b(?:do you|would you|does|who|why|can we)\b',words,re.I):
                    hit=None
                target=names[0] if names else None
                if hit and target is None and not mentions:
                    target=owner(words,contexts,side)
                    if target is None and (LINK.search(words) or re.search(
                        r"^(?:(?:i |we )?(?:fully |totally |strongly |absolutely )?(?:agree|disagree)(?! with (?!you|that))|exactly|well said|great point|good point|thanks|thank you|එකඟ|හොඳ)",words,re.I)):
                        target=last_named if last_named is not None else self.previous
                if target not in self.state or target==side:continue
                sign=(-1 if negative else 1) if hit else 0
                targets=names if len(names)>1 and re.search(r'\band\b|සහ',words,re.I) and '?' not in words else [target]
                for seat in targets:
                    if (seat,sign) in self.seen:continue
                    self.seen.add((seat,sign))
                    named=next((end for i,end in mentions if i==seat),0)
                    at=part.start()+clause.start()+max(named,hit.end() if hit else len(words)*.45)
                    weight=.46 if names else .37
                    cues.append((min(.93,at/max(1,len(text))),seat,sign*weight,.48))
        # A speaker carries some of their own delivery into the listening shot.
        kind=mood(text,topic,tone)
        if kind=='warm' and NEG.search(text):kind='doubtful'
        own={'delighted':.18,'warm':.12,'somber':-.19,'concerned':-.13,'doubtful':-.08}.get(kind,0.)
        if not continuation:
            for seat in self.seats:
                if seat==side:
                    cues.append((.72,seat,own,.32 if kind=='curious' else .12))
                elif not any(c[1]==seat for c in cues):
                    relevant=seat!=MOD and any(terms(text)&terms(reply) for _,reply in contexts[seat])
                    cues.append((.12,seat,0.,.3 if relevant or seat==MOD else .14))
        return sorted(cues)

