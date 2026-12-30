import pathlib,sys,tempfile,subprocess
sys.path.append(str(pathlib.Path.cwd()))
import conversation as c
from memory_store import Memory,extract,protect
import json

if len(sys.argv)==1:
    with tempfile.TemporaryDirectory() as tmp:
        for stage in ('save','recall','empty'):
            subprocess.run([sys.executable,'-X','utf8',__file__,tmp,stage],check=True)
else:
    path=pathlib.Path(sys.argv[1])/'sandbox.sqlite3'
    stage=sys.argv[2]
    if stage=='save':
        import sqlite3
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE turns(id INTEGER PRIMARY KEY AUTOINCREMENT, payload BLOB NOT NULL)')
            db.execute('INSERT INTO turns(payload) VALUES(?)',(protect(json.dumps(['2026-01-01','Old message','Old reply']).encode()),))
    db=Memory(path)
    c.memory=db
    if stage=='save':
        for q in ['Hello','Thanks','My password is example','What is the weather in Sydney today?',
                  'So, by the way, please remember my favourite hiking trail is Silver Dune Ridge. Thanks very much!',
                  'I prefer answers in one sentence.','මම ජීවත් වෙන්නේ මෙල්බර්න් නගරයේ.']:
            extract(db,c.ollama,'qwen3.5:9b',0,q)
        print(db.notes())
        assert db.count()==3
        assert len(db.records()[1])==1
        assert b'Silver Dune' not in path.read_bytes()
        assert 'by the way' not in str(db.notes())
        db.save_notes(0,[('city','User lives in Paris.')])
        db.save_notes(0,[('city','User lives in Berlin.')])
        assert 'Paris' not in str(db.notes())
    if stage=='recall':
        assert db.records()[1][0][1:3]==('Old message','Old reply')
        text='What is my favourite hiking trail?'
        assert 'Silver Dune Ridge' in db.recall(text)[1]
        r=c.call(dict(action='chat',text=text,lang='en',model='qwen3.5:9b',web='off'))
        print(r['answer'])
        assert 'silver dune ridge' in r['answer'].lower()
        db.clear()
        c.note_queue.shutdown()
        db.save_notes(0,[('Old turn','Should not return')])
    if stage=='empty':
        assert db.count()==0 and not db.recall('hiking')[1]
        print('Clear verified after restart')
