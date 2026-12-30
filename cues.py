"""Local, conservative speech cues. An uncertain intent gets no cue."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COOLDOWN = 18
PHRASES = {
    'lookup': {
        'en': ("I'll check.", "Let me look that up."),
        'si': ("හොයලා බලන්නම්.", "පොඩ්ඩක් බලන්නම්."),
    },
    'compare': {
        'en': ("Let's compare them.", "Let's weigh those up."),
        'si': ("සසඳලා බලමු.", "වෙනස බලමු."),
    },
    'plan': {
        'en': ("Let's map it out.", "Let's break it down."),
        'si': ("සැලැස්මක් හදමු.", "පියවරෙන් පියවර බලමු."),
    },
    'analysis': {
        'en': ("Let me work through that.", "Let's take it step by step."),
        'si': ("ටිකක් හිතලා බලමු.", "පියවරෙන් පියවර බලමු."),
    },
}
DELAYS = {'lookup': .85, 'compare': 1.1, 'plan': 1.1, 'analysis': 1.4}


def classify(text, online):
    q = ' '.join(text.casefold().replace('’', "'").split())
    if not q or re.search(
        r"\b(just (?:answer|tell me)|quick(?:ly)?|one word|no (?:filler|preamble|delay)|"
        r"don.t|stop|cancel|never mind|emergency|urgent|no need to|what does .+ mean)\b"
        r"|ඉක්මනට|වහාම|එපා|නවත්වන්න|කෙටියෙන්", q):
        return None
    if re.search(r"^(?:what (?:is|are|does)|define|how (?:do i|can i|does)) (?:a |an |the )?(?:research|search|comparison|plan)\b",q):
        return None
    if online and re.search(
        r'\b(search (?:for|the|online)|look (?:it |this |that )?up|research|check (?:online|the web|the latest)|'
        r'find (?:sources|articles|reports)|verify (?:this|that)|fact.check|latest (?:news|reports|headlines))\b|https?://'
        r'|හොයලා|සොයන්න|සොයා බල|වෙබ් එකෙන්|අලුත්ම පුවත්|නවතම පුවත්',q):
        return 'lookup'
    if re.search(r'\b(compare|comparison of|pros and cons|weigh up|trade.offs between)\b|සසඳ|සංසන්දනය|වාසි අවාසි',q):
        if len(q.split())>=4 or 'සසඳ' in q:return 'compare'
    if re.search(r'\b(?:plan (?:a|an|my|our|out)|(?:build|draft|create|make|design|put together|develop)\b.{0,65}\b(?:plan|itinerary|schedule|roadmap|strategy|budget))\b|සැලැස්මක්|සැලසුම් කර',q):
        return 'plan'
    if (len(q.split())>=7 and re.search(
            r'\b(analy[sz]e|troubleshoot|debug|step by step|in depth|in detail|root cause|'
            r'walk me through|evaluate|break down|diagnose|work out|reason through)\b'
            r'|විශ්ලේෂණ|විස්තරාත්මකව|පියවරෙන් පියවර',q)):
        return 'analysis'
    return None


def path(lang,kind,index):
    return ROOT/'speech'/f'ack-{lang}-{kind}-{index}.wav'


def choose(text,lang,online,previous=''):
    kind=classify(text,online)
    if not kind:return None
    clips=[path(lang,kind,i) for i in range(len(PHRASES[kind][lang]))]
    clips=[p for p in clips if p.is_file()]
    if not clips:return None
    clip=next((p for p in clips if p.name!=previous),clips[0])
    return DELAYS[kind],clip

def avatar_clip(clip,speaker,render):
    """Reuse a matching local voice for a cue, including the original voice."""
    if speaker==0:return clip.read_bytes()
    import tempfile
    target=clip.with_name(f'voice-{speaker}-{clip.name}')
    if target.is_file():return target.read_bytes()
    _,lang,kind,index=clip.stem.split('-')
    audio=render(PHRASES[kind][lang][int(index)])
    try:
        tmp_path=None
        with tempfile.NamedTemporaryFile(dir=clip.parent,delete=False) as f:
            tmp_path=Path(f.name)
            f.write(audio)
        tmp_path.replace(target)
    except OSError:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return audio
