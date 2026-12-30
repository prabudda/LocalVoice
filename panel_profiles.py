"""Local speaker identities. A shuffled pair per two seats keeps all panel sizes balanced."""
from dataclasses import dataclass
import random


@dataclass(frozen=True)
class Identity:
    name: str
    si: str
    voice: str
    pitch: float
    accent: str
    hair: str
    lang: str = 'en-us'
    blend: tuple = ()
    speed: float = 1.02
    phoneme_style: str = ''
    origin: str = ''

    @property
    def male(self):
        return self.voice[1]=='m'


PEOPLE=(
    Identity('Maya','මායා','af_heart',1.,'#71e3c8','#492d41',
             lang='en-gb',blend=(('hf_alpha',.58),('bf_alice',.22),('af_heart',.20)),
             speed=1.02,origin='Warm Indian accent'),
    Identity('Tara','තාරා','bf_emma',.95,'#e5b4ff','#984e34',
             lang='en-gb-scotland',blend=(('bf_emma',.78),('bf_alice',.22)),
             speed=1.00,origin='Warm Scottish accent'),
    Identity('Nina','නීනා','af_bella',.90,'#8dccff','#383344',
             lang='en-029',blend=(('af_bella',.60),('bf_alice',.40)),
             speed=1.00,origin='Warm Caribbean accent'),
    Identity('Ava','ඒවා','bf_lily',1.04,'#ffb798','#c58239',
             lang='en-gb',blend=(('af_nicole',.68),('ff_siwis',.18),('if_sara',.14)),
             speed=.91,origin='Velvety European voice'),
    Identity('Zoe','සෝයි','af_nova',.98,'#ff94bf','#412525',
             lang='en-gb',blend=(('hf_beta',.48),('af_nova',.32),('bf_lily',.20)),
             speed=1.01,origin='Bright South Asian accent'),
    Identity('Dan','ඩෑන්','am_michael',1.,'#bce982','#543631',
             lang='en-us',blend=(('am_michael',.75),('am_liam',.25)),
             speed=1.03,origin='Relaxed American voice'),
    Identity('Ravi','රවි','bm_daniel',.94,'#c3adff','#252030',
             lang='en-gb',blend=(('hm_omega',.60),('bm_daniel',.40)),
             speed=1.00,origin='Crisp Indian accent'),
    Identity('Kai','කයි','am_fenrir',1.06,'#ffa899','#252938',
             lang='en-us',blend=(('zm_yunxi',.42),('jm_kumo',.18),('am_fenrir',.40)),
             speed=1.03,origin='East Asian-American voice'),
    Identity('Noah','නෝවා','bm_george',.90,'#75dcee','#7b4534',
             lang='en-gb-x-gbclan',blend=(('bm_fable',.62),('bm_george',.38)),
             speed=1.00,origin='Northern British accent'),
    Identity('Eli','ඊලයි','am_puck',1.03,'#f79de3','#545663',
             lang='en-gb-x-rp',blend=(('bm_lewis',.35),('am_onyx',.35),('pm_alex',.20),('em_alex',.10)),
             speed=.96,phoneme_style='za',origin='Deep South African accent'),
    Identity('Moderator','සම්බන්ධීකාරක','bf_isabella',.92,'#ffcf69','#674937',
             lang='en-gb-x-rp',blend=(('hf_beta',.38),('bf_isabella',.62)),
             speed=.99,origin='Poised Commonwealth host'),
)
MOD=len(PEOPLE)-1
NAMES=tuple(p.name for p in PEOPLE)
SINHALA=tuple(p.si for p in PEOPLE)
LEGACY={'Leah','Iris','Lily','Ella','Sofia'}


def shuffled():
    groups=[[i for i,p in enumerate(PEOPLE[:MOD]) if p.male==male] for male in (False,True)]
    for group in groups:random.shuffle(group)
    seats=[]
    for pair in zip(*groups):seats.extend(random.sample(pair,2))
    return tuple(seats)+(MOD,)


LENSES=('Prefer reversible trials when the evidence is incomplete.',
        'Watch for unintended consequences.',
        'Consider who might be left out.',
        'Notice maintenance and hidden effort.',
        'Look for a useful analogy in everyday life.',
        'Weigh short-term benefits against lasting value.',
        'Ask what would change your mind.',
        'Consider how the idea would scale.',
        'Notice exceptions to general rules.',
        'Consider whether a simpler option works.')
STYLE=('Use short, concrete examples.', 'Occasionally rephrase a tricky point in plain language.',
       'Build on a useful detail you just heard.', 'Use a thoughtful question to probe uncertainty.',
       'Offer a concise counterexample when it helps.', 'Make connections between earlier points.')


class Panel:
    def __init__(self,order=None):
        self.order=shuffled() if order is None else tuple(order)
        if sorted(self.order)!=list(range(MOD+1)) or self.order[-1]!=MOD:
            raise ValueError('Invalid panel order')
        self.people=tuple(PEOPLE[i] for i in self.order)
        self.names=tuple(p.name for p in self.people)
        self.si=tuple(p.si for p in self.people)
        self.lenses=random.sample(LENSES,MOD)
        self.styles=random.sample(STYLE*2,MOD)
        self.tempo=[random.uniform(.975,1.035) for _ in self.people]
        # Broad overlapping individual variation, tiny shift in phrasing only.
        self.direct=[random.gauss(.055 if p.male else -.055,1) for p in self.people]
        self.pairs={}

    def rapport(self,seat,other):
        if other is None or MOD in (seat,other):return 0.
        key=(seat,other)
        if key not in self.pairs:
            mixed=self.people[seat].male!=self.people[other].male
            self.pairs[key]=random.uniform(-1,1)*(.019 if mixed else .015)
        return self.pairs[key]

    def delivery(self,seat,other):
        pace=self.tempo[seat]+self.rapport(seat,other)
        return dict(speaker=self.order[seat],pace=round(pace,3))

    def guidance(self,seat,other):
        if seat==MOD:return 'Use an even, impartial tone.'
        text=' '+self.styles[seat]+' When relevant, '+self.lenses[seat].lower()
        if self.direct[seat]>.5:text+=' You tend to state your point up front.'
        elif self.direct[seat]<-.5:text+=' You tend to acknowledge useful points before expanding on them.'
        if other is not None:
            tone=self.rapport(seat,other)
            if tone<-.009:text+=' Give this reply a measured, reflective tone.'
            if tone>.009:text+=' Keep this exchange lively and concise.'
        return text+' Let evidence guide your conclusions. Never describe your assigned style.'
