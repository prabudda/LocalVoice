"""Ordered lookahead for local panel speech. Only accepted turns reach the session."""
import io
import re
import wave
from collections import deque
from copy import copy, deepcopy
from concurrent.futures import Future


def join_speech(first,second):
    """Join two already-trimmed utterances on a real sentence boundary."""
    with wave.open(io.BytesIO(first)) as a,wave.open(io.BytesIO(second)) as b:
        rate=a.getframerate()
        if (a.getparams()[:3]!=b.getparams()[:3] or a.getnchannels()!=1 or a.getsampwidth()!=2):
            raise ValueError('Incompatible sentence formats')
        data=a.readframes(a.getnframes())+bytes(2*(rate//8))+b.readframes(b.getnframes())
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setparams((1,2,rate,0,'NONE',''))
        w.writeframes(data)
    return out.getvalue()


class TurnBuffer:
    # The foreground owns playback, deadlines and the archive. One serial stream
    # of speculative turns owns the draft floor, prompt history and review notes.
    fields=('floor','contexts','history','public','pending','notes','number')

    def __init__(self,session):
        self.session=session
        self.draft=copy(session)
        self.draft.archive=None
        self.draft.folder=None
        self.draft.save=self.capture
        self.events=[]
        self.ready=deque()
        self.tail=None
        self.speech=None
        self.draft.audio=self.synthesize
        self.partial=None
        self.slot={}
        self.opened=None
        self.draft.preview_sentence=self.preview_sentence
        for field in self.fields:
            setattr(self.draft,field,deepcopy(getattr(session,field)))

    def capture(self,label,text):
        self.events.append((label,text))

    def preview_sentence(self,side,text):
        # Ollama streams tokens. Never publish a fragment or send a search request to TTS.
        if self.draft.minutes and self.draft.minutes<=2:return
        if self.partial or re.match('SEARCH\\s*:',text,re.I):return
        boundary=re.search(r'[.!?।]\s+\S',text)
        if not boundary:return
        prefix=text[:boundary.start()+1]
        if len(prefix.split())<6 or re.search(r'(?:\b[A-Z]|Mr|Dr|Ms|Mrs|St|Prof|etc)\.$',prefix):return
        if any(prefix.casefold() in old.casefold() for _,old in self.draft.history):return
        self.partial=side,prefix,self.render(side,prefix)
        self.slot['tone']=getattr(text,'tone','')
        self.slot['lead']=self.partial

    def synthesize(self,side,text):
        partial,self.partial=self.partial,None
        if partial and partial[0]==side and text.startswith(partial[1]+' '):
            return self.render(side,text[len(partial[1]):].strip(),partial[2],text)
        return self.render(side,text)

    def render(self,side,text,first=None,whole=None):
        # Capture the preceding speaker now. The draft may be further ahead
        # when the voice worker actually receives this job.
        voice=copy(self.session)
        voice.buffer=None
        voice.history=self.draft.history.copy()
        slot=self.slot
        previous=self.speech
        def render():
            if previous:previous.result()
            if voice.finish.is_set() or voice.cancelled.is_set():return b''
            audio=voice.audio(side,text)
            if first:
                slot['rest']=audio
                if slot.get('playing'):return audio
                try:return join_speech(first.result(),audio)
                except (ValueError,wave.Error,EOFError):return voice.audio(side,whole)
            return audio
        self.speech=self.session.prefetch(render)
        return self.speech

    def schedule(self):
        previous=self.tail
        slot={}
        def generate():
            if previous and not previous.result():return
            if self.draft.finish.is_set() or self.draft.cancelled.is_set():return
            self.slot=slot
            turn=self.draft.next_turn()
            if not turn:return
            self.draft.record(*turn[:2])
            state={k:deepcopy(getattr(self.draft,k)) for k in self.fields}
            events,self.events=self.events,[]
            return turn,state,events
        self.tail=self.session.prefetch(generate)
        self.ready.append((self.tail,slot))

    def take(self,wait,play_lead):
        # At most two future utterances. Keep turn routing strictly sequential.
        while len(self.ready)<2:self.schedule()
        job,slot=self.ready.popleft()
        def start():
            lead=slot.get('lead')
            if not lead or self.opened or not lead[2].done():return
            side,prefix,sound=lead
            audio=sound.result()
            if not audio or self.session.finish.is_set():return
            if job.done():
                packet=job.result()
                if not packet or not packet[0][1].startswith(prefix+' '):return
            if self.session.remaining()<35+self.session.seconds(audio):return
            self.opened=(side,prefix)
            slot['playing']=True
            play_lead(side,prefix,audio,slot['tone'])
        result=wait(job,True,start)
        if not result:return
        (side,text,sound,notice),state,events=result
        audio=wait(sound,True,start) if isinstance(sound,Future) else sound
        if audio is None:return
        if self.opened:
            if text==self.opened[1]:
                audio=b''
            elif 'rest' in slot and text.startswith(self.opened[1]+' '):
                audio=slot['rest']
            else:
                raise RuntimeError('The generated reply changed after its first spoken sentence.')
        return (side,text,audio,notice),state,events

    def save_opening(self):
        # Conclude or Stop can interrupt a partially spoken reply.
        if self.opened:
            side,prefix=self.opened
            self.opened=None
            self.session.record(side,prefix)
            self.session.save(self.session.panel.names[side],prefix)

    def accept(self,state,events):
        self.opened=None
        for k,v in state.items():setattr(self.session,k,v)
        for label,text in events:self.session.save(label,text)
        if not self.session.finish.is_set():self.schedule()

