import pathlib,sys,tempfile,subprocess
sys.path.append(str(pathlib.Path.cwd()))
import conversation as c
if len(sys.argv)==1:
    with tempfile.TemporaryDirectory() as tmp:
        for stage in ('save','recall','empty'):
            subprocess.run([sys.executable,'-X','utf8',__file__,tmp,stage],check=True)
else:
    db=c.Memory(pathlib.Path(sys.argv[1])/'sandbox.sqlite3')
    c.memory=db
    stage=sys.argv[2]
    if stage=='save':
        db.save(0,'My favourite hiking trail is Silver Dune Ridge.','Thanks for sharing!')
        for i in range(15):db.save(0,'How much is '+str(i)+' plus one?',str(i+1))
        assert b'Silver Dune' not in db.path.read_bytes()
        print('Stored 16 protected exchanges')
    if stage=='recall':
        text='What is my favourite hiking trail?'
        assert 'Silver Dune Ridge' in db.recall(text)[1]
        r=c.call(dict(action='chat',text=text,lang='en',model='qwen3.5:9b',web='off'))
        print(r['answer'])
        assert 'silver dune ridge' in r['answer'].lower()
        assert db.count()==17
        db.clear()
        db.save(0,'Old turn','Should not return')
    if stage=='empty':
        assert db.count()==0 and not db.recall('hiking')[1]
        print('Clear verified after restart')
