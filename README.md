# LocalVoice

## Windows application

Double-click **LocalVoice** on the Windows desktop, or use **LocalVoice Windows.cmd** in the project. The Qt application uses the app-local Python runtime, native widgets and Windows audio. It opens no browser, uses no HTML client and starts no web server. Ollama must be running on 127.0.0.1 port 11434.

Choose **English** or **සිංහල · Sinhala**. Use **Test voice** to preview the selected language. **Start voice** listens until you pause and returns to listening after each reply. **Interrupt** stops the turn. **End voice** releases the microphone. Typed messages also receive spoken replies. The illustrated face estimates mouth shape from sound energy and frequency bands. It does not perform exact phoneme alignment.

Language, model and Web preferences persist using Windows user settings. The default models are qwen3.5:9b for English and gemma4:12b for Sinhala when installed. Only models available on your PC appear in the list.

## Persistent memory

The Windows client and newly launched browser client share a memory database under %LOCALAPPDATA%\LocalVoice\memory.sqlite3. Completed exchanges are saved automatically with no age limit. Message text is protected with Windows DPAPI for the current Windows account. Other programs running as that user may be able to read it. Recordings, raw retrieved pages and source lists are not saved by this feature. The database is outside the repository.

- **Memory** shows the saved exchanges, newest first. Windows restores the latest six exchanges on startup.
- **New chat** clears the screen and retains memory.
- **Clear memory** asks for confirmation before deleting all stored exchanges in both languages. This also resets the current chat. Previously opened windows may still display old text until closed. It does not erase third-party logs, backups or settings.

Recent messages and older relevant exchanges are selected for the local model. Recall uses keyword matching, recency and preference cues. It is selective and may miss paraphrases or details in long conversations. Memory begins when the updated client is first used. Earlier unsaved sessions cannot be imported automatically.

## Web access

**Auto** detects search and current-information requests in English and Sinhala. **Always** sends every question to the reader, while **Off** keeps all questions local. Only the current search request or translated search keywords are used for discovery. Saved conversation history is never included in search requests. The local model can translate Sinhala search terms. The reader uses public feeds, search providers and up to four readable sources. Links and publication dates appear when available. Restricted, script-only and paywalled content may be unavailable. Check source relevance and dates. The Windows and browser clients do not execute Docker or shell commands.

## Setup on another Windows computer

Install Ollama and download a chat model first. From the project directory in PowerShell, run the following once.

```powershell
.\setup.ps1
.\neural.ps1
.\speech\python\python.exe install_si.py
.\speech\python\python.exe -m pip install --only-binary=:all: PySide6-Essentials==6.12.1 sounddevice==0.5.6
.\shortcut.ps1
```

These install the speech engines, language models and Qt libraries under speech/ and create the desktop shortcut. Run shortcut.ps1 again after moving the folder. The speech downloads include [Whisper Small Sinhala](https://huggingface.co/varuna2009/whisper-small-sinhala-onnx) and [Sinhala Piper](https://huggingface.co/chan4lk/piper-tts-sinhala).

For the optional browser interface run **Open LocalVoice.cmd**. Close old tabs and relaunch to load updated server code. The browser client defaults to Sinhala, uses loopback and requests microphone permission. The legacy C# build in build.cmd is separate and does not share persistent memory.

## Verification

Run `.\speech\python\python.exe test_memory.py` with qwen3.5:9b installed. It uses temporary data to exercise encrypted storage, retrieval of an older fact after a process restart and clearing across restarts.
