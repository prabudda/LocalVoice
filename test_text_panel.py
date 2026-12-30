"""Exercise the native group chat with no speech engine or output device."""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parent))
import desktop as d


class TextPanel(d.discussion.Discussion):
    def check_models(self):pass

    def generate(self,side,retry):
        return f'Observation {self.number}?'

    def structured(self,side,task,data,fields,tokens):
        if 'comment' in fields:
            assert json.loads(data)['closing_notice']
            return dict(comment=f'Finding {side}.')
        if 'vote' in fields:return dict(vote='agree')
        if 'summary' in fields and 'proposal' in fields:
            assert len(json.loads(data)['final_comments'])==len(self.models)
        return dict(summary='Combined findings.',proposal='Test the idea.',progress='drifting',
                    intervention='What evidence do we have?')


app=d.QApplication([])
def until(condition):
    end=time.monotonic()+10
    while not condition():
        app.processEvents()
        assert time.monotonic()<end,w.duo_status.text()
        time.sleep(.005)

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    prefs=d.QSettings(str(root/'settings.ini'),d.QSettings.IniFormat)
    prefs.setValue('discussionFolder',tmp)
    d.core.memory=d.core.Memory(root/'test.sqlite3')
    with patch.object(d,'QSettings',return_value=prefs),patch.object(d.core,'installed',return_value=['A','B']), \
         patch.object(d.discussion,'Discussion',TextPanel),patch.object(d.core,'worker',side_effect=AssertionError) as worker, \
         patch.object(d.sd,'OutputStream',side_effect=AssertionError) as speaker:
        w=d.Window()
        w.setAttribute(d.Qt.WA_DontShowOnScreen)
        w.show();w.mode.setCurrentIndex(1)
        until(lambda:not w.busy)
        w.duo_web.setCurrentText('Off')
        w.text_only.setChecked(True)
        w.agents.setCurrentText('10')
        assert w.moderated.isChecked() and d.discussion.MOD in w.visible_seats
        w.duo_model.setCurrentText('B')
        w.duo_model.activated.emit(1)
        w.duo_lang.setCurrentIndex(1)
        assert w.duo_model.currentText()=='A'
        w.duo_lang.setCurrentIndex(0)
        w.shuffle_panel()
        assert w.duo_model.currentText()=='B'
        w.duration.setValue(60)
        w.topic.setText('Example')
        w.begin.click()
        session=w.discussion
        assert session.models==('B',)*10 and session.moderator=='B'
        assert len({id(c) for c in session.contexts})==10
        until(lambda:'What evidence do we have?' in w.dialogue.toPlainText())
        assert w.stage.isHidden() and not w.text_only.isEnabled()
        w.conclude.click()
        assert 115<session.remaining()<=120 and not w.conclude.isEnabled()
        until(lambda:not w.busy)
        chat=w.dialogue.toPlainText()
        assert 'Final round' in chat and 'Final summary' in chat and 'Combined findings.' in chat
        assert all(chat.count(f'Finding {i}.')==1 for i in range(10))
        assert w.stage.isVisible() and w.text_only.isEnabled()
        content=next(root.glob('*.md')).read_text(encoding='utf8')
        assert 'Text only' in content and '## Final round' in content and 'Finding 9.' in content
        assert not speaker.called and not worker.called
        w.close()
print('Native text-only chat, early close, ten comments, summary and export passed without audio.')
