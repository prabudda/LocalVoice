"""Offline tests for discussion-only research, with no network or saved notes."""
import pathlib,sys,threading
from unittest.mock import patch
sys.path.append(str(pathlib.Path(__file__).resolve().parent))
from discussion import Discussion
from discussion_web import Research
from web_reader import terms

DATA='Pages read\n[1] Test\nhttps://example.org/article\n---EXCERPTS---\n[1] Test\nNew article detail'
with patch('discussion_web.read_pages',return_value=DATA) as fetch, patch('conversation.worker',return_value='YQ=='):
    for mode in ['off','auto']:
        r=Research('offline latest news',mode,threading.Event())
        r.begin([],None)
        assert not r.context()
    r=Research('latest news','off',threading.Event())
    r.begin([],None)
    r.lookup('latest data',None)
    assert not fetch.called
    d=Discussion('Gardens',['a','b'],'en')
    answers=iter(['What about trees?', 'SEARCH: urban tree cover forecasts', 'New research suggests planting more. Why?'])
    d.generate=lambda side,retry:next(answers)
    assert d.prepare()[3] is None and not fetch.called
    assert 'example.org' in d.prepare()[3]
    assert 'New article detail' in d.messages(0)[-1]['content']
    assert fetch.call_count==1
    r=Research('Latest AI news','auto',threading.Event())
    r.begin([],None)
    assert 'ai' in terms(r.topic)
    assert fetch.call_count==2
    r.begin([(0,'What is the current population of Melbourne?')],None)
    assert fetch.call_count==3
    r.begin([(0,'What is the current population of Melbourne?')],None)
    assert fetch.call_count==3
    fetch.side_effect=OSError('offline')
    r.begin([(0,'What are the latest housing statistics?')],None)
    assert r.failed and 'failed' in r.notice
    r.stop.set()
    r.begin([(0,'What are the latest power prices?')],None)
    assert fetch.call_count==4
print('Off, automatic searches, second-speaker requests, shared evidence, deduplication, failure and Stop passed.')
