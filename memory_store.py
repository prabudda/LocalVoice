"""Per-user persistent conversation recall. No recordings or search pages stored."""
import ctypes as c
import datetime
import json
import math
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path


class Blob(c.Structure):
    _fields_ = [('length', c.c_uint32), ('data', c.c_void_p)]


def protect(data, decrypt=False):
    buf = c.create_string_buffer(data)
    src, dst = Blob(len(data), c.addressof(buf)), Blob()
    api = c.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(c.byref(src), None, None, None, None, 1, c.byref(dst)):
        raise c.WinError()
    try:
        return c.string_at(dst.data, dst.length)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dst.data))


def terms(text):
    words = set(re.findall(r'[a-z0-9]{2,}|[\u0d80-\u0dff]+', text.casefold()))
    return words - set('what how who that this me you my your are can tell remember do did the and is it to for about was in of called මම ඔයා මගේ මට මොකක්ද මතකද'.split())


class Memory:
    def __init__(self, path=None):
        self.path = path or Path(os.environ['LOCALAPPDATA'])/'LocalVoice'/'memory.sqlite3'
        self.path.parent.mkdir(exist_ok=True,parents=True)
        self.lock = threading.RLock()
        self.cache = {}
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY AUTOINCREMENT, payload BLOB NOT NULL)')

    @contextmanager
    def db(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=10)
            try:
                db.execute('PRAGMA secure_delete=ON')
                with db:
                    yield db
            finally:
                db.close()

    def count(self):
        with self.db() as db:
            return db.execute('SELECT count(*) FROM turns').fetchone()[0]

    def records(self):
        with self.db() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version != getattr(self,'version',None):
                self.cache.clear()
                self.version = version
            for key,blob in db.execute('SELECT id,payload FROM turns WHERE id>? ORDER BY id',(max(self.cache,default=0),)):
                stamp,q,a = json.loads(protect(blob,True))
                self.cache[key]=(stamp,q,a,terms(q),terms(a))
            return version,list(self.cache.values())

    def save(self,version,question,answer):
        if not question.strip() or not answer.strip(): return
        raw=json.dumps([datetime.datetime.now().isoformat(timespec='minutes'),question,answer],ensure_ascii=False).encode()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('PRAGMA user_version').fetchone()[0]==version:
                db.execute('INSERT INTO turns(payload) VALUES(?)',(protect(raw),))

    def clear(self):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM turns')
            epoch=db.execute('PRAGMA user_version').fetchone()[0]+1
            db.execute('PRAGMA user_version='+str(epoch))
            self.cache.clear()

    def recall(self,query):
        version,rows=self.records()
        keys=terms(query)
        weights={k:math.log((len(rows)+1)/(1+sum(k in row[3] for row in rows)))+1 for k in keys}
        def score(i):
            _,q,_,user,assistant=rows[i]
            relevance=sum(weights[k] for k in user & keys)+.3*sum(weights[k] for k in assistant & keys)
            fact=bool(re.search(r"\b(remember|my |i am |i'm |i prefer|i live|call me)|මගේ|මතක|මම ",q,re.I))
            return relevance+fact*1.5+1/(len(rows)-i)
        best=sorted(range(len(rows)),key=score,reverse=True)[:7]
        selected=set(best+list(range(max(0,len(rows)-3),len(rows))))
        snippets=[]
        for i in sorted(selected):
            stamp,q,a,_,_=rows[i]
            snippets.append([stamp,q[:300],a[:170]])
        return version,json.dumps(snippets,ensure_ascii=False) if snippets else ''
