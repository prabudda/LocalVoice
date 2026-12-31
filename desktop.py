"""Native Windows client. No web view or embedded browser."""
import base64, io, math, os, pathlib, queue, sys, threading, time, wave
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.append(str(ROOT))
os.chdir(ROOT)
import numpy as np
import sounddevice as sd
from datetime import datetime
from PySide6.QtCore import Qt,QTimer,QObject,Signal,QSettings,QSize,QRectF
from PySide6.QtGui import QIcon,QColor,QTextCursor,QFont,QTextCharFormat,QTextBlockFormat,QPainter,QPainterPath,QPixmap
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QTextBrowser,QComboBox,QLineEdit,
    QPushButton,QVBoxLayout,QHBoxLayout,QGridLayout,QMessageBox,QDialog,QProgressBar,QFrame,QCheckBox,QStackedWidget,QScrollArea,QListWidget,QSpinBox,QFileDialog,QToolButton)
import conversation as core
import cues
import voice_chat
from panel_profiles import PEOPLE
import discussion
from studio import Face, Waveform
from listener import Listeners
from studio_link import Envelope, animation
from discussion_archive import Archive
from podcast_recorder import PodcastRecorder, ffmpeg_path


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
    recorded=Signal(str,str)


def output_routes():
    # Use shared-mode Windows mixing for 24 kHz Kokoro and 22.05 kHz Piper.
    # Only use system defaults, never choose an arbitrary connected speaker.
    try:
        devices={h['name']:h['default_output_device'] for h in sd.query_hostapis()}
    except (sd.PortAudioError,OSError):
        devices={}
    wasapi=devices.get('Windows WASAPI',-1)
    if wasapi>=0:
        yield dict(device=wasapi,extra_settings=sd.WasapiSettings(auto_convert=True))
    # DirectSound's Primary Sound Driver can follow a changed default endpoint.
    direct=devices.get('Windows DirectSound',-1)
    if direct>=0:yield dict(device=direct)
    yield {}


COMPANION_NOTES={
    **{p.name:p.origin for p in PEOPLE if p.origin},
    'Original':'Warm South Asian voice',
}


def rounded_avatar_icon(pixmap,size=48,radius=12):
    canvas=QPixmap(size,size)
    canvas.fill(Qt.transparent)
    painter=QPainter(canvas)
    painter.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
    path=QPainterPath()
    path.addRoundedRect(QRectF(0,0,size,size),radius,radius)
    painter.setClipPath(path)
    painter.drawPixmap(0,0,size,size,pixmap)
    painter.end()
    return QIcon(canvas)


def _play_audio(audio,emit,stop,cue=False,delivery=None,pad_div=None,on_audio=None):
    with wave.open(io.BytesIO(audio)) as f:
        rate=f.getframerate();samples=np.frombuffer(f.readframes(f.getnframes()),'<i2').astype('f')/32768
    if stop.is_set():return
    if cue:samples*=.68
    div=pad_div if pad_div is not None else (10 if cue else 6)
    samples=np.pad(samples,(rate//div,0))
    poses=shapes(samples,rate).view(Envelope)
    poses.delivery=delivery
    if animation.enabled:
        # The audio model expects 16 kHz. Preserve the playback padding and
        # original timeline so motion is locked to the device clock.
        positions=np.arange(0,len(samples),rate/16000)
        poses.pcm=np.interp(positions,np.arange(len(samples)),samples).astype('<f4').tobytes()
    cursor=0
    error=None
    play_origin=None
    try:
        for route in output_routes():
            if stop.is_set() or (error and stop.wait(.2)):return
            try:
                with sd.OutputStream(samplerate=rate,channels=1,dtype='float32',latency='low',**route) as out:
                    if not cue:emit('status','Speaking…')
                    origin=time.monotonic()+out.latency-cursor/rate
                    if play_origin is None:play_origin=origin
                    emit('play',(poses,origin))
                    while cursor<len(samples):
                        if stop.is_set():out.abort();return
                        block=samples[cursor:cursor+960]
                        out.write(block)
                        cursor+=len(block)
                return
            except (sd.PortAudioError,OSError) as exc:
                if stop.is_set() or cursor==len(samples):return
                error=exc
                emit('play',None)
                if cue:return
                emit('status','Reconnecting to Windows audio…')
        if error:raise error
    finally:
        if on_audio is not None and cursor>0 and play_origin is not None:
            on_audio(samples[:cursor],rate,play_origin)


def playback(audio,emit,stop,cue=False,delivery=None):
    return _play_audio(audio,emit,stop,cue=cue,delivery=delivery)


_default_playback=playback


def voice_playback(audio,emit,stop,delivery=None,continuation=False):
    if playback is _default_playback:
        return _play_audio(audio,emit,stop,delivery=delivery,pad_div=25 if continuation else 16)
    return playback(audio,emit,stop,delivery=delivery)


def discussion_playback(audio,emit,stop,on_audio=None):
    started=time.monotonic()
    try:
        if on_audio is not None and playback is _default_playback:
            _play_audio(audio,emit,stop,on_audio=on_audio)
        else:
            playback(audio,emit,stop)
            if on_audio is not None:
                with wave.open(io.BytesIO(audio)) as f:
                    rate=f.getframerate();s=np.frombuffer(f.readframes(f.getnframes()),'<i2').astype('f')/32768
                on_audio(np.pad(s,(rate//6,0)),rate,started)
    except (sd.PortAudioError,OSError) as error:
        if stop.is_set():return
        emit('play',None)
        # PortAudio's __str__ may query the missing host again.
        emit('audio_unavailable',str(error.args[0]) if error.args else 'Output unavailable')
        if on_audio is not None:
            with wave.open(io.BytesIO(audio)) as f:
                rate=f.getframerate();s=np.frombuffer(f.readframes(f.getnframes()),'<i2').astype('f')/32768
            on_audio(np.pad(s,(rate//6,0)),rate,started)
        # Preserve the discussion pace and deadline while the output is offline.
        # The next speaker opens a fresh stream and tries the defaults again.
        remaining=discussion.Discussion.seconds(audio)-(time.monotonic()-started)
        if remaining>0:stop.wait(remaining)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('LocalVoice  ·  Voice chat & studio')
        self.resize(1220,780);self.setMinimumSize(860,560)
        self.setStyleSheet("""
        QWidget{background:#12151c;color:#edf1f7;font:10.5pt 'Segoe UI';}
        QLineEdit,QComboBox,QPushButton,QSpinBox{
            background:#202735;border:1px solid #303a4d;border-radius:10px;padding:8px 13px;color:#edf1f7}
        QLineEdit:focus,QComboBox:focus,QSpinBox:focus{border-color:#f3b886;background:#242c3b}
        QComboBox::drop-down{border:none;width:22px}
        QPushButton:hover{background:#2a3345;border-color:#44526c}
        QPushButton:pressed{background:#1b222f}
        QPushButton:disabled,QComboBox:disabled,QLineEdit:disabled{color:#6f7c91;border-color:#232a38;background:#171c26}
        QPushButton[kind="ghost"]{background:#191e28;border:1px solid #283142;color:#b8c3d4;padding:7px 12px;border-radius:9px;font-size:9.5pt}
        QPushButton[kind="ghost"]:hover{background:#232a38;color:#edf1f7;border-color:#3b4860}
        QPushButton[kind="soft"]{background:#232b3a;border:1px solid #344056;color:#dfe6f2;padding:7px 13px;border-radius:9px}
        QPushButton[kind="soft"]:hover{background:#2d374a}
        #talk{background:#f3b886;color:#1b140f;border:none;border-radius:20px;padding:10px 26px;font:600 11pt 'Segoe UI'}
        #talk:hover{background:#f8c79b}
        #talk:disabled{background:#3a3533;color:#857d78}
        #talk[live="true"]{background:#d96b75;color:#fff7f8}
        #talk[live="true"]:hover{background:#e37c86}
        #sendBtn{background:#2a3548;border:1px solid #3e4e68;color:#f3f6fb;border-radius:18px;padding:9px 20px;font-weight:600}
        #sendBtn:hover{background:#35435b;border-color:#f3b886}
        #interruptBtn{background:#232936;border:1px solid #353f52;color:#cfd8e6;border-radius:20px;padding:10px 18px}
        #interruptBtn:hover{background:#352930;border-color:#c96d76;color:#ffd9dd}
        #title{font-size:19pt;font-weight:700;color:#f7f4ef;letter-spacing:-0.3px;background:transparent}
        #status{color:#b7c3d6;font-size:10pt;background:transparent}
        #companionName{font-size:15pt;font-weight:700;color:#f7f4ef;background:transparent}
        #companionMeta{font-size:9.5pt;color:#93a0b5;background:transparent}
        #presencePill{font-size:9pt;font-weight:600;padding:4px 11px;border-radius:11px;background:#1f2a2d;color:#82dfc1}
        #sectionLabel{font-size:9pt;font-weight:600;color:#8b98ae;letter-spacing:0.4px;background:transparent}
        QFrame#stage,QFrame#chatCard{background:#181d27;border:1px solid #252d3c;border-radius:18px}
        QFrame#chatCard QLabel,QFrame#stage QLabel{background:transparent}
        QFrame#controlBar{background:#1d2431;border:1px solid #2a3345;border-radius:12px}
        QFrame#controlBar QLabel{background:transparent;color:#96a3b8;font-size:9.5pt}
        QFrame#controlBar QComboBox{background:#161b24;border:1px solid #2c3648;border-radius:8px;padding:5px 10px;font-size:9.5pt}
        QFrame#controlBar QCheckBox{background:transparent;color:#c9d3e3;font-size:9.5pt;spacing:6px}
        QTextBrowser{background:transparent;border:none;padding:10px 14px;font-size:11.5pt;selection-background-color:#3a4a63}
        QLineEdit#composer{background:#202735;border:1px solid #323d52;border-radius:19px;padding:10px 16px;font-size:11pt}
        QLineEdit#composer:focus{border-color:#f3b886;background:#242d3d}
        QToolButton[avatarTile="true"]{background:#1e2533;border:2px solid transparent;border-radius:13px;padding:2px}
        QToolButton[avatarTile="true"]:hover{background:#283245;border-color:#5b6a84}
        QToolButton[avatarTile="true"][selected="true"]{background:#2a3140;border:2px solid #f3b886}
        QToolButton[avatarTile="true"]:disabled{opacity:0.5}
        QScrollBar:vertical{width:8px;background:transparent;margin:4px 0}
        QScrollBar::handle:vertical{background:#344055;border-radius:4px;min-height:24px}
        QScrollBar::handle:vertical:hover{background:#485874}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
        QScrollBar:horizontal{background:#151a23;height:10px;border-radius:5px}
        QScrollBar::handle:horizontal{background:#3b4860;border-radius:5px;min-width:30px}
        QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0}
        QProgressBar{background:#222a38;border:none;border-radius:4px}
        QProgressBar::chunk{background:#7ee0c2;border-radius:4px}
        """)
        self.settings=QSettings('LocalVoice','Desktop')
        self.gen=0;self.active=self.busy=False;self.mic=None
        self._warmed=set()
        self._stream_pos=None
        self._stream_speaker=None
        self.events=Events();self.events.change.connect(self.receive)
        self.events.recorded.connect(self._on_recording_saved)
        self.recorder=None
        self.finalizing_recording=False
        self.record_timer=QTimer(self)
        self.record_timer.setTimerType(Qt.PreciseTimer)
        self.record_timer.timeout.connect(self._capture_recording_frame)
        self.stop_event=threading.Event()
        self.frames=queue.Queue(40)
        layout=QVBoxLayout(self);layout.setContentsMargins(22,16,22,18);layout.setSpacing(12)
        def row():
            box=QHBoxLayout();box.setSpacing(10);layout.addLayout(box);return box
        def button(box,name,fn,kind=None):
            b=QPushButton(name);b.clicked.connect(fn)
            if kind:b.setProperty('kind',kind)
            box.addWidget(b);return b
        top=row();title=QLabel('LocalVoice');title.setObjectName('title');top.addWidget(title)
        self.mode=QComboBox();self.mode.addItems(['Voice chat','Podcast studio'])
        self.mode.setMinimumWidth(178);top.addSpacing(6);top.addWidget(self.mode);top.addStretch()
        self.panel=discussion.Panel()
        self.shuffle=button(top,'Shuffle panel',self.shuffle_panel,'ghost')
        self.shuffle.setToolTip('Randomize the mix of people and speaking styles. Model selections stay in their seats.')
        self.shuffle.hide()
        self.motion_status=QLabel()
        self.motion_status.setStyleSheet('font-size:9pt;color:#8996ac;background:transparent')
        self.motion_status.setToolTip('Mesh indicates offline MediaPipe calibration for each presenter. Speech and the transcript continue if animation is unavailable.')
        top.addWidget(self.motion_status)
        self.broadcast=QLabel()
        self.broadcast.setToolTip('Local session indicator. No broadcast or audio recording.')
        self.broadcast.setFixedHeight(30);top.addWidget(self.broadcast);self.broadcast.hide()
        self.discussion=None
        self.closing_window=False
        self.mem=button(top,'Memory',self.memory_dialog,'ghost')
        self.new=button(top,'New chat',self.reset,'ghost')
        self.clear=button(top,'Clear memory',self.erase,'ghost')
        self.pages=QStackedWidget()
        layout.addWidget(self.pages,1)
        primary=QWidget();self.pages.addWidget(primary)
        layout=QVBoxLayout(primary);layout.setContentsMargins(0,0,0,0);layout.setSpacing(12)
        body=row();layout.setStretchFactor(body,1)
        body.setSpacing(16)

        # Left column: warm companion portrait card + visual avatar gallery
        stage=QFrame();stage.setObjectName('stage');box=QVBoxLayout(stage)
        box.setContentsMargins(16,16,16,14);box.setSpacing(10)
        names=[person.name for person in PEOPLE]+['Original']
        saved=self.settings.value('voiceAvatar','Ava')
        tile=names.index(saved) if saved in names else names.index('Ava')
        self.face=Face(tile)
        self.face.corner_radius=18
        self.face.setMinimumSize(250,235)
        box.addWidget(self.face,1)

        identity_row=QHBoxLayout();identity_row.setSpacing(8)
        name_col=QVBoxLayout();name_col.setSpacing(1);name_col.setContentsMargins(2,0,0,0)
        self.companion_name=QLabel(names[tile]);self.companion_name.setObjectName('companionName')
        self.companion_meta=QLabel(COMPANION_NOTES.get(names[tile],'Local voice companion'))
        self.companion_meta.setObjectName('companionMeta')
        name_col.addWidget(self.companion_name);name_col.addWidget(self.companion_meta)
        identity_row.addLayout(name_col,1)
        self.presence_pill=QLabel('●  Ready');self.presence_pill.setObjectName('presencePill')
        self.presence_pill.setAlignment(Qt.AlignCenter)
        identity_row.addWidget(self.presence_pill,0,Qt.AlignVCenter)
        box.addLayout(identity_row)

        picker_head=QHBoxLayout();picker_head.setSpacing(8)
        pick_lbl=QLabel('COMPANION');pick_lbl.setObjectName('sectionLabel')
        picker_head.addWidget(pick_lbl)
        picker_head.addStretch()
        self.avatar=QComboBox()
        self.avatar.setIconSize(QSize(24,24))
        self.avatar.setMinimumWidth(132)
        self.avatar.setAccessibleName('Voice chat avatar')
        self.avatar.setToolTip('Choose your chat portrait and voice. This choice is saved on this computer.')
        self.test=QPushButton('Test voice')
        self.test.setProperty('kind','ghost')
        self.test.setToolTip('Preview how this companion sounds in the selected language.')
        self.test.clicked.connect(self.preview)
        picker_head.addWidget(self.avatar)
        picker_head.addWidget(self.test)
        box.addLayout(picker_head)

        gallery=QGridLayout();gallery.setSpacing(6);gallery.setContentsMargins(0,2,0,0)
        self.avatar_buttons=[]
        for i,name in enumerate(names):
            y,x=divmod(i,4)
            portrait=Face.sheet.copy(x*362+2,y*362+2,358,358)
            icon=rounded_avatar_icon(portrait,44,10)
            self.avatar.addItem(icon,name)
            btn=QToolButton()
            btn.setProperty('avatarTile',True)
            btn.setIcon(icon)
            btn.setIconSize(QSize(42,42))
            btn.setFixedSize(48,48)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f'{name}  ·  {COMPANION_NOTES.get(name,"Local voice")}')
            btn.clicked.connect(lambda _=False,idx=i:self.avatar.setCurrentIndex(idx))
            self.avatar_buttons.append(btn)
            gallery.addWidget(btn,i//6,i%6,Qt.AlignCenter)
        box.addLayout(gallery)
        self.avatar.setCurrentIndex(tile)
        self.avatar.currentIndexChanged.connect(self.change_avatar)
        body.addWidget(stage,4)

        # Right column: humane conversation card with quiet top strip & tactile voice bar
        chat_card=QFrame();chat_card.setObjectName('chatCard')
        chat_box=QVBoxLayout(chat_card);chat_box.setContentsMargins(16,14,16,16);chat_box.setSpacing(12)

        control_bar=QFrame();control_bar.setObjectName('controlBar')
        options=QHBoxLayout(control_bar);options.setContentsMargins(12,7,12,7);options.setSpacing(8)
        self.lang=QComboBox();self.lang.addItems(['English','සිංහල  ·  Sinhala'])
        self.lang.setCurrentIndex(int(self.settings.value('language',0)))
        self.model=QComboBox();self.web=QComboBox();self.web.addItems(['Auto','Always','Off'])
        self.web.setCurrentText(self.settings.value('web','Auto'))
        self.web.setToolTip('Auto searches for current topics and explicit requests. Always sends every question online. Off keeps questions local.')
        for caption,widget,stretch in [('Language',self.lang,2),('Model',self.model,4),('Web',self.web,1)]:
            options.addWidget(QLabel(caption));options.addWidget(widget,stretch)
        self.cues=QCheckBox('Voice cues')
        self.cues.setToolTip('Acknowledge slower searches, comparisons, planning and analysis. Skip casual questions.')
        self.cues.setChecked(self.settings.value('cues',True,type=bool))
        self.cues.toggled.connect(lambda v:self.settings.setValue('cues',v))
        options.addSpacing(4);options.addWidget(self.cues)
        self.lang.currentIndexChanged.connect(self.choose)
        self.web.currentTextChanged.connect(lambda s:self.settings.setValue('web',s))
        self.model.activated.connect(self.on_model_picked)
        chat_box.addWidget(control_bar)

        self.log=QTextBrowser();self.log.setOpenExternalLinks(True)
        chat_box.addWidget(self.log,1)

        entry=QHBoxLayout();entry.setSpacing(8)
        self.text=QLineEdit();self.text.setObjectName('composer');self.text.setMaxLength(3000)
        self.text.returnPressed.connect(self.send)
        self.text.textEdited.connect(lambda _:self.warm_voice())
        entry.addWidget(self.text,1)
        self.submit=QPushButton('Send');self.submit.setObjectName('sendBtn');self.submit.clicked.connect(self.send)
        entry.addWidget(self.submit)
        chat_box.addLayout(entry)

        voice_bar=QHBoxLayout();voice_bar.setSpacing(10)
        self.level=QProgressBar();self.level.setFixedSize(72,7);self.level.setTextVisible(False)
        voice_bar.addWidget(self.level)
        self.status=QLabel('Connecting to Ollama…');self.status.setObjectName('status')
        self.status.setWordWrap(True);voice_bar.addWidget(self.status,1)
        self.talk=QPushButton('Start voice');self.talk.setObjectName('talk');self.talk.setMinimumWidth(168)
        self.talk.setCursor(Qt.PointingHandCursor);self.talk.clicked.connect(self.toggle)
        self.interrupt=QPushButton('Interrupt');self.interrupt.setObjectName('interruptBtn')
        self.interrupt.setCursor(Qt.PointingHandCursor);self.interrupt.clicked.connect(self.cancel)
        voice_bar.addWidget(self.talk);voice_bar.addWidget(self.interrupt)
        chat_box.addLayout(voice_bar)

        body.addWidget(chat_card,6)
        self.make_discussion()
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.tick=QTimer(self);self.tick.timeout.connect(self.poll);self.tick.start(35)
        self.buffers=[];self.loud=self.quiet=0
        self._apply_avatar_visuals(tile)
        self.reset()
        self.last_cue=-100
        self.last_clip=None
        self.note_timer=QTimer(self);self.note_timer.timeout.connect(self.refresh_notes);self.note_timer.start(1500)
        self.busy=True;self.controls()
        self.run(lambda emit,stop:emit('models',core.installed()))
        self.icon=self.face.camera
        self.setWindowIcon(QIcon(self.icon))

    def make_discussion(self):
        page=QWidget();self.pages.addWidget(page)
        layout=QVBoxLayout(page);layout.setContentsMargins(0,0,0,0);layout.setSpacing(14)
        page.setObjectName('podcast')
        page.setStyleSheet('''
          #podcast QPushButton,#podcast QComboBox,#podcast QLineEdit,#podcast QSpinBox{
            padding:8px 11px;border:1px solid #303a4d;background:#202735;border-radius:9px}
          #podcast QPushButton:hover{background:#2b3547;border-color:#44526c}
          #podcast #talk{background:#f3b886;color:#1b140f;border:none;font-weight:700;border-radius:16px;padding:8px 18px}
          #podcast #talk:hover{background:#f8c79b}
          #podcast #talk:disabled{background:#303744;color:#858f9e}
          #podcast #studioCard{background:#181d27;border:1px solid #252d3c;border-radius:15px}
          #podcast #studioCard QComboBox{padding:5px 10px;border:none;background:#181d27;color:#c6cdd4}
          #podcast #studioCard QLabel{background:transparent}
          #podcast #transcript,#podcast QTextBrowser{background:#181d27;border:1px solid #252d3c;border-radius:16px}
          #podcast #transcript QTextBrowser{border:none;background:transparent}
          #podcast #transcript QLabel{color:#c2ccda;background:transparent;font:700 9.5pt "Segoe UI";letter-spacing:1px}
          #podcast QTextBrowser{padding:8px 13px;font-size:11pt}
          #podcast #status{color:#b7c3d6}
          #podcast QScrollBar:vertical{width:8px;background:transparent}
          #podcast QScrollBar::handle:vertical{background:#39465c;border-radius:4px;min-height:20px}
          #podcast QScrollBar::add-line:vertical,#podcast QScrollBar::sub-line:vertical{height:0}
        ''')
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
        self.archive=Archive(core.memory)
        history=QPushButton('History');settings.addWidget(history)
        history.clicked.connect(self.show_history)
        self.text_only=QCheckBox('Text only')
        self.text_only.setToolTip('Run the panel in the group chat without generating speech or opening an audio device.')
        self.text_only.setChecked(self.settings.value('discussionTextOnly',False,type=bool))
        self.text_only.toggled.connect(lambda on:(self.settings.setValue('discussionTextOnly',on),self._sync_record_option()))
        settings.addWidget(self.text_only)
        self.record_video=QCheckBox('Record video')
        has_ff=bool(ffmpeg_path())
        self.record_video.setChecked(has_ff and self.settings.value('discussionRecordVideo',False,type=bool))
        self.record_video.toggled.connect(lambda on:self.settings.setValue('discussionRecordVideo',on))
        settings.addWidget(self.record_video)
        settings.addStretch()
        self.clock=QLabel();self.clock.setStyleSheet('color:#ffc78a;font:bold 11pt Consolas');settings.addWidget(self.clock)
        self.clock_timer=QTimer(self);self.clock_timer.timeout.connect(self.show_time);self.clock_timer.start(500)
        self.studio_options=QWidget();opts=QHBoxLayout(self.studio_options);opts.setContentsMargins(0,0,0,0);layout.addWidget(self.studio_options)
        opts.addWidget(QLabel('Shared model'))
        self.duo_model=QComboBox()
        self.duo_model.setMinimumWidth(155)
        self.duo_model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.duo_model.setToolTip('All agents and the moderator use this local Ollama model with separate contexts.')
        self.duo_model.activated.connect(lambda _:self.settings.setValue(self.discussion_model_key(),self.duo_model.currentText()))
        opts.addWidget(self.duo_model,1)
        opts.addWidget(QLabel('Agents'))
        self.agents=QComboBox();self.agents.addItems([str(i) for i in range(2,11)])
        self.agents.setToolTip('Direct questions go to the named speaker. Open questions favor quieter voices.')
        opts.addWidget(self.agents)
        self.moderated=QCheckBox('Moderator')
        self.moderated.setChecked(True)
        self.moderated.setToolTip('An additional agent monitors progress, redirects the discussion and delivers the conclusion.')
        opts.addWidget(self.moderated)
        opts.addWidget(QLabel('Duration'))
        self.duration=QSpinBox();self.duration.setRange(0,1440);self.duration.setSuffix(' min')
        self.duration.setSpecialValueText('Unlimited');self.duration.setMinimumWidth(120)
        self.duration.setToolTip('Enter minutes, e.g. 60 or 120. Zero means unlimited. Closing time is included.')
        opts.addWidget(self.duration)
        self.length=QComboBox();self.length.addItems(['Unlimited','15 min','30 min','1 hour','2 hours','Custom'])
        self.length.activated.connect(self.pick_time);opts.addWidget(self.length)
        self.duration.valueChanged.connect(lambda v:self.length.setCurrentIndex({0:0,15:1,30:2,60:3,120:4}.get(v,5)))
        opts.addSpacing(8)
        default=pathlib.Path.home()/'Documents'/'LocalVoice'/'Discussions'
        self.export_folder=pathlib.Path(self.settings.value('discussionFolder',str(default)))
        self.markdown=QCheckBox('Save .md')
        self.markdown.setChecked(self.settings.value('discussionMarkdown',True,type=bool))
        self.markdown.toggled.connect(lambda on:self.settings.setValue('discussionMarkdown',on))
        self.choose_folder=QPushButton('Folder…')
        self.choose_folder.clicked.connect(self.pick_folder)
        self.open_folder=QPushButton('Open folder')
        self.open_folder.clicked.connect(self.open_discussions)
        self.folder_hint()
        opts.addWidget(self.markdown);opts.addWidget(self.choose_folder)
        settings.insertWidget(settings.indexOf(history)+1,self.open_folder)
        body=QHBoxLayout();body.setSpacing(12);layout.addLayout(body,1)
        self.stage=QScrollArea();self.stage.setWidgetResizable(True);self.stage.setFrameShape(QFrame.NoFrame)
        row=QWidget();cards=QGridLayout(row);cards.setContentsMargins(0,0,0,0)
        cards.setSpacing(10);self.camera_grid=cards
        stage_box=QVBoxLayout()
        self.waveform=Waveform()
        self.waveform.hide()
        self.stage.setWidget(row);stage_box.addWidget(self.stage,1)
        stage_box.addWidget(self.waveform)
        body.addLayout(stage_box,7)
        self.stage_box=stage_box
        self.studio_body=body
        self.speakers=[];self.labels=[];self.cards=[]
        for idx,name in enumerate(self.panel.names):
            card=QFrame();card.setObjectName('studioCard');column=QVBoxLayout(card)
            column.setContentsMargins(3,3,3,4);column.setSpacing(2)
            face=Face(self.panel.order[idx]);face.setMinimumSize(176,140);column.addWidget(face,1)
            label=QLabel(name);label.setAlignment(Qt.AlignCenter);column.addWidget(label)
            label.setStyleSheet('font-size:13pt;font-weight:600')
            self.cards.append(card)
            self.labels.append(label);self.speakers.append(face)
        self.agents.currentIndexChanged.connect(self.panel_size)
        self.moderated.toggled.connect(self.panel_size)

        self.panel_size()
        self.dialogue=QTextBrowser();self.dialogue.setMinimumWidth(230);self.dialogue.document().setMaximumBlockCount(600)
        self.dialogue.setPlaceholderText('Transcript will appear here.')
        transcript=QFrame();transcript.setObjectName('transcript')
        transcript_box=QVBoxLayout(transcript)
        transcript_box.setContentsMargins(5,15,5,6)
        transcript_box.addWidget(QLabel('   TRANSCRIPT'))
        transcript_box.addWidget(self.dialogue,1)
        body.addWidget(transcript,3)
        self.highlight()
        self.duo_status=QLabel('Choose a topic and start a local podcast. Conclude now invites final comments and a summary.')
        self.duo_status.setObjectName('status');self.duo_status.setWordWrap(True);layout.addWidget(self.duo_status)
        entry=QHBoxLayout();layout.addLayout(entry);entry.addWidget(QLabel('Topic'))
        self.topic=QLineEdit();self.topic.setMaxLength(600)
        self.topic.setPlaceholderText('Could cities run entirely on renewable energy?')
        entry.addWidget(self.topic,1)
        self.begin=QPushButton('Start podcast');self.begin.setObjectName('talk');entry.addWidget(self.begin)
        self.conclude=QPushButton('Conclude now');entry.addWidget(self.conclude)
        self.conclude.setToolTip('End early with final comments and a recap within two minutes or the time left, whichever is shorter.')
        self.conclude.clicked.connect(self.wrap_up)
        self.halt=QPushButton('Stop');self.halt.setMinimumWidth(90);entry.addWidget(self.halt)
        self.halt.setStyleSheet('QPushButton:enabled{background:#883e4b;color:white}')
        self.begin.clicked.connect(self.start_discussion);self.topic.returnPressed.connect(self.start_discussion)
        self.halt.clicked.connect(self.stop_discussion)
        self.duo_lang.currentIndexChanged.connect(self.duo_defaults)

    def _sync_record_option(self):
        has_ff=bool(ffmpeg_path())
        if not has_ff:
            self.record_video.setChecked(False)
            self.record_video.setEnabled(False)
            self.record_video.setToolTip('Install FFmpeg on PATH to record YouTube-ready 1080p MP4 podcast videos.')
        elif self.text_only.isChecked():
            self.record_video.setEnabled(False)
            self.record_video.setToolTip('Turn off Text only to record a 1080p MP4 podcast video with avatars and audio.')
        else:
            self.record_video.setEnabled(not self.busy and not self.active)
            self.record_video.setToolTip('Record a YouTube-ready 1080p MP4 video (animated avatars, captions, waveform and studio audio) in '+str(self.export_folder))

    def _capture_recording_frame(self):
        if self.recorder is not None:
            self.recorder.capture(self.speakers)

    def _on_recording_saved(self,path,error):
        self.finalizing_recording=False
        self.controls()
        if error:
            self.duo_status.setText('Video save failed: '+error[:140])
            QMessageBox.warning(self,'Video recording failed',error)
        elif path:
            name=pathlib.Path(path).name
            self.duo_status.setText('YouTube MP4 saved   ·   '+name)
            self.duo_status.setToolTip(path)
        if self.closing_window and self.discussion is None:
            QTimer.singleShot(0,self.close)

    def folder_hint(self):
        self.markdown.setToolTip('Save a readable, unencrypted copy of each discussion, including its transcript, in '+str(self.export_folder))
        self.choose_folder.setToolTip('Choose the export folder for Markdown and MP4 recordings. Current folder: '+str(self.export_folder))
        self.open_folder.setToolTip(str(self.export_folder))
        if hasattr(self,'record_video'):self._sync_record_option()

    def pick_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Choose a folder for readable Markdown copies',
            str(self.export_folder if self.export_folder.is_dir() else pathlib.Path.home()))
        if folder:
            self.export_folder=pathlib.Path(folder)
            self.settings.setValue('discussionFolder',str(self.export_folder))
            self.markdown.setChecked(True)
            self.folder_hint()
            self.duo_status.setText('Markdown copies will be saved in '+str(self.export_folder))

    def open_discussions(self):
        try:
            self.export_folder.mkdir(parents=True,exist_ok=True)
            os.startfile(str(self.export_folder))
        except OSError as error:
            QMessageBox.warning(self,'Could not open folder',str(error))

    def shuffle_panel(self):
        if self.busy or self.active:return
        previous=self.panel.order[:2]
        while self.panel.order[:2]==previous:self.panel=discussion.Panel()
        for i,face in enumerate(self.speakers):
            face.set_identity(self.panel.order[i])
        self.highlight()
        self.stage.horizontalScrollBar().setValue(0)
        self.duo_status.setText('New panel ready. Each participant keeps the same identity throughout the discussion.')

    def panel_size(self):
        seats=list(range(int(self.agents.currentText())))
        if self.moderated.isChecked():seats.append(discussion.MOD)
        self.visible_seats=seats
        columns=2 if len(seats)<=4 else 3 if len(seats)<=6 else 4
        for i,card in enumerate(self.cards):
            self.speakers[i].setMinimumSize(145 if columns>=3 else 170,98 if len(seats)>6 else 116)
            self.camera_grid.removeWidget(card)
            card.setVisible(i in seats)
        for n,i in enumerate(seats):
            if len(seats)==3:
                # One wide camera with a pair of smaller guest cameras beside it.
                if n==0:self.camera_grid.addWidget(self.cards[i],0,0,2,1)
                else:self.camera_grid.addWidget(self.cards[i],n-1,1)
            else:
                row,col=divmod(n,columns)
                self.camera_grid.addWidget(self.cards[i],row,col)
        for i in range(4):
            weight=(7,4,0,0)[i] if len(seats)==3 else int(i<columns)
            self.camera_grid.setColumnStretch(i,weight)
            self.camera_grid.setRowStretch(i,int(i*columns<len(seats)))

    def pick_time(self,index):
        if index<5:self.duration.setValue([0,15,30,60,120][index])
        else:self.duration.setFocus();self.duration.selectAll()

    def show_time(self):
        self.motion_status.setText(animation.status())
        session=self.discussion
        if session and session.finish.is_set():self.conclude.setEnabled(False)
        if session and session.deadline:
            seconds=max(0,math.ceil(session.remaining()))
            self.clock.setText(f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02} left')
        elif session and self.started_at:
            elapsed=int(time.monotonic()-self.started_at)
            self.clock.setText(f'{elapsed//3600:02}:{elapsed//60%60:02}:{elapsed%60:02}')
        else:self.clock.setText('')

    def wrap_up(self):
        if self.discussion:
            self.discussion.request_finish()
            self.conclude.setEnabled(False)
            self.duo_status.setText('Finishing this turn, then inviting everyone’s final comments…')

    def show_history(self):
        dialog=QDialog(self);dialog.resize(910,580);dialog.setWindowTitle('Discussion history · This PC')
        layout=QVBoxLayout(dialog)
        search=QLineEdit();search.setPlaceholderText('Search topics, transcripts and summaries')
        layout.addWidget(search)
        row=QHBoxLayout();layout.addLayout(row,1)
        sessions=QListWidget();row.addWidget(sessions,2)
        view=QTextBrowser();row.addWidget(view,4)
        bottom=QHBoxLayout();layout.addLayout(bottom)
        reuse=QPushButton('Use topic');remove=QPushButton('Delete session')
        export=QPushButton('Export .md…')
        bottom.addWidget(reuse);bottom.addWidget(export);bottom.addStretch();bottom.addWidget(remove)
        keys=[]
        def select(index):
            view.clear()
            valid=0<=index<len(keys)
            reuse.setEnabled(valid and not self.busy)
            remove.setEnabled(valid and not self.busy)
            export.setEnabled(valid and not self.busy)
            if not valid:return
            records=self.archive.read(keys[index][0])
            final=[line for _,label,line in records if label.startswith('Final summary')]
            if final:self.append('Final summary',final[-1],view)
            for stamp,label,line in records:
                if not label.startswith('Final summary'):self.append(stamp+'   '+label,line,view)
            view.moveCursor(QTextCursor.Start)
        def refresh():
            sessions.clear();keys.clear()
            query=search.text().casefold().strip()
            for key,stamp,_,topic in self.archive.sessions():
                if query and query not in topic.casefold() and not any(query in t.casefold() for _,_,t in self.archive.read(key)):continue
                keys.append((key,topic));sessions.addItem(stamp+'\n'+topic[:80])
            if keys:sessions.setCurrentRow(0)
            else:select(-1);view.setPlainText('No matching discussions.' if query else 'No saved discussions yet.')
        def save_copy():
            key=keys[sessions.currentRow()][0]
            folder=QFileDialog.getExistingDirectory(dialog,'Export a readable Markdown copy',str(self.export_folder))
            if folder:
                try:path=self.archive.export(key,folder)
                except Exception as error:QMessageBox.warning(dialog,'Export failed',str(error))
                else:QMessageBox.information(dialog,'Markdown saved',str(path))
        export.clicked.connect(save_copy)
        def erase():
            if QMessageBox.question(dialog,'Delete discussion','Delete this session from History? Separate Markdown files will remain.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                self.archive.delete(keys[sessions.currentRow()][0]);refresh()
        def use():
            self.topic.setText(keys[sessions.currentRow()][1]);dialog.accept()
        delay=QTimer(dialog);delay.setSingleShot(True);delay.timeout.connect(refresh)
        search.textChanged.connect(lambda:delay.start(300))
        sessions.currentRowChanged.connect(select);remove.clicked.connect(erase);reuse.clicked.connect(use)
        refresh();dialog.exec();dialog.deleteLater()

    def change_mode(self,index):
        self.setWindowTitle('LocalVoice  ·  Expressive podcast studio' if index else 'LocalVoice  ·  Voice chat')
        self.pages.setCurrentIndex(index)
        self.shuffle.setVisible(bool(index))
        self.broadcast.setVisible(bool(index))
        self.studio_state()
        for item in (self.mem,self.clear,self.new):item.setVisible(not index)
        if index:
            self.topic.setFocus()

    def studio_state(self):
        active=self.discussion is not None
        self.studio_options.setVisible(not active)
        self.waveform.setVisible(active and self.discussion.voice)
        self.studio_body.setStretch(0,0 if active and not self.discussion.voice else 7)
        self.studio_body.setStretch(1,10 if active and not self.discussion.voice else 3)
        self.shuffle.setVisible(bool(self.mode.currentIndex()) and not active)
        self.begin.setVisible(not active)
        self.conclude.setVisible(active);self.halt.setVisible(active)
        self.topic.setReadOnly(active)
        self.topic.setStyleSheet('color:#fff;background:#151d27;font-weight:600' if active else '')
        self.panel_size()
        recording=self.recorder is not None
        self.broadcast.setText(('   ●   REC  ·  ON AIR   ' if recording else '   ●   ON AIR   ' if self.discussion.voice else '   ●   LIVE CHAT   ') if active else '   STANDBY   ')
        color='#ff6f7d' if recording else '#ff897f' if active else '#bac5cf'
        bg='#5a1f28' if recording else '#49272d' if active else '#25303b'
        self.broadcast.setStyleSheet(f'color:{color};background:{bg};border-radius:8px;font:bold 10pt "Segoe UI"')
        self.started_at=time.monotonic() if active else None

    def discussion_model_key(self):
        return 'discussionModelSi' if self.duo_lang.currentIndex() else 'discussionModelEn'

    def duo_defaults(self):
        name='gemma4:12b' if self.duo_lang.currentIndex() else 'qwen3.5:9b'
        saved=self.settings.value(self.discussion_model_key(),name)
        for choice in (saved,name):
            index=self.duo_model.findText(choice)
            if index>=0:
                self.duo_model.setCurrentIndex(index)
                return
        self.duo_model.setCurrentIndex(0)

    def highlight(self,current=None):
        self.waveform.name=self.panel.names[current] if current is not None else ''
        self.waveform.track=None
        if current is not None:
            if len(self.visible_seats)==3 and self.discussion and self.discussion.voice:
                # Switch the large camera on the handoff, never during a pause.
                guests=[seat for seat in self.visible_seats if seat!=current]
                for seat in self.visible_seats:self.camera_grid.removeWidget(self.cards[seat])
                self.camera_grid.addWidget(self.cards[current],0,0,2,1)
                for row,seat in enumerate(guests):self.camera_grid.addWidget(self.cards[seat],row,1)
                self.camera_grid.activate()
            self.stage.ensureWidgetVisible(self.cards[current],0,0)
        # Orient podcast listeners naturally toward the active speaker's screen position.
        speaker_x=None
        if current is not None and current in getattr(self,'visible_seats',[]):
            speaker_x=self.cards[current].geometry().center().x()
        for i,label in enumerate(self.labels):
            if i!=current:
                self.speakers[i].track=None
                if speaker_x is not None and i in getattr(self,'visible_seats',[]):
                    dx=speaker_x-self.cards[i].geometry().center().x()
                    self.speakers[i].set_look_target(-1 if dx<-25 else 1 if dx>25 else (1 if i%2 else -1))
                else:
                    self.speakers[i].set_look_target(0)
            else:
                self.speakers[i].set_look_target(0)
            color=self.panel.people[i].accent if i==current else '#afc0cc'
            self.speakers[i].active=current==i
            label.setText(('●  ' if current==i else '')+self.panel.names[i])
            label.setStyleSheet('background:transparent;font-size:13pt;font-weight:600;color:'+color)

    def start_discussion(self):
        if self.busy or self.active or not self.mode.currentIndex():return
        topic=self.topic.text().strip()
        if not topic:
            self.duo_status.setText('Enter a topic first.');self.topic.setFocus();return
        model=self.duo_model.currentText()
        if not model:
            self.duo_status.setText('Select an installed local model for the discussion.');return
        models=[model]*int(self.agents.currentText())
        self.discussion=discussion.Discussion(topic,models,'si' if self.duo_lang.currentIndex() else 'en',self.duo_web.currentText().lower(),
            model if self.moderated.isChecked() else None,
            self.duration.value(),self.archive,self.export_folder if self.markdown.isChecked() else None,voice=not self.text_only.isChecked(),panel=self.panel)
        self.listeners=Listeners(self.panel,len(models),self.moderated.isChecked())
        self.listener_track=None
        self.continuation=False
        for face in self.speakers:face.reset_feeling()
        self.panel_size()
        self.recorder=None
        if self.record_video.isChecked() and self.discussion.voice:
            try:
                self.recorder=PodcastRecorder(self.export_folder,topic,self.panel,self.visible_seats)
                self.record_timer.start(33)
            except Exception as exc:
                self.recorder=None
                QMessageBox.warning(self,'Video recording unavailable',str(exc))
        self.studio_state()
        self.stage.setVisible(self.discussion.voice)
        self.source_count=0;self.source_view.clear();self.sources_button.setEnabled(False);self.sources_button.setText('Sources')
        self.stage.horizontalScrollBar().setValue(0);self.stage.verticalScrollBar().setValue(0)
        self.dialogue.clear();self.duo_status.setToolTip('');self.duo_status.setText('Preparing the discussion…')
        self.busy=True;self.controls()
        session=self.discussion
        rec=self.recorder
        play_fn=(lambda audio,emit,stop,r=rec:discussion_playback(audio,emit,stop,on_audio=r.add_audio)) if rec is not None else discussion_playback
        self.run(lambda emit,stop:session.run(emit,stop,play_fn))

    def stop_discussion(self):
        if not self.discussion:return
        self.discussion.stop()
        self.halt.setEnabled(False);self.conclude.setEnabled(False);self.highlight()
        self.duo_status.setText('Stopped   ·   Saved turns are in History.' if self.discussion.key else 'Stopped before the discussion started.')

    def listen_to(self,side,track):
        if not track:return
        frames,start=track
        delivery=getattr(frames,'delivery',None)
        if not delivery:return
        if self.listener_track is frames:return  # Device reconnection
        self.listener_track=frames
        listeners=self.listeners
        cues=listeners.cues(side,*delivery,self.discussion.contexts,self.continuation)
        duration=len(frames)/50
        def respond(seat,signal,attention):
            if self.listener_track is not frames or self.discussion is None:return
            if self.discussion.cancelled.is_set():return
            state=listeners.state[seat]
            self.speakers[seat].feeling=state.hear(signal,attention)
            if seat!=side:
                if signal>=.18:self.speakers[seat].trigger_gesture('nod')
                elif signal<=-.18:self.speakers[seat].trigger_gesture('shake')
        for fraction,seat,signal,attention in cues:
            delay=min(duration-.04,fraction*duration+.14+(self.panel.order[seat]%5)*.055)
            QTimer.singleShot(max(0,round(1000*(start+delay-time.monotonic()))),
                lambda i=seat,v=signal,a=attention:respond(i,v,a))

    def receive_discussion(self,event,value):
        if event=='status':self.duo_status.setText(value)
        if event=='phase':
            self.conclude.setEnabled(False)
            self.append(value,'',self.dialogue)
        if event=='sources':
            side,count,notice=value
            self.source_count+=1
            self.sources_button.setEnabled(True)
            self.sources_button.setText('Sources  ·  '+str(self.source_count))
            self.append('Sources',f'Turn {count}   ·   {self.discussion.panel.names[side]}\n'+notice,self.source_view)
        if event=='line':
            self.continuation=False
            side,text,count=value
            if self.discussion.voice:self.highlight(side)
            if self.recorder is not None:self.recorder.set_speaker(side,text,append=False)
            name=self.discussion.panel.names[side]
            self.duo_status.setText('Turn '+str(count)+'   ·   '+name+(' is speaking' if self.discussion.voice else '   ·   Text only'))
            self.append(name,text,self.dialogue)
        if event=='continuation':
            self.continuation=True
            side,text=value
            self.highlight(side)
            if self.recorder is not None:self.recorder.set_speaker(side,text,append=True)
            cursor=self.dialogue.textCursor()
            cursor.movePosition(QTextCursor.End)
            cursor.movePosition(QTextCursor.PreviousCharacter,QTextCursor.MoveAnchor,2)
            cursor.insertText(' '+text,QTextCharFormat())
            cursor.movePosition(QTextCursor.End)
            self.dialogue.setTextCursor(cursor);self.dialogue.ensureCursorVisible()
        if event=='animate':
            side,track=value
            self.listen_to(side,track)
            self.speakers[side].track=track
            self.waveform.track=track
            if self.recorder is not None:self.recorder.set_waveform(track)
            if track is not None:self.duo_status.setToolTip('')
        if event=='audio_unavailable':
            self.duo_status.setText('Audio unavailable · Continuing in text and retrying next turn. Check Windows sound output.')
            self.duo_status.setToolTip(value)
        if event=='rest':
            self.listener_track=None
            self.highlight()
            if self.recorder is not None:
                self.recorder.set_speaker(None)
                self.recorder.set_waveform(None)
        if event=='exported':
            outcome,path=value
            self.duo_status.setText(outcome+'   ·   Saved '+pathlib.Path(path).name)
            self.duo_status.setToolTip(path)
        if event=='export_error':
            self.duo_status.setText('Markdown save failed. Retry from History.')
            QMessageBox.warning(self,'Markdown save failed','Your discussion is in History. Choose Export .md to retry.\n'+value)
        if event=='error':self.duo_status.setText('Discussion error. '+value[:180])
        if event=='done':
            self.stage.show()
            self.listener_track=None
            for face in self.speakers:face.reset_feeling()
            self.record_timer.stop()
            rec=self.recorder
            self.recorder=None
            self.discussion=None;self.studio_state();self.highlight();self.busy=False;self.controls()
            if rec is not None:
                self.finalizing_recording=True
                self.controls()
                self.duo_status.setText('Finalizing YouTube MP4 video…')
                def _finalize(r=rec):
                    try:
                        saved=r.finish()
                        self.events.recorded.emit(str(saved),'')
                    except Exception as err:
                        self.events.recorded.emit('',str(err))
                threading.Thread(target=_finalize,daemon=True,name='podcast-mux').start()
            elif self.closing_window:QTimer.singleShot(0,self.close)

    def _avatar_accent(self,index=None):
        idx=self.avatar.currentIndex() if index is None else index
        return PEOPLE[idx].accent if 0<=idx<len(PEOPLE) else '#f3b886'

    def _avatar_label(self):
        return self.avatar.currentText() or 'Ava'

    def _apply_avatar_visuals(self,index):
        if index<0:return
        name=self.avatar.itemText(index) or 'Ava'
        accent=self._avatar_accent(index)
        self.face.accent=accent
        self.companion_name.setText(name)
        self.companion_meta.setText(COMPANION_NOTES.get(name,'Local voice companion'))
        self.text.setPlaceholderText(f'Message {name}…')
        self.log.setPlaceholderText(
            f'ආයුබෝවන්!  ·  Say hello to {name}\n\nPress Start voice to talk naturally, or type below. Everything stays private on your PC.'
        )
        for i,btn in enumerate(self.avatar_buttons):
            selected=i==index
            btn.setProperty('selected',selected)
            btn.setStyleSheet(f'QToolButton{{border:2px solid {accent};background:#272f40;border-radius:13px;padding:2px}}' if selected else '')
            btn.style().unpolish(btn);btn.style().polish(btn)

    def _set_presence(self,state):
        styles={
            'ready':('●  Ready','#1c272b','#82dfc1'),
            'listening':('●  Listening','#1b2f2d','#7ee0c2'),
            'thinking':('●  Thinking','#2b2620','#f3c68f'),
            'speaking':('●  Speaking','#302420',self._avatar_accent()),
            'connecting':('●  Starting','#212734','#9fb0c9'),
        }
        text,bg,fg=styles.get(state,styles['ready'])
        self.presence_pill.setText(text)
        self.presence_pill.setStyleSheet(
            f'font-size:9pt;font-weight:600;padding:4px 11px;border-radius:11px;background:{bg};color:{fg}'
        )
        self.face.listening_live=self.active and not self.busy
        self.face.thinking_live=(state=='thinking')
        if state=='thinking' and self.face.gesture is None:
            self.face.trigger_gesture('think')

    def change_avatar(self,index):
        if index<0:return
        self.settings.setValue('voiceAvatar',self.avatar.currentText())
        self.face.set_identity(index)
        self._apply_avatar_visuals(index)
        self._set_presence('speaking' if self.face.active else 'listening' if self.active else 'ready')
        self.icon=self.face.camera
        self.setWindowIcon(QIcon(self.icon))
        self.face.update()

    def language(self):return 'si' if self.lang.currentIndex() else 'en'

    def on_model_picked(self,_index=None):
        self.settings.setValue('model'+self.language(),self.model.currentText())
        self.warm_voice()

    def choose(self):
        self.settings.setValue('language',self.lang.currentIndex())
        default='gemma4:12b' if self.language()=='si' else 'qwen3.5:9b'
        self.model.setCurrentText(self.settings.value('model'+self.language(),default))

    def warm_voice(self):
        if self.mode.currentIndex()!=0 or self.discussion is not None:return
        lang=self.language()
        model=self.model.currentText()
        key=(lang,model)
        if key in self._warmed:return
        self._warmed.add(key)
        def _warm():
            try:
                core.worker(lang,None)
                if model:
                    core.verify_local_model(model)
                    core.ollama('chat',dict(model=model,messages=[],keep_alive='20m',stream=False,options=dict(num_ctx=8192)))
            except Exception:
                self._warmed.discard(key)
        threading.Thread(target=_warm,daemon=True).start()

    def controls(self):
        idle=not self.active and not self.busy and not self.finalizing_recording
        for w in [self.avatar,self.lang,self.model,self.web,self.new,self.clear,self.test,self.text,self.submit,*self.avatar_buttons]:
            w.setEnabled(idle)
        for widget in [self.mode,self.shuffle,self.begin,self.duo_lang,self.duo_web,self.agents,self.moderated,self.duration,self.length,self.text_only,self.markdown,self.choose_folder,self.duo_model]:
            widget.setEnabled(idle)
        self._sync_record_option()
        self.topic.setEnabled(idle or self.discussion is not None)
        self.conclude.setEnabled(self.discussion is not None)
        self.halt.setEnabled(self.discussion is not None)
        self.interrupt.setEnabled(self.busy)
        self.talk.setEnabled(self.active or idle)
        self.talk.setText('End voice' if self.active else 'Start voice')
        self.talk.setProperty('live',bool(self.active))
        self.talk.style().unpolish(self.talk);self.talk.style().polish(self.talk)
        self.face.listening_live=self.active and not self.busy
        if not self.busy:
            self._set_presence('listening' if self.active else 'ready')
        self.refresh_notes()

    def refresh_notes(self):
        self.mem.setText('Memory  ·  '+str(core.memory.count())+('  !' if core.note_error else ''))
        self.mem.setToolTip(core.note_error or 'Number of summary notes. Earlier exchanges are listed separately.')

    def reset(self):
        self.recent=[];self._stream_pos=None;self._stream_speaker=None;self.log.clear()
        name=self._avatar_label()
        self.log.setPlaceholderText(
            f'ආයුබෝවන්!  ·  Say hello to {name}\n\nPress Start voice to talk naturally, or type below. Everything stays private on your PC.'
        )

    def _insert_voice_block(self,cursor,label,text,streaming=False):
        is_user=label=='You'
        is_source=label=='Sources'
        display=self._avatar_label() if label=='LocalVoice' else label
        color='#82dfc1' if is_user else '#96b8e0' if is_source else self._avatar_accent()
        bg=QColor('#1c2733') if is_user else QColor('#1a212e') if is_source else QColor('#222736')

        block=QTextBlockFormat()
        block.setBackground(bg)
        block.setLineHeight(138,QTextBlockFormat.ProportionalHeight.value)
        block.setTopMargin(8)
        block.setBottomMargin(10)
        block.setLeftMargin(12 if not is_user else 26)
        block.setRightMargin(26 if not is_user else 12)
        if cursor.position()>0:cursor.insertBlock(block)
        else:cursor.setBlockFormat(block)

        fmt=QTextCharFormat()
        fmt.setForeground(QColor(color))
        fmt.setFontWeight(QFont.DemiBold)
        fmt.setFontPointSize(9.5)
        cursor.insertText(display,fmt)

        meta=QTextCharFormat()
        meta.setForeground(QColor('#768399'))
        meta.setFontPointSize(8.5)
        stamp='  ·  typing…' if streaming else '  ·  '+datetime.now().strftime('%H:%M')
        cursor.insertText(stamp+'\u2028',meta)

        lines=text.splitlines() or ['']
        for idx,line in enumerate(lines):
            bfmt=QTextCharFormat()
            bfmt.setForeground(QColor('#eef2f8'))
            bfmt.setFontPointSize(11)
            if is_source and line.startswith(('https://','http://')):
                bfmt.setAnchor(True);bfmt.setAnchorHref(line);bfmt.setFontUnderline(True)
                bfmt.setForeground(QColor('#82dfc1'))
            cursor.insertText(line+('\u2028' if idx<len(lines)-1 else ''),bfmt)

    def _update_stream_reply(self,text):
        if not text:return
        cursor=self.log.textCursor()
        if self._stream_pos is None:
            cursor.movePosition(QTextCursor.End)
            self._stream_pos=cursor.position()
            self._stream_speaker=self._avatar_label()
        else:
            cursor.setPosition(self._stream_pos)
            cursor.movePosition(QTextCursor.End,QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
        self._insert_voice_block(cursor,'LocalVoice',text,streaming=True)
        self.log.setTextCursor(cursor);self.log.ensureCursorVisible()

    def append(self,label,text,view=None):
        if view is None:view=self.log
        cursor=view.textCursor()
        if view is self.log:
            if label=='LocalVoice' and self._stream_pos is not None:
                cursor.setPosition(self._stream_pos)
                cursor.movePosition(QTextCursor.End,QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                self._stream_pos=None
                self._stream_speaker=None
            else:
                cursor.movePosition(QTextCursor.End)
            self._insert_voice_block(cursor,label,text,streaming=False)
            view.setTextCursor(cursor);view.ensureCursorVisible()
            return
        cursor.movePosition(QTextCursor.End)
        fmt=QTextCharFormat()
        color='#8cdec9' if label=='You' else '#9bc9f3'
        if view is self.dialogue and label in self.panel.names:
            color=self.panel.people[self.panel.names.index(label)].accent
        fmt.setForeground(QColor(color))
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
            self.duo_model.addItems(value)
            self.duo_defaults()
            self.model.addItems(value);self.choose()
            if not value:self.status.setText('No local models installed.')
        if event=='status':
            self.status.setText(value)
            low=value.lower()
            if 'speak' in low:self._set_presence('speaking')
            elif 'listen' in low:self._set_presence('listening')
            elif any(k in low for k in ('think','transcrib','read','prepar')):self._set_presence('thinking')
            elif 'connect' in low:self._set_presence('connecting')
        if event=='play':
            self.face.track=value;self.face.active=value is not None
            if value is not None:self._set_presence('speaking')
        if event=='LocalVoiceStream':
            self._update_stream_reply(value)
        if event=='error':
            self._stream_pos=None;self._stream_speaker=None
            self.status.setText(value[:190]);self.close_mic()
        if event in ('You','LocalVoice','Sources'):
            if event!='Sources':
                self.recent=(self.recent+[dict(role='user' if event=='You' else 'assistant',content=value)])[-6:]
            self.append(event,value)
            self.controls()
        if event=='done':
            self._stream_pos=None;self._stream_speaker=None
            self.busy=False;self.face.track=None;self.face.active=False;self.controls()
            if self.active:self.status.setText(f'Listening to you  ·  Speak, then pause')
            elif self.status.text() in ('Speaking…','Connecting to Ollama…','Thinking locally…','Transcribing…','Reading web pages…','Preparing speech…'):
                self.status.setText('Ready  ·  Microphone off')

    def send(self):
        if self.busy or self.active:return
        text=self.text.text().strip()
        if text:self.text.clear();self.turn(text)

    def preview(self):self.turn(sample=True)

    def turn(self,text='',pcm=None,sample=False):
        self.busy=True;self._stream_pos=None;self._stream_speaker=None
        self.controls();self.level.setValue(0);self._set_presence('thinking')
        lang=self.language();model=self.model.currentText();web=self.web.currentText().lower()
        history=self.recent[:]
        speaker=self.avatar.currentIndex()
        if speaker==len(PEOPLE):speaker=0  # Original portrait used Maya's voice.
        use_cue=pcm is not None and self.cues.isChecked()
        if use_cue:
            self.face.nod_start=time.monotonic()
            self.face.trigger_gesture('nod',duration=1.0)
        def job(emit,stop):
            cue=None
            q=text
            if sample:
                answer='ආයුබෝවන්! අපි සිංහලෙන් කතා කරමු.' if lang=='si' else f'Hi! I’m {self._avatar_label()}. How is your day going?'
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
                                audio=cues.avatar_clip(clip,speaker,lambda phrase:voice_chat.synthesize(lang,speaker,phrase))
                                if ready.is_set() or stop.is_set():return
                                self.last_clip=clip.name
                                self.last_cue=time.monotonic()
                                playback(audio,emit,stop,True)
                            except (OSError,sd.PortAudioError,wave.Error,ValueError):
                                pass
                        cue=threading.Thread(target=acknowledge,daemon=True)
                        cue.start()
                def speak(audio,sentence,continuation=False):
                    if cue:cue.join()
                    if not stop.is_set():
                        voice_playback(audio,emit,stop,delivery=(sentence,q,''),continuation=continuation)
                request=dict(action='chat',text=q,lang=lang,model=model,web=web,history=history)
                voice_chat.respond(request,speaker,emit,stop,ready,speak)
                return
            emit('status','Preparing speech…')
            audio=voice_chat.synthesize(lang,speaker,answer)
            if audio and not stop.is_set():voice_playback(audio,emit,stop,delivery=(answer,'',''))
        self.run(job)

    def cancel(self):
        self.gen+=1;self.stop_event.set();self.stop_event=threading.Event()
        self._stream_pos=None;self._stream_speaker=None
        self.face.track=None;self.face.active=False;self.busy=False;self.controls()
        self.status.setText('Listening to you  ·  Speak, then pause' if self.active else 'Ready  ·  Microphone off')

    def close_mic(self):
        self.active=False
        self.face.listening_live=False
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
            self.warm_voice()
            self.mic.start();self.active=True;self.controls();self.status.setText('Listening to you  ·  Speak, then pause')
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
            # 50 ms blocks. Give hesitant or very short utterances extra pause time.
            elif self.quiet>=(10 if self.loud>=10 else 14) or len(self.buffers)>=600:
                pcm=np.concatenate(self.buffers).tobytes()
                self.buffers=[];self.loud=self.quiet=0;self.frames=queue.Queue(40)
                self.turn(pcm=pcm);return

    def closeEvent(self,event):
        if self.discussion or self.finalizing_recording:
            self.closing_window=True
            if self.discussion:self.stop_discussion()
            event.ignore()
            return
        animation.close()
        self.close_mic();self.stop_event.set()
        for p in list(core.processes.values()):
            if p.poll() is None:p.terminate()
        event.accept()


if __name__=='__main__':
    import atexit, ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('LocalVoice.Windows')
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
        atexit.register(ctypes.windll.winmm.timeEndPeriod,1)
    except OSError:pass
    app=QApplication(sys.argv)
    app.setApplicationName('LocalVoice')
    window=Window()
    if '--discussion' in sys.argv:window.mode.setCurrentIndex(1)
    window.show()
    animation.start()
    sys.exit(app.exec())
