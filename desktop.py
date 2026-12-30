"""Native Windows client. No web view or embedded browser."""
import base64, io, math, os, pathlib, queue, sys, threading, time, wave
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT))
os.chdir(ROOT)
import numpy as np
import sounddevice as sd
from PySide6.QtCore import Qt,QTimer,QObject,Signal,QRectF,QSettings,QSize
from PySide6.QtGui import QPainter,QPainterPath,QIcon,QColor,QPen,QPixmap,QTextCursor,QFont,QTextCharFormat
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QTextBrowser,QComboBox,QLineEdit,
    QPushButton,QVBoxLayout,QHBoxLayout,QMessageBox,QDialog,QProgressBar,QFrame,QCheckBox,QStackedWidget)
import conversation as core
import cues
import discussion


class Face(QWidget):
    def __init__(self,alternate=False):
        super().__init__()
        self.setMinimumSize(230,240)
        svg=(ROOT/'portrait.svg').read_text(encoding='utf-8-sig').split('<svg ',1)[1].split('<g id="lips"')[0]
        svg='<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '+svg.replace(' href=', ' xlink:href=')+'</g></svg>'
        self.alternate=alternate
        if alternate:
            for base,color in [('#71e3c8','#e5b4ff'),('#209891','#9564c6'),('#125b68','#553d83'),
                               ('#492d41','#87442d'),('#281e34','#52252a'),('#171628','#3b202c'),
                               ('#684052','#bc7448'),('#215059','#513f66'),('#66d7c6','#c5a4ef')]:
                svg=svg.replace(base,color)
            svg=svg.replace('<g id="eyes">','<g fill="none" stroke="#442939" stroke-width="4"><rect x="102" y="174" width="66" height="48" rx="20"/><rect x="192" y="174" width="66" height="48" rx="20"/><path d="M168 191 Q180 185 192 191"/></g><g id="eyes">')
        self.open=QSvgRenderer(svg.encode())
        blink=svg.replace('<g id="eyes">','<g id="eyes" transform="translate(0 187.15) scale(1 .05)">')
        self.blink=QSvgRenderer(blink.encode())
        self.pose=np.zeros(3)
        self.track=None
        self.nod_start=-10
        self.timer=QTimer(self);self.timer.timeout.connect(self.update);self.timer.start(33)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now=time.monotonic()
        now_phase=now+1.6 if self.alternate else now
        target=np.zeros(3)
        if self.track:
            frames,start=self.track
            index=int((now-start)*50)
            if 0<=index<len(frames):target=frames[index]
        self.pose+=.65*(target-self.pose)
        opening,rounded,teeth=self.pose
        scale=min(self.width()/360,self.height()/390)
        p.translate(self.width()/2,self.height()/2+math.sin(now_phase*1.6)*2+opening*2)
        # A single quiet dip acknowledges the end of a turn during ASR.
        phase=(now-self.nod_start)/.56
        nod=math.sin(math.pi*phase)**2 if 0<phase<1 else 0
        p.scale(scale,scale);p.translate(-180,-190)
        p.translate(180,315);p.rotate(-1.6*nod);p.scale(1,1-.044*nod);p.translate(-180,-315)
        (self.blink if now_phase%4.7<.13 else self.open).render(p,QRectF(0,0,360,380))
        p.translate(180,255)
        w=25+opening*5-rounded*13+teeth*3
        h=opening*23+teeth*3
        lift=4*(1-opening)-rounded*2
        def shape(extra):
            path=QPainterPath();path.moveTo(-w,-lift)
            path.quadTo(0,lift-h*.6,w,-lift);path.quadTo(0,lift+h*1.45+extra,-w,-lift)
            return path
        p.fillPath(shape(9),QColor('#bf574f'))
        mouth=shape(0);p.fillPath(mouth,QColor('#481e30'))
        p.setPen(QPen(QColor('#793237'),2.2));p.drawPath(mouth)
        p.setClipPath(mouth);p.setPen(Qt.NoPen)
        p.setBrush(QColor('#ed7c7b'));p.drawEllipse(QRectF(-20,h*.7-4,40,21))
        p.setBrush(QColor('#fff9ef'));p.drawEllipse(QRectF(-35,-22,70,24+teeth*4))
        p.end()


def shapes(x,rate):
    length=rate//50
    frames=np.pad(x,(0,length-len(x)%length)).reshape(-1,length)
    energy=np.sqrt((frames**2).mean(axis=1))
    strength=np.sqrt(np.clip((energy-.004)*13,0,1))
    bands=abs(np.fft.rfft(frames*np.hanning(length),axis=1))**2
    low=bands[:,:9].sum(1);mid=bands[:,9:24].sum(1);high=bands[:,24:64].sum(1)
    hiss=np.clip(bands[:,64:].sum(1)*2/(bands.sum(1)+1e-8),0,1)
    rounded=np.clip(1.25-2.4*high/(mid+high+1e-8),0,1)
    return np.column_stack([strength*(.46+.7*mid/(mid+low+1e-8))*(1-.75*hiss),strength*rounded,strength*hiss])


class Events(QObject):
    change=Signal(int,str,object)


def playback(audio,emit,stop,cue=False):
    with wave.open(io.BytesIO(audio)) as f:
        rate=f.getframerate();samples=np.frombuffer(f.readframes(f.getnframes()),'<i2').astype('f')/32768
    if stop.is_set():return
    if cue:samples*=.68
    samples=np.pad(samples,(rate//10 if cue else rate//6,0))
    poses=shapes(samples,rate)
    with sd.OutputStream(samplerate=rate,channels=1,dtype='float32',latency='low') as out:
        if not cue:emit('status','Speaking…')
        emit('play',(poses,time.monotonic()+out.latency))
        for i in range(0,len(samples),960):
            if stop.is_set():out.abort();return
            out.write(samples[i:i+960])


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('LocalVoice  ·  Conversations + Web')
        self.resize(1020,700);self.setMinimumSize(820,540)
        self.setStyleSheet("""
        QWidget{background:#0d1821;color:#eaf4f5;font:11pt 'Segoe UI';}
        QLineEdit,QComboBox,QPushButton{background:#1c303e;border:1px solid #324957;border-radius:9px;padding:10px 13px}
        QPushButton:hover{background:#294251} QPushButton:disabled,QComboBox:disabled{color:#748997}
        #talk{background:#79e1c4;color:#102c2e;font-weight:600}
        #talk:disabled{background:#3c645f}
        #title{font-size:21pt;font-weight:700} #status{color:#86e7ca}
        QFrame#stage,QTextBrowser{background:#142732;border:none;border-radius:16px}
        QTextBrowser{padding:15px;font-size:12pt}
        QProgressBar{background:#283e4a;border:none;border-radius:4px}
        QProgressBar::chunk{background:#79e1c4;border-radius:4px}
        """)
        self.settings=QSettings('LocalVoice','Desktop')
        self.gen=0;self.active=self.busy=False;self.mic=None
        self.events=Events();self.events.change.connect(self.receive)
        self.stop_event=threading.Event()
        self.frames=queue.Queue(40)
        layout=QVBoxLayout(self);layout.setContentsMargins(24,20,24,22);layout.setSpacing(14)
        def row():
            box=QHBoxLayout();box.setSpacing(10);layout.addLayout(box);return box
        def button(box,name,fn):
            b=QPushButton(name);b.clicked.connect(fn);box.addWidget(b);return b
        top=row();title=QLabel('LocalVoice');title.setObjectName('title');top.addWidget(title);top.addStretch()
        self.mode=QComboBox();self.mode.addItems(['Voice chat','Conversation mode'])
        self.mode.setMinimumWidth(198);top.insertWidget(1,self.mode)
        self.discussion=None
        self.mem=button(top,'Memory',self.memory_dialog)
        self.clear=button(top,'Clear memory',self.erase)
        self.new=button(top,'New chat',self.reset)
        self.pages=QStackedWidget()
        layout.addWidget(self.pages,1)
        primary=QWidget();self.pages.addWidget(primary)
        layout=QVBoxLayout(primary);layout.setContentsMargins(0,0,0,0);layout.setSpacing(14)
        options=row()
        self.lang=QComboBox();self.lang.addItems(['English','සිංහල  ·  Sinhala'])
        self.lang.setCurrentIndex(int(self.settings.value('language',0)))
        self.model=QComboBox();self.web=QComboBox();self.web.addItems(['Auto','Always','Off'])
        self.web.setCurrentText(self.settings.value('web','Auto'))
        self.web.setToolTip('Auto searches for current topics and explicit requests. Always sends every question online. Off keeps questions local.')
        for caption,widget,stretch in [('Language',self.lang,3),('Model',self.model,4),('Web',self.web,2)]:
            options.addWidget(QLabel(caption));options.addWidget(widget,stretch)
        self.lang.currentIndexChanged.connect(self.choose)
        self.web.currentTextChanged.connect(lambda s:self.settings.setValue('web',s))
        self.model.activated.connect(lambda _:self.settings.setValue('model'+self.language(),self.model.currentText()))
        body=row();layout.setStretchFactor(body,1)
        stage=QFrame();stage.setObjectName('stage');box=QVBoxLayout(stage)
        self.face=Face();box.addWidget(self.face);body.addWidget(stage,4)
        self.log=QTextBrowser();self.log.setOpenExternalLinks(True);body.addWidget(self.log,6)
        status=row();self.level=QProgressBar();self.level.setFixedSize(86,8);self.level.setTextVisible(False)
        status.addWidget(self.level);self.status=QLabel('Connecting to Ollama…');self.status.setObjectName('status')
        self.status.setWordWrap(True);status.addWidget(self.status,1)
        self.cues=QCheckBox('Voice cues')
        self.cues.setToolTip('Acknowledge slower searches, comparisons, planning and analysis. Skip casual questions.')
        self.cues.setChecked(self.settings.value('cues',True,type=bool))
        self.cues.toggled.connect(lambda v:self.settings.setValue('cues',v))
        status.addWidget(self.cues)
        self.test=button(status,'Test voice',self.preview)
        entry=row();self.text=QLineEdit();self.text.setMaxLength(3000);self.text.setPlaceholderText('Type a message…')
        self.text.returnPressed.connect(self.send);entry.addWidget(self.text,1)
        self.submit=button(entry,'Send',self.send)
        last=row();last.addStretch()
        self.talk=button(last,'Start voice',self.toggle);self.talk.setObjectName('talk');self.talk.setMinimumWidth(195)
        self.interrupt=button(last,'Interrupt',self.cancel);last.addStretch()
        self.make_discussion()
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.tick=QTimer(self);self.tick.timeout.connect(self.poll);self.tick.start(35)
        self.buffers=[];self.loud=self.quiet=0
        self.reset()
        self.last_cue=-100
        self.last_clip=None
        self.note_timer=QTimer(self);self.note_timer.timeout.connect(self.refresh_notes);self.note_timer.start(1500)
        self.busy=True;self.controls()
        self.run(lambda emit,stop:emit('models',core.installed()))
        self.icon=QPixmap(144,152);self.icon.fill(Qt.transparent)
        paint=QPainter(self.icon);self.face.open.render(paint);paint.end()
        self.setWindowIcon(QIcon(self.icon))

    def make_discussion(self):
        page=QWidget();self.pages.addWidget(page)
        layout=QVBoxLayout(page);layout.setContentsMargins(0,0,0,0);layout.setSpacing(14)
        settings=QHBoxLayout();layout.addLayout(settings)
        settings.addWidget(QLabel('Language'))
        self.duo_lang=QComboBox();self.duo_lang.addItems(['English','සිංහල  ·  Sinhala'])
        self.duo_lang.setCurrentIndex(self.lang.currentIndex());settings.addWidget(self.duo_lang)
        settings.addSpacing(12);settings.addWidget(QLabel('Web'))
        self.duo_web=QComboBox();self.duo_web.addItems(['Auto','Always','Off'])
        self.duo_web.setCurrentText(self.settings.value('discussionWeb','Auto'))
        self.duo_web.setToolTip('Auto looks up current topics and missing facts. Always checks each turn. Off keeps the whole discussion offline.')
        self.duo_web.currentTextChanged.connect(lambda mode:self.settings.setValue('discussionWeb',mode))
        settings.addWidget(self.duo_web)
        self.sources_button=QPushButton('Sources');settings.addWidget(self.sources_button)
        self.sources_button.setEnabled(False)
        self.source_panel=QDialog(self);self.source_panel.resize(720,510)
        self.source_panel.setWindowTitle('LocalVoice  ·  Discussion sources')
        panel=QVBoxLayout(self.source_panel)
        panel.addWidget(QLabel('Public pages checked during this discussion   ·   Newest at the bottom'))
        self.source_view=QTextBrowser();self.source_view.setOpenExternalLinks(True)
        self.source_view.document().setMaximumBlockCount(500)
        panel.addWidget(self.source_view)
        self.sources_button.clicked.connect(self.source_panel.show)
        self.source_count=0
        settings.addStretch();settings.addWidget(QLabel('Microphone off   ·   No saved notes'))
        body=QHBoxLayout();body.setSpacing(12);layout.addLayout(body,1)
        self.speakers=[];self.speaker_models=[];self.labels=[]
        for idx,name in enumerate(discussion.NAMES):
            card=QFrame();card.setObjectName('stage');column=QVBoxLayout(card)
            label=QLabel(name);label.setAlignment(Qt.AlignCenter);column.addWidget(label)
            label.setStyleSheet('background:transparent;font-size:15pt;font-weight:600')
            face=Face(bool(idx));face.setMinimumSize(153,150);column.addWidget(face,1)
            picker=QComboBox();picker.setMinimumWidth(145)
            picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            picker.setToolTip('Ollama model for '+name+'. Matching models use separate contexts.')
            column.addWidget(picker);body.addWidget(card,3)
            self.labels.append(label);self.speakers.append(face);self.speaker_models.append(picker)
        self.dialogue=QTextBrowser();self.dialogue.document().setMaximumBlockCount(600)
        self.dialogue.setPlaceholderText('Maya and Tara will take turns asking each other questions. Enter a topic to begin.')
        body.addWidget(self.dialogue,5)
        self.duo_status=QLabel('Choose a topic. The discussion continues until you press Stop.')
        self.duo_status.setObjectName('status');self.duo_status.setWordWrap(True);layout.addWidget(self.duo_status)
        entry=QHBoxLayout();layout.addLayout(entry);entry.addWidget(QLabel('Topic'))
        self.topic=QLineEdit();self.topic.setMaxLength(600)
        self.topic.setPlaceholderText('Could cities run entirely on renewable energy?')
        entry.addWidget(self.topic,1)
        self.begin=QPushButton('Start discussion');self.begin.setObjectName('talk');entry.addWidget(self.begin)
        self.halt=QPushButton('Stop');self.halt.setMinimumWidth(90);entry.addWidget(self.halt)
        self.halt.setStyleSheet('QPushButton:enabled{background:#883e4b;color:white}')
        self.begin.clicked.connect(self.start_discussion);self.topic.returnPressed.connect(self.start_discussion)
        self.halt.clicked.connect(self.stop_discussion)
        self.duo_lang.currentIndexChanged.connect(self.duo_defaults)

    def change_mode(self,index):
        self.pages.setCurrentIndex(index)
        for item in (self.mem,self.clear,self.new):item.setVisible(not index)
        if index:
            self.topic.setFocus()

    def duo_defaults(self):
        name='gemma4:12b' if self.duo_lang.currentIndex() else 'qwen3.5:9b'
        for picker in self.speaker_models:picker.setCurrentText(name)

    def highlight(self,current=None):
        for i,label in enumerate(self.labels):
            if i!=current:self.speakers[i].track=None
            color=('#82e6cd','#e1b4ff')[i] if i==current else '#afc0cc'
            label.setText(('●  ' if current==i else '')+discussion.NAMES[i])
            label.setStyleSheet('background:transparent;font-size:15pt;font-weight:600;color:'+color)

    def start_discussion(self):
        if self.busy or self.active or not self.mode.currentIndex():return
        topic=self.topic.text().strip()
        if not topic:
            self.duo_status.setText('Enter a topic first.');self.topic.setFocus();return
        models=[p.currentText() for p in self.speaker_models]
        if not all(models):
            self.duo_status.setText('Select a local model for each speaker.');return
        self.discussion=discussion.Discussion(topic,models,'si' if self.duo_lang.currentIndex() else 'en',self.duo_web.currentText().lower())
        self.source_count=0;self.source_view.clear();self.sources_button.setEnabled(False);self.sources_button.setText('Sources')
        self.dialogue.clear();self.duo_status.setText('Preparing the discussion…')
        self.busy=True;self.controls()
        session=self.discussion
        self.run(lambda emit,stop:session.run(emit,stop,playback))

    def stop_discussion(self):
        if not self.discussion:return
        self.discussion.stop()
        self.discussion=None;self.cancel();self.highlight()
        self.duo_status.setText('Stopped   ·   Edit the topic or start again.')

    def receive_discussion(self,event,value):
        if event=='status':self.duo_status.setText(value)
        if event=='sources':
            side,count,notice=value
            self.source_count+=1
            self.sources_button.setEnabled(True)
            self.sources_button.setText('Sources  ·  '+str(self.source_count))
            self.append('Sources',f'Turn {count}   ·   {discussion.NAMES[side]}\n'+notice,self.source_view)
        if event=='line':
            side,text,count=value
            self.highlight(side)
            name=discussion.NAMES[side]
            self.duo_status.setText('Turn '+str(count)+'   ·   '+name+' is speaking')
            self.append(name,text,self.dialogue)
        if event=='animate':
            side,track=value
            self.speakers[side].track=track
        if event=='rest':self.highlight()
        if event=='error':self.duo_status.setText('Discussion paused by an error. '+value[:180])
        if event=='done':
            self.discussion=None;self.highlight();self.busy=False;self.controls()

    def language(self):return 'si' if self.lang.currentIndex() else 'en'

    def choose(self):
        self.settings.setValue('language',self.lang.currentIndex())
        default='gemma4:12b' if self.language()=='si' else 'qwen3.5:9b'
        self.model.setCurrentText(self.settings.value('model'+self.language(),default))

    def controls(self):
        idle=not self.active and not self.busy
        for w in [self.lang,self.model,self.web,self.new,self.clear,self.test,self.text,self.submit]:
            w.setEnabled(idle)
        for widget in [self.mode,self.begin,self.topic,self.duo_lang,self.duo_web,*self.speaker_models]:
            widget.setEnabled(idle)
        self.halt.setEnabled(self.discussion is not None)
        self.interrupt.setEnabled(self.busy)
        self.talk.setEnabled(self.active or idle)
        self.talk.setText('End voice' if self.active else 'Start voice')
        self.refresh_notes()

    def refresh_notes(self):
        self.mem.setText('Memory  ·  '+str(core.memory.count())+('  !' if core.note_error else ''))
        self.mem.setToolTip(core.note_error or 'Number of summary notes. Earlier exchanges are listed separately.')

    def reset(self):
        self.recent=[];self.log.clear()
        self.log.setPlaceholderText('ආයුබෝවන්!   /   Hello!   ·   Start voice or type below.')

    def append(self,label,text,view=None):
        if view is None:view=self.log
        cursor=view.textCursor()
        cursor.movePosition(QTextCursor.End)
        fmt=QTextCharFormat()
        fmt.setForeground(QColor('#8cdec9' if label in ('You','Maya') else '#e1b4ff' if label=='Tara' else '#9bc9f3'))
        fmt.setFontWeight(QFont.DemiBold)
        cursor.insertText(label+'\n',fmt)
        for line in text.splitlines():
            fmt=QTextCharFormat()
            if label=='Sources' and line.startswith(('https://','http://')):
                fmt.setAnchor(True);fmt.setAnchorHref(line);fmt.setFontUnderline(True)
                fmt.setForeground(QColor('#90d9c7'))
            cursor.insertText(line+'\n',fmt)
        cursor.insertText('\n',QTextCharFormat())
        view.setTextCursor(cursor);view.ensureCursorVisible()

    def memory_dialog(self):
        dialog=QDialog(self);dialog.resize(680,540);dialog.setWindowTitle('LocalVoice  ·  Memory')
        box=QVBoxLayout(dialog);box.addWidget(QLabel('Key points saved on this PC   ·   Newest first'))
        view=QTextBrowser();box.addWidget(view)
        notes=[f'{stamp}    {topic}\n{fact}' for stamp,topic,fact in reversed(core.memory.notes())]
        old=[f'{stamp}    You\n{q}\n\nLocalVoice\n{a}' for stamp,q,a,*_ in reversed(core.memory.records()[1])]
        body='\n\n'.join(notes) or 'No new key points yet.'
        if old:body+='\n\n— Earlier exchanges kept in full —\n\n'+'\n\n'.join(old)
        view.setPlainText(body)
        dialog.exec()

    def erase(self):
        if QMessageBox.question(self,'Clear memory','Erase all notes AND earlier full exchanges on this Windows account and clear this chat? This cannot be undone.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            core.memory.clear();self.reset();self.controls();self.status.setText('Memory cleared')

    def run(self,fn):
        ident=self.gen;stop=self.stop_event
        def emit(action,value=None):
            if not stop.is_set():self.events.change.emit(ident,action,value)
        def task():
            try:fn(emit,stop)
            except Exception as e:emit('error',str(e))
            finally:emit('done')
        threading.Thread(target=task,daemon=True).start()

    def receive(self,ident,event,value):
        if ident!=self.gen:return
        if self.discussion is not None:return self.receive_discussion(event,value)
        if event=='models':
            for picker in self.speaker_models:picker.addItems(value)
            self.duo_defaults()
            self.model.addItems(value);self.choose()
            if not value:self.status.setText('No local models installed.')
        if event=='status':self.status.setText(value)
        if event=='play':self.face.track=value
        if event=='error':
            self.status.setText(value[:190]);self.close_mic()
        if event in ('You','LocalVoice','Sources'):
            if event!='Sources':
                self.recent=(self.recent+[dict(role='user' if event=='You' else 'assistant',content=value)])[-6:]
            self.append(event,value)
            self.controls()
        if event=='done':
            self.busy=False;self.face.track=None;self.controls()
            if self.active:self.status.setText('Listening   ·   Speak, then pause')
            elif self.status.text() in ('Speaking…','Connecting to Ollama…','Thinking locally…','Transcribing…'):self.status.setText('Ready   ·   Microphone off')

    def send(self):
        if self.busy or self.active:return
        text=self.text.text().strip()
        if text:self.text.clear();self.turn(text)

    def preview(self):self.turn(sample=True)

    def turn(self,text='',pcm=None,sample=False):
        self.busy=True;self.controls();self.level.setValue(0)
        lang=self.language();model=self.model.currentText();web=self.web.currentText().lower()
        history=self.recent[:]
        use_cue=pcm is not None and self.cues.isChecked()
        if use_cue:self.face.nod_start=time.monotonic()
        def job(emit,stop):
            cue=None
            q=text
            if sample:
                answer='ආයුබෝවන්! අපි සිංහලෙන් කතා කරමු.' if lang=='si' else 'Hi there! How are you doing today?'
            else:
                if pcm is not None:
                    emit('status','Transcribing…')
                    q=core.call(dict(action='listen',pcm=base64.b64encode(pcm).decode(),lang=lang)).strip()
                    if not q or q.startswith(('[','(')) or stop.is_set():return
                emit('You',q)
                online=core.wants_web(q,web)
                emit('status','Reading web pages…' if online else 'Thinking locally…')
                ready=threading.Event()
                if use_cue and time.monotonic()-self.last_cue>=cues.COOLDOWN:
                    pick=cues.choose(q,lang,online,self.last_clip)
                    if pick:
                        delay,clip=pick
                        def acknowledge():
                            if ready.wait(delay) or stop.is_set():return
                            try:
                                audio=clip.read_bytes()
                                if ready.is_set() or stop.is_set():return
                                self.last_clip=clip.name
                                self.last_cue=time.monotonic()
                                playback(audio,emit,stop,True)
                            except (OSError,sd.PortAudioError,wave.Error):
                                pass
                        cue=threading.Thread(target=acknowledge,daemon=True)
                        cue.start()
                try:
                    data=core.call(dict(action='chat',text=q,lang=lang,model=model,web=web,history=history))
                finally:
                    ready.set()
                if stop.is_set():return
                answer=data['answer'];emit('LocalVoice',answer)
                if data['sources']:emit('Sources',data['sources'])
            if stop.is_set():return
            emit('status','Preparing speech…')
            audio=base64.b64decode(core.call(dict(action='voice',lang=lang,text=answer)))
            if cue:cue.join()
            if audio and not stop.is_set():playback(audio,emit,stop)
        self.run(job)

    def cancel(self):
        self.gen+=1;self.stop_event.set();self.stop_event=threading.Event()
        self.face.track=None;self.busy=False;self.controls()
        self.status.setText('Listening   ·   Speak, then pause' if self.active else 'Microphone off')

    def close_mic(self):
        self.active=False
        if self.mic is not None:self.mic.close();self.mic=None
        self.buffers=[];self.loud=self.quiet=0;self.level.setValue(0)
        self.frames=queue.Queue(40)

    def toggle(self):
        if self.active:self.close_mic();self.cancel();return
        try:
            if sd.default.device[0]<0:
                sd._terminate();sd._initialize()
            def capture(data,n,t,status):
                if self.active and not self.busy:
                    try:self.frames.put_nowait(data.copy())
                    except queue.Full:pass
            self.mic=sd.InputStream(samplerate=16000,channels=1,blocksize=800,dtype='int16',callback=capture)
            self.mic.start();self.active=True;self.controls();self.status.setText('Listening   ·   Speak, then pause')
        except Exception as e:
            self.close_mic();self.status.setText('Connect a microphone and try again. '+str(e)[:80])

    def poll(self):
        if not self.active or self.busy:return
        while not self.frames.empty():
            x=self.frames.get_nowait();rms=float(np.sqrt(np.mean(x.astype('f')**2)))
            self.level.setValue(min(100,int(rms/10)));self.buffers.append(x)
            if rms>110:self.loud+=1;self.quiet=0
            else:self.quiet+=1
            if self.loud<3:
                if self.quiet>4:self.loud=0
                self.buffers=self.buffers[-16:]
            elif self.quiet>=16 or len(self.buffers)>=600:
                pcm=np.concatenate(self.buffers).tobytes()
                self.buffers=[];self.loud=self.quiet=0;self.frames=queue.Queue(40)
                self.turn(pcm=pcm);return

    def closeEvent(self,event):
        if self.discussion:self.discussion.stop()
        self.close_mic();self.stop_event.set()
        for p in list(core.processes.values()):
            if p.poll() is None:p.terminate()
        event.accept()


if __name__=='__main__':
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('LocalVoice.Windows')
    app=QApplication(sys.argv)
    app.setApplicationName('LocalVoice')
    window=Window()
    if '--discussion' in sys.argv:window.mode.setCurrentIndex(1)
    window.show()
    sys.exit(app.exec())
