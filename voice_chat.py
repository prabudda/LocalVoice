"""Pipeline local model output, speech synthesis and playback without blocking Qt."""
import base64
import inspect
import queue
import re
import threading
import time

import conversation as core
from discussion import trim_padding

BOUNDARY=re.compile(r'(?:[.!?।…]+["”’)]*(?=\s+\S)|\n+(?=\S))')
CLAUSE=re.compile(r'(?:[;:—–]+(?=\s+\S)|,(?=\s+\S))')
ABBREVIATION=re.compile(r'(?:\b[A-Z]|Mr|Dr|Ms|Mrs|St|Prof|No|Fig|vs|etc|e\.g|i\.e)\.$')


def synthesize(lang,speaker,text):
    return base64.b64decode(core.worker(lang,dict(speaker=speaker,text=text)))


def split_ready(text,offset):
    """Return (chunk, new_offset) when a natural spoken unit is ready."""
    for match in BOUNDARY.finditer(text,offset):
        chunk=text[offset:match.end()].strip()
        if len(chunk)<8 or ABBREVIATION.search(chunk):continue
        return chunk,match.end()
    # For the opening phrase only, don't stall on a long run-on sentence before first audio.
    if offset==0:
        words=text.split()
        if len(words)>=16:
            for match in CLAUSE.finditer(text,offset):
                chunk=text[offset:match.end()].strip()
                wc=len(chunk.split())
                if (chunk.endswith(',') and wc>=16) or (not chunk.endswith(',') and wc>=10):
                    return chunk,match.end()
    return None,offset


def respond(request,speaker,emit,stop,ready,play):
    """Only the model thread advances text. Only the playback thread owns audio."""
    pending=queue.Queue()
    clips=queue.Queue()
    lang=request['lang']
    cancelled=threading.Event()
    accepts_cont=len(inspect.signature(play).parameters)>=3

    def stopped():
        return stop.is_set() or cancelled.is_set()

    def generate():
        offset=0
        original=""
        last_stream=0.0
        def progress(text):
            nonlocal offset,original,last_stream
            original=text
            if stopped():return
            now=time.monotonic()
            if now-last_stream>=.08:
                last_stream=now
                emit('LocalVoiceStream',text.strip())
            while True:
                chunk,new_offset=split_ready(text,offset)
                if chunk is None:break
                if not offset:ready.set()
                pending.put(chunk)
                offset=new_offset
                last_stream=now
                emit('LocalVoiceStream',text.strip())
        try:
            result=core.call(request,progress=progress,stop=stop)
            if stopped():return
            ready.set()
            answer=result['answer']
            if not answer:raise ValueError('The local model returned no text.')
            emit('LocalVoice',answer)
            if result['sources']:emit('Sources',result['sources'])
            # Stream offsets refer to the original, potentially indented text.
            remaining=original[offset:].strip() if offset else answer
            if remaining:pending.put(remaining)
        except Exception as exc:
            pending.put(exc)
        finally:
            ready.set()
            pending.put(None)

    def render():
        try:
            core.worker(lang,None)
            while not stopped():
                text=pending.get()
                if text is None or stopped():break
                if isinstance(text,Exception):raise text
                audio=trim_padding(synthesize(lang,speaker,text))
                clips.put((audio,text))
        except Exception as exc:
            clips.put(exc)
        finally:clips.put(None)

    threading.Thread(target=render,daemon=True).start()
    threading.Thread(target=generate,daemon=True).start()
    played=0
    try:
        while not stopped():
            item=clips.get()
            if item is None or stopped():return
            if isinstance(item,Exception):raise item
            if accepts_cont:play(item[0],item[1],played>0)
            else:play(item[0],item[1])
            played+=1
    finally:
        cancelled.set()
        ready.set()
