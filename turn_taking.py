"""Choose a speaker from the words actually spoken, without another inference."""
from collections import deque
from random import choice
import re

from panel_profiles import MOD, NAMES, SINHALA

ALIASES=(('මයා',),('ටාරා','තාර'),('නිනා',),('අවා','ඇවා'),('සෝයී',),
         ('ඩැන්','ඩන්'),('රවී',),('කායි',),('නෝආ','නොවා'),('එලී','ඊලි'))
LOOKUP={name.casefold():i for i in range(MOD) for name in (NAMES[i],SINHALA[i],*ALIASES[i])}
NAME=re.compile(r"(?<![\w\u0d80-\u0dff])("+'|'.join(sorted(LOOKUP,key=len,reverse=True))+
                r")(?![\w\u0d80-\u0dff]|['’]s)",re.I)
ADDRESS=re.compile(r'(?:what|how|why|where|when|which|who|any thoughts|your|you|'
                   r'can you|could you|would you|do you|did you|are you|will you|should we|'
                   r'please|tell us|explain|take it|jump in|weigh in|go ahead)\b|'
                   r'ඔයා|ඔබ|මොක|කොහොම|ඇයි|කියන්න|අපි',re.I)


def addressed(text, speaker, size, order=tuple(range(MOD))):
    """Prefer the last direct invitation, not the last person mentioned."""
    text=re.sub(r'"[^"]*"|“[^”]*”|‘[^’]*’', ' ', text.strip())
    for match in reversed(list(NAME.finditer(text))):
        identity=LOOKUP[match[1].casefold()]
        if identity not in order[:size]:continue
        target=order.index(identity)
        if target==speaker or target>=size:continue
        before=text[:match.start()].rstrip()
        after=text[match.end():].lstrip()
        clause=re.split(r'[.!?;]\s*',before)[-1].strip()
        start=not clause or clause.casefold() in ('hey','so','well','now','okay','and','but','හරි')
        if (re.search(r'\b(?:can|could|would|will|does)\s*$',clause,re.I) and
                re.match(r'(?:explain|share|answer|respond|take|think|agree|weigh in|comment)\b',after,re.I)):
            return target
        if re.search(r'(?:over to you,?|over to|back to|hear from|turn to|asking|ask|how about you|what about you)\s*$',before,re.I):
            return target
        if (not after or after[0] in '?!.' ) and (start or before.endswith((',', '—','?')) or
                re.search(r'\b(?:you|think|thoughts|agree|say|next)\s*$',clause,re.I)):
            return target
        vocative=after.startswith((',',':','—','–','-'))
        rest=after.lstrip(',:—–- ')
        if (start or before.endswith((',', '—', ':'))) and (
                ADDRESS.match(rest) or (vocative and ('?' in rest or start) and not NAME.match(rest))):
            return target
        if vocative and ADDRESS.match(rest) and not re.search(r'\b(with|to|from|like|about|for|by|and|than|ask|thank)\s*$',before,re.I):return target
    return None


class Floor:
    """Update only on committed lines. Prefetch and retries cannot consume a turn."""
    def __init__(self,size,order=tuple(range(MOD))):
        self.order=order
        self.size=size
        self.counts=[0]*size
        self.last=[0]*size
        self.recent=deque(maxlen=5)
        self.next=0
        self.called=None
        self.invite=None

    def record(self,side,text):
        if side!=MOD:
            self.recent.append(side)
            self.counts[side]+=1
            self.last[side]=sum(self.counts)
        target=addressed(text,side,self.size,self.order)
        if side==MOD:
            if self.invite is not None:target=self.invite
            elif target is None:target=self.called
        self.called=target
        self.invite=None
        eligible=[i for i in range(self.size) if not self.recent or i!=self.recent[-1]]
        if self.called not in eligible:self.called=None
        # Give a short exchange room to develop. A larger clique is caught
        # separately by the maximum wait, even if its members keep naming each other.
        now=sum(self.counts)
        overdue=[i for i in eligible if now-self.last[i]>=2*self.size]
        pair=len(self.recent)==5 and len(set(self.recent))==2 and self.size>2
        outside=[i for i in eligible if i not in self.recent]
        if side!=MOD and (overdue or pair):
            pool=overdue or outside
            if self.called in pool:
                self.next=self.called
                return
            self.next=self.invite=min(pool,key=lambda i:(self.last[i],self.counts[i]))
        elif self.called is not None:
            self.next=self.called
        else:
            quiet=min(self.counts[i] for i in eligible)
            pool=[i for i in eligible if self.counts[i]==quiet]
            # Vary open questions but avoid immediately bouncing back to the previous voice.
            self.next=choice([i for i in pool if i not in list(self.recent)[-2:]] or pool)

    def refocus_pair(self):
        # If a progress review already called for a redirect, use that
        # same interruption to include a third participant.
        last_four=set(list(self.recent)[-4:])
        if self.size>2 and len(self.recent)>=4 and len(last_four)==2 and self.next in last_four:
            pool=[i for i in range(self.size) if i not in last_four]
            self.next=self.invite=min(pool,key=lambda i:(self.last[i],self.counts[i]))

    def invitation(self,lang):
        if lang=='si':
            return f'{SINHALA[self.order[self.invite]]}, මේ ගැන ඔයාගේ අදහසත් අහමු. අපිට මඟ හැරුණු දෙයක් තියෙනවද?'
        name=NAMES[self.order[self.invite]]
        return choice((f'{name}, what would you add to that?',
                       f'Let’s bring in {name}. What are we missing here?',
                       f'{name}, do you see this differently?'))
