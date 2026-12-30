# LocalVoice

## Windows application

Double-click **LocalVoice** on the Windows desktop, or use **LocalVoice Windows.cmd** in the project. The Qt application uses the app-local Python runtime, native widgets and Windows audio. It opens no browser, uses no HTML client and starts no web server. Ollama must be running on 127.0.0.1 port 11434.

Choose **English** or **සිංහල · Sinhala**. Use **Test voice** to preview the selected language. **Start voice** listens until you pause and returns to listening after each reply. **Interrupt** stops the turn. **End voice** releases the microphone. Typed messages also receive spoken replies. The native app uses locally stored photographic portraits of fictional presenters. With **Neural animation** enabled, the app uses the actual speech waveform to generate expressions, lip shapes, jaw and head motion locally. Each presenter has a different range of brow, cheek and head movement. Speaking agents can add a silent delivery cue, which is removed before speech and archiving. English and Sinhala phrase cues, topic, pauses and syllable emphasis shape the performance. Listeners carry their own expressions between turns, including while blinking. The renderer uses optical flow to fill short gaps between neural frames, targeting 50 fps for the active speaker. Timing and expression are estimates. Under load the renderer skips late frames to keep up with the voice.

The **Neural animation · Mesh** indicator means that the renderer loaded per-presenter measurements. The installer uses [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/python) once on the twelve fictional portraits in `studio.png`. The local cache at `speech/studio/calibration.json` contains eye, brow, mouth and face measurements and a hash of the sheet. No webcam or live face tracking is used. The calibration model runs in a separate setup process and does no work during conversations. After replacing the portrait sheet, rerun `./speech/python/python.exe calibrate_faces.py` and restart the app. If measurements are missing or the sheet has changed, generic animation remains available.

### Optional NVIDIA facial animation

From the project folder, run `./speech/python/python.exe install_animation.py` once to install the isolated renderer and build the optimized graph. This downloads about 910 MB of [LivePortrait and JoyVASA models](https://huggingface.co/talkyon/scribis_models/tree/f567da0a86b57301dea69c4dcaea398771e431d5/avatar/onnx) and a 3.8 MB MediaPipe model and checks their SHA-256 hashes. Use `--verify` to check existing model files offline. The renderer requires compatible NVIDIA drivers, CUDA 13 and cuDNN 9 DLLs on PATH or in a folder specified by `LOCALVOICE_CUDA_BIN`. It can also reuse the local LocalVoiceAgent PyTorch libraries. Restart LocalVoice after setup. If the GPU worker cannot start, the app uses **Portrait mode** and speech continues. Check `speech/studio/renderer.log` for startup errors.

Language, model and Web preferences persist using Windows user settings. The default models are qwen3.5:9b for English and gemma4:12b for Sinhala when installed. Only models available on your PC appear in the list.

### Optional AVTR-1 motion adapter for Windows (experimental)

This adapter uses the [AVTR-1 motion model](https://github.com/avaturn-live/avtr-1) through a separate low-priority CPU process. It keeps the original GPU renderer and lip sync. It sends the current PCM as self speech for the speaker and as peer speech for a single listening pass. Other listeners share the motion timing, with individual delays and emotions. This is an experimental Windows adapter, not the upstream Linux TensorRT renderer. No hosted inference or webcam is used.

**Motion only** is available with just the official `avtr1.scripted.pt`. In the PyTorch environment run `python avtr_worker.py --prior` and restart. AVTR-1 generates a local trajectory for each portrait with audio guidance disabled. During playback LocalVoice matches movement speed to the speech envelope and blends individual listener tracks. This mode does not use HuBERT or infer listener emotions from sound.

1. Install the normal local animation stack first. Review the [model access terms](https://huggingface.co/avaturn-live/avtr-1) and, if you agree, obtain the two official files from [build_artifacts](https://huggingface.co/avaturn-live/avtr-1/tree/4c9bd5550f2617d0409ac602f75378502f675731/build_artifacts). Use trusted files only. TorchScript loads executable model code.
2. Place `avtr1.scripted.pt` and `hubert-lbs-avtr1.onnx` in Downloads or `speech/studio/avtr1/`. Run **Enable AVTR-1.cmd**. It uses the local Python environment in `Documents/LocalVoiceAgent/.venv` or the interpreter specified by `LOCALVOICE_AVTR_PYTHON` with PyTorch, NumPy and ONNX Runtime. No model files are bundled. Setup verifies both file sizes and the pinned Hugging Face SHA-256 digests before loading either model.
3. Setup measures the time needed to generate 200 ms of speaker and listener motion. If the 95th percentile exceeds 160 ms, setup builds a motion library from the app's local synthetic acknowledgement clips. This takes several minutes. Restart LocalVoice after setup.
4. **AVTR-1 cached** means the app matches each speech segment's loudness and pauses against 12 precomputed paired movements and blends transitions. This uses no live AVTR-1 inference. **AVTR-1 ready** indicates live inference. In either mode the native renderer still handles lip sync and contextual expressions. Missing or late motion falls back to native animation. Check `speech/studio/avtr1/worker.log` for errors. To deactivate, run `./speech/python/python.exe avtr_worker.py --disable` and restart.

## Podcast studio

In the Windows app, end any active voice chat and choose **Podcast studio**. Select **2–10 agents**, the language, and one local Ollama model from **Shared model**. The studio remembers your choice for each language. Scroll sideways to see the full panel. Enter a topic and press **Start discussion**. The microphone remains off.

Each presenter has a separate listening mood for the current discussion. The app uses English and Sinhala feedback, names, direct replies and overlap with the presenter’s own recent statements to estimate which person is being supported or challenged. A repeated objection has a stronger effect than an isolated disagreement. Later encouragement can soften it. These estimates run locally without another model call and reset at the next session. They can miss indirect feedback or sarcasm.

The optional command `./speech/python/python.exe neural_studio.py --cache-listeners` pre-renders about 194 MiB of reusable listening poses on the local GPU. The cache contains only the fictional presenters and their fixed poses. Without it, the renderer builds poses in memory when idle. Use `./speech/python/python.exe test_listeners.py --cache` to verify the cache and reactions.

While one speaker talks, the studio prepares up to two upcoming turns in order. When the next reply is still being written, a completed first sentence can play while the voice worker prepares the rest. Stop and Conclude discard unsaid drafts. The closing round overlaps final comments with playback. The first response, web lookups, longer moderator checks and large models that use CPU memory can still take time.

Each speaker has a role and a separate bounded history of its own exchanges. Speakers hear the intervening public statements, including any moderator intervention. All speakers and the moderator use the same loaded model. The app shuffles the speakers on launch. Every panel has a mix of men and women with the counts differing by at most one. **Shuffle panel** changes the people and their conversational preferences before a session while keeping the shared model selected. The moderator is separate.

The panel uses 11 English Kokoro voices and two Sinhala Piper voices with small individual pitch and pace changes. For an existing installation, run `.\speech\python\python.exe install_si.py` once to add the male Sinhala voice. Both voices run locally. The [male Sinhala voice](https://huggingface.co/intellisr/sinhala-tts-piper-v1) was trained by Intellisr with the Access to Success Organization dataset and recordings by Ashoka Weerawardhana. The model is downloaded separately under the terms on its model card.

Each speaker has an independent role and a randomly assigned emphasis, such as long-term costs or testing an assumption. Suggesting a direct opening or acknowledging an earlier point has a small statistical variation across speakers, inspired by [Leaper and Ayres](https://pubmed.ncbi.nlm.nih.gov/18453467/). Individual differences dominate. Speaking pace also varies slightly with the conversation partner. These are fictional character choices. Gender never sets a speaker's position or vote.

Speakers can call on each other in English or Sinhala. For example, “Nina, what do you think?” gives Nina the next reply. A reference such as “Nina mentioned costs” normally leaves the floor open. Open questions favor quieter participants and vary the order among equally active speakers. The app tracks who actually spoke, including people who have waited through a long exchange. After a pair dominates five turns, another participant gets a chance. With moderation enabled, the host invites that speaker by name and may intervene sooner if the exchange is repeating. With moderation off, the handoff is silent.

- **Text only** puts every contribution in the shared chat and skips speech synthesis, animation and audio playback. Choose it before starting. Model selection, research, moderation, voting, History and Markdown exports still work. The setting is remembered.
- **Moderator** is on by default. Uncheck it to run without the extra host. It periodically updates a running summary and checks for drift and repetition. It can interrupt with a focused question. With moderation off, the first speaker handles the final recap.
- **Duration** includes the closing round. Choose 15 or 30 minutes, one or two hours, enter a custom number of minutes, or use zero for unlimited. The timer starts after model validation. Timed discussions start the closing round automatically near the deadline.
- **Conclude now** starts the same closing round early, after the current turn. It allows up to two minutes, without extending a shorter deadline. The host announces the remaining time, invites each agent to give one final thought, and summarizes the core findings and open questions. With moderation disabled, the first speaker hosts. When time permits, each participant independently assesses the proposed conclusion. Unanimity requires every participant to agree. Slow models and short limits can leave some comments or votes missing. To fit the time remaining, some comments may appear only in chat and the spoken conclusion may be shorter than the saved summary.
- **Stop** and closing the window interrupt immediately. Previously logged turns remain available, without waiting for a summary.
- **History** searches saved topics, transcripts and summaries. Open an entry, reuse its topic for a new discussion, or delete that session. Each turn is logged as text when playback starts, so an interrupted line may include words you didn't hear. Sources, moderator notes, votes and final summaries are stored alongside the transcript. Audio is not recorded. Discussion records use separate encrypted rows in the Windows account's local memory database. They are excluded from personal chat recall and **Clear memory**. Use **Delete session** in History to erase them.

### Windows audio recovery

The app tries shared Windows audio (WASAPI), then DirectSound and the default PortAudio output if playback fails. If every attempt fails, the discussion continues in text at speaking pace and retries on the next turn. Check the selected Windows sound output if your monitor or headset disconnects. **Stop** and the discussion timer remain active during recovery.

### Markdown files

**Save .md** is on by default for new discussions. Select **Folder…** before starting to choose a destination. LocalVoice remembers your choice and otherwise uses `%USERPROFILE%\Documents\LocalVoice\Discussions`. **Open folder** takes you there in File Explorer. Files use the topic and local start time, for example `Weekend bus service - 2026-12-30 15-38-05.md`. Repeated topics get separate files.

The file includes the latest running notes, highlights from the remaining turns, the transcript and any available sources, votes and final summary. **Stop** and normal window closure save a partial record. Choose **Conclude** to let the speakers finish with a summary. For earlier sessions or failed exports, select a discussion in **History** and click **Export .md…**.

Markdown files are unencrypted. Anyone with access to the folder can read them. A folder synchronized by another app may send copies online. Deleting a session from History leaves its exported files in place.

### Discussion web access

Choose **Web** before starting. **Auto** checks time-sensitive topics, URLs and follow-up questions. Any participant may also request search keywords for a missing fact. **Always** requests research on each turn, subject to duplicate suppression. **Off** keeps the discussion offline. This setting is separate from ordinary voice chat. Search providers can receive the topic, a generated question, or search terms. Sinhala queries may be translated locally. Avoid private topics with web access enabled.

All speakers share the last two sets of page excerpts for up to five minutes. Identical queries are suppressed for 90 seconds. The **Sources** counter shows lookup attempts. Open the panel to see the initiating speaker, turn, retrieval time, search query, publication details when available, clickable links and failures. Stop cancels active research. Offline or blocked pages do not end the discussion. Check source dates and relevance before relying on a generated statement.

Run `.\speech\python\python.exe test_discussion.py` for a 100-turn simulation and a muted local two-speaker integration test. Add `--si` for Sinhala and `--web` for a live sources test. Run `test_discussion_web.py` for simulated research tests. The integration test uses the installed language models and speech engines.

## Persistent memory

The Windows and browser clients share %LOCALAPPDATA%\LocalVoice\memory.sqlite3. New conversations are not archived. In the background the selected local model extracts up to three short English notes from each user message. It prioritizes durable facts, preferences, projects and decisions. It can miss or misinterpret details. Saying "Remember that I prefer short answers" makes a preference explicit. Matching topics are updated. If extraction fails, no raw conversation is substituted. The Windows memory button shows an exclamation mark if an update fails.

- **Memory** counts summary notes. Open it to see them and earlier full exchanges preserved separately.
- **New chat** clears the current chat while keeping memory.
- **Clear memory** asks before erasing all notes and earlier exchanges. Other windows can still show old text until closed.

The latest six messages in the current session stay available as local context alongside saved memories selected by keyword and recency. The transcript is visible until cleared or closed. Stored text is protected using Windows DPAPI for this account. Programs running as you may be able to read it. The memory feature does not save recordings, web pages or source lists.

## Voice cues

The Windows face gives a small nod during transcription. Voice cues use the transcript to recognize searches, comparisons, planning and detailed analysis. Greetings, simple questions and unrecognized requests get no spoken filler. A cue plays only if the answer is still pending 0.85 to 1.4 seconds after transcription, with an 18-second cooldown between cues. The local rules do not call another model. A cue may finish while the reply is being synthesized. Typed messages and previews skip cues.

Turn off **Voice cues** to disable them. The Windows setting persists. Run prepare_cues.py after installing or updating the voices to generate the current clips. Missing clips are skipped. Run test_cues.py to test selection and timing with simulated voice turns.

## Web access

**Auto** detects search and current-information requests in English and Sinhala. **Always** sends every question to the reader, while **Off** keeps all questions local. Only the current search request or translated search keywords are used for discovery. Saved conversation history is never included in search requests. The local model can translate Sinhala search terms. The reader uses public feeds, search providers and up to four readable sources. Links and publication dates appear when available. Restricted, script-only and paywalled content may be unavailable. Check source relevance and dates. The Windows and browser clients do not execute Docker or shell commands.

## Setup on another Windows computer

Install Ollama and download a chat model first. From the project directory in PowerShell, run the following once.

```powershell
.\setup.ps1
.\neural.ps1
.\speech\python\python.exe install_si.py
.\speech\python\python.exe -m pip install --only-binary=:all: PySide6-Essentials==6.12.1 sounddevice==0.5.6
.\speech\python\python.exe prepare_cues.py
.\shortcut.ps1
```

These install the speech engines, language models and Qt libraries under speech/ and create the desktop shortcut. Run shortcut.ps1 again after moving the folder. The speech downloads include [Whisper Small Sinhala](https://huggingface.co/varuna2009/whisper-small-sinhala-onnx) and [Sinhala Piper](https://huggingface.co/chan4lk/piper-tts-sinhala).

For the optional browser interface run **Open LocalVoice.cmd**. Close old tabs and relaunch to load updated server code. The browser client defaults to Sinhala, uses loopback and requests microphone permission. The legacy C# build in build.cmd is separate and does not share persistent memory.

## Verification

Run `.\speech\python\python.exe test_memory.py` with qwen3.5:9b installed. It uses temporary data to exercise encrypted storage, retrieval of an older fact after a process restart and clearing across restarts.
