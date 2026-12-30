"""Bounded, per-discussion web evidence. No access to personal memory."""
from collections import deque
from datetime import datetime
import json
import re
import subprocess
import sys
import time

import conversation as core

FRESH = re.compile(r'\b(?:20[2-9]\d|newest|this (?:year|week|month)|last (?:year|week|month)|'
                   r'up.to.date|statistics|polls|market data|published|studies|new research|'
                   r'latest figures|results|forecasts?|breaking|headlines|current events)\b'
                   r'|මේ වසර|මේ සතිය|සංඛ්‍යා|වාර්තා|අලුත් පුවත්',re.I)


def read_pages(query,stop):
    # Separate short-lived reader so Stop can cancel this search without
    # terminating the ordinary voice-chat reader.
    if stop.is_set():return ''
    p=subprocess.Popen([sys.executable,'-X','utf8','worker.py','--web'],
                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    deadline=time.monotonic()+30
    payload=(json.dumps('NEW\n'+query)+'\n').encode()
    try:
        while not stop.is_set() and time.monotonic()<deadline:
            try:
                output,_=p.communicate(payload,timeout=.2)
                return json.loads(output)
            except subprocess.TimeoutExpired:
                payload=None
        return ''
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


class Research:
    def __init__(self,topic,mode,stop):
        self.topic=topic
        self.mode='off' if core.PRIVATE.search(topic) else mode
        self.stop=stop
        self.pages=deque(maxlen=2)
        self.queries=deque(maxlen=12)
        self.updated=-1
        self.failed=False
        self.notice=None
        self.searching=False
        self.attempted=False

    def needed(self,text):
        return core.wants_web(text,'auto') or FRESH.search(text)

    def begin(self,history,model):
        self.notice=None
        self.attempted=False
        self.failed=False
        if self.mode=='off' or self.stop.is_set():return
        now=time.monotonic()
        while self.pages and now-self.pages[0][0]>300:self.pages.popleft()
        latest=history[-1][1] if history else ''
        # Only send the relevant question, never the preceding conversation.
        question=re.split(r'(?<=[.!?])\s+',latest.strip())[-1] if latest else ''
        if not history or (self.needed(self.topic) and now-self.updated>300):
            if self.mode=='always' or self.needed(self.topic):
                self.lookup(self.topic,model,original=True)
        elif self.mode=='always' or (self.needed(question) and
                (not self.pages or not re.search(r'what do you think|your opinion|how do you feel|මොකද හිතන්නේ',question,re.I))):
            self.lookup(question,model)

    def lookup(self,request,model,original=False):
        if self.mode=='off' or self.stop.is_set() or self.attempted:return
        self.attempted=True
        self.searching=True
        try:
            if not original:
                # A model may suggest keywords, never a destination URL.
                request=re.sub(r'https?://\S+|www\.\S+','',request,flags=re.I)
                request=' '.join(request.split())[:190]
                if not request:return
            query=core.search_query(request,model).strip()
            if not original:
                query=re.sub(r'https?://\S+','',query,flags=re.I).strip()
            if not query or self.stop.is_set():return
            key=' '.join(query.lower().split()).strip(' .?!')
            now=time.monotonic()
            if any(q==key and now-t<90 for t,q in self.queries):return
            self.queries.append((now,key))
            if original:self.updated=now
            data=read_pages(query,self.stop)
            if self.stop.is_set():return
            refs,_,body=data.partition('\n---EXCERPTS---\n')
            stamp=datetime.now().astimezone().isoformat(timespec='minutes')
            if body.strip():
                self.pages.append((time.monotonic(),stamp,body))
                self.notice=f'{stamp}   ·   {query}\n{refs}'
            else:
                self.failed=True
                self.notice=f'{stamp}   ·   {query}\nNo readable results. Continuing without new evidence.'
        except Exception:
            self.failed=True
            self.notice='Web lookup failed. Continuing without new evidence.'
        finally:
            self.searching=False

    def context(self):
        if not self.pages:return ''
        budget=5600//len(self.pages)
        output=[]
        for _,stamp,body in self.pages:
            chunks=re.split(r'\n\n(?=\[\d+\])',body)
            output.append('Retrieved '+stamp+'\n'+'\n'.join(item[:budget//len(chunks)] for item in chunks))
        return '\n'.join(output)
