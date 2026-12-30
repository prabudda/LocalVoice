# LocalVoice

## Bilingual browser app

After the setup commands below, double-click **Open LocalVoice.cmd**. No desktop compilation is needed for the browser. The page runs at a random 127.0.0.1 port and defaults to **සිංහල · Sinhala** with Gemma 4 12B when installed. Select English for Qwen 3.5 9B. Use **Test voice**, then **Start voice** and allow microphone access for this page. **End voice** releases the mic and lets you change language. The browser keeps the microphone open during a session and ignores input while responding. The local server exits after 20 minutes without requests. Closing the page clears the conversation.

Speech and inference stay local. **Search web** starts off. While checked, every question goes to the web reader and may be sent to search providers. The browser app does not run Docker or desktop commands. It waits for a complete reply before playback. Use the browser launcher if Windows requires a signed desktop build.

## Desktop alternative

Windows voice chat with local Whisper.cpp transcription, Ollama inference and a persistent Kokoro neural voice (af_heart). Microphone capture pauses during replies while the device stays open to reduce Bluetooth profile changes. **Test** plays two local phrases without using the microphone. Click **Interrupt** to cut in.

## Install

1. Start Ollama with a downloaded model. The app expects 127.0.0.1 on port 11434 and prefers qwen3.5:9b.
2. In PowerShell from the project directory, run the following once.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\neural.ps1
.\speech\python\python.exe install_si.py
.\build.cmd
```

The install_si.py step adds Sinhala. Skip build.cmd for browser-only use. These commands download Whisper, embedded Python, speech and search dependencies, and Kokoro assets under speech/. Building uses the Windows .NET Framework 4.8 compiler. Close the app before rebuilding.

3. For a newly compiled desktop version, open VoiceChat.exe. Select **English** or **සිංහල / Sinhala** under **Language**, choose **Start voice**, speak in your selected language and pause for about 0.8 seconds. The green bar shows microphone level. Check the Windows default input and headset mute if it stays flat. Each turn is capped at 30 seconds. Typed prompts also get spoken answers.
4. **End voice** stops the session. **New chat** clears the transcript and context. Changing model also clears both.

## Sinhala

Choose **සිංහල / Sinhala** before starting a voice session. **Test** plays two sample phrases in the selected language. Use **End voice** to change languages. English is the desktop startup default. The conversation stays in memory when switching languages. Sinhala uses a dedicated [Whisper Small Sinhala model](https://huggingface.co/varuna2009/whisper-small-sinhala-onnx) and [Sinhala Piper voice](https://huggingface.co/chan4lk/piper-tts-sinhala) in an on-demand local worker. The first turn loads the models. No external speech or translation API is used. Quality depends on the selected Ollama model, accent and background noise. Mixed-language speech, names and numbers may be less reliable. The interface and Docker command patterns remain in English.

Try “ඔයාට සිංහලෙන් කතා කරන්න පුළුවන්ද?” or “මට කෙටි කතාවක් කියන්න.”

Run `Start-Process .\VoiceChat.exe -ArgumentList '--test-si' -Wait` to check synthetic Sinhala speech, recognition, a local qwen3.5:9b response and audio generation. Inspect check.log for the transcript and reply.

Whisper Small English uses four decoding beams. For names or jargon, optionally create a local vocabulary.txt next to the app with up to 240 characters of comma-separated English hints. Hints can bias recognition, so remove unrelated terms. This file is excluded from Git.

## Desktop tools and privacy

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
