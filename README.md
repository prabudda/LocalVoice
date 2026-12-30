# LocalVoice

## Windows application

Double-click **LocalVoice** on the Windows desktop, or use **LocalVoice Windows.cmd** in the project. The Qt application uses the app-local Python runtime, native widgets and Windows audio. It opens no browser, uses no HTML client and starts no web server. Ollama must be running on 127.0.0.1 port 11434.

Choose **English** or **සිංහල · Sinhala**. Use **Test voice** to preview the selected language. **Start voice** listens until you pause and returns to listening after each reply. **Interrupt** stops the turn. **End voice** releases the microphone. Typed messages also receive spoken replies. The illustrated face estimates mouth shape from sound energy and frequency bands. It does not perform exact phoneme alignment.

Language, model and Web preferences persist using Windows user settings. The default models are qwen3.5:9b for English and gemma4:12b for Sinhala when installed. Only models available on your PC appear in the list.

## Conversation mode

Use the mode selector beside LocalVoice and choose **Conversation mode**. End any active voice session first. Set the language and the model under each speaker, enter a topic, then press **Start discussion** or Enter. **Stop** interrupts playback and cancels the next turn. Switch back to **Voice chat** to resume your own chat.

Maya explores the topic and Tara tests ideas against practical examples. Each sees its own prior lines as assistant turns. They can share a loaded model while keeping separate roles and contexts. Defaults are Qwen 9B for English and Gemma 12B for Sinhala when installed. Picking different models can slow turns if both do not fit in memory. English uses two Kokoro voices. Sinhala uses the installed Piper voice with a different pitch and pace for Tara.

The discussion has no turn or time limit. It runs until Stop, window closure or an error. One turn is prepared ahead while the other is playing. The topic and last ten turns go to Ollama, and the visible transcript is capped at 600 text blocks. The microphone, personal memory and desktop tools stay out of these discussions.

Choose **Web** before starting. **Auto** checks time-sensitive topics, URLs and follow-up questions. Either speaker may also request search keywords for a missing fact. **Always** requests research on each turn, subject to duplicate suppression. **Off** keeps the discussion offline. This setting is separate from ordinary voice chat. Search providers can receive the topic, a generated question, or search terms. Sinhala queries may be translated locally. Avoid private topics with web access enabled.

Both speakers share the last two sets of page excerpts for up to five minutes. Identical queries are suppressed for 90 seconds. The **Sources** counter shows lookup attempts. Open the panel to see the initiating speaker, turn, retrieval time, search query, publication details when available, clickable links and failures. Stop cancels active research. Offline or blocked pages do not end the discussion. Check source dates and relevance before relying on a generated statement.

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
