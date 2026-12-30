# LocalVoice

Windows voice chat with local Whisper.cpp transcription, Ollama inference and a persistent Kokoro neural voice (af_heart). Microphone capture pauses during replies while the device stays open to reduce Bluetooth profile changes. **Test** plays two local phrases without using the microphone. Click **Interrupt** to cut in.

## Install

1. Start Ollama with a downloaded model. The app expects 127.0.0.1 on port 11434 and prefers qwen3.5:9b.
2. In PowerShell from the project directory, run the following once.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\neural.ps1
.\build.cmd
```

These download Whisper, embedded Python, speech and search dependencies, and Kokoro assets under speech/. Building uses the Windows .NET Framework 4.8 compiler. Close the app before rebuilding.

3. Open VoiceChat.exe. Choose **Start voice**, speak English and pause for about 0.8 seconds. The green bar shows microphone level. Check the Windows default input and headset mute if it stays flat. Each turn is capped at 30 seconds. Typed prompts also get spoken answers.
4. **End voice** stops the session. **New chat** clears the transcript and context. Changing model also clears both.

Whisper Small English uses four decoding beams. For names or jargon, optionally create a local vocabulary.txt next to the app with up to 240 characters of comma-separated English hints. Hints can bias recognition, so remove unrelated terms. This file is excluded from Git.

## Tools and privacy

**Web** starts checked on each launch. Uncheck it to keep questions offline. Explicit search phrases and some timely topics such as weather or latest news send the current question (possibly with the search prefix stripped) to Bing, with DuckDuckGo, Yahoo and Startpage as fallbacks. Audio and previous turns stay on the computer. The reader opens public pages from search results, news feeds or pasted URLs and shows up to four numbered sources. For broad news it checks BBC and Guardian world feeds, or ABC and Guardian Australia for Australian coverage. It sends selected passages from those pages to the local model. Follow-ups can reuse the latest pages from memory. Check publication dates and sources. Login prompts, paywalls, script-only sites, PDFs and access blocks may prevent reading. The reader has no browser cookies and rejects local network addresses. The app does not send commands based on web results or model output.

Try these English requests:

- “Research the latest Australian news.”
- “Tell me more about the second article.”
- Paste a full https:// link and ask a specific question about the page.
- “Open Calculator.” or “Open Notepad.”
- “List Docker containers.” or “Show Docker images.”
- “Docker restart demo.” or “Stop Docker container demo.”

Docker requires the standard system installation of Docker Desktop and the desktop-linux context. Start, stop and restart require confirmation of the exact command. For punctuation in a container name use typed input. Commands are matched against a fixed list. Arbitrary shell commands, file editing and container creation are unavailable.

The transcript is held in memory. Up to six prior exchanges go to local Ollama. Audio travels through memory and private pipes. Ollama and Windows manage their own diagnostics. Ollama preloads the selected model for 20 minutes. Replies stream to the screen and Kokoro starts synthesizing at phrase boundaries.

## Smoke test

Run `Start-Process .\VoiceChat.exe -ArgumentList '--test-small' -Wait` and read check.log. This tests synthetic speech, transcription, Docker argument filtering, a public search for Ollama local models, and a local Qwen greeting. It requires internet for the sample search and no live microphone. Use --test for qwen4-35b-agent:latest.
