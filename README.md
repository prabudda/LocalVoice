# LocalVoice

A Windows voice client for local Ollama models. It uses Windows desktop dictation and speech synthesis, with no Python, API keys or hosted speech service.

## Run

1. Start Ollama with a downloaded chat model. The client expects 127.0.0.1 on port 11434.
2. Double-click build.cmd once, then open VoiceChat.exe. Building uses the Windows .NET Framework 4.8 compiler and System.Speech.
3. Pick a model. Select **Start voice**, speak one sentence and pause. Listen for the answer. The microphone reopens automatically after playback. **Interrupt** cancels the answer and returns to listening. **End voice** stops the session.
4. **New chat** clears the visible conversation and context. Changing models also clears both. Typed messages receive spoken replies even if the microphone is off.

Use English with the installed Windows English recognizer. If input fails, check the default recording device, desktop microphone permissions and English speech language pack. Dictation accuracy depends on the room, accent and Windows recognition profile. Use headphones to reduce echo. The app takes turns and cannot detect spoken interruptions during playback.

## Privacy and limits

Only the loopback Ollama API is used. HTTP proxies and redirects are disabled. The picker excludes cloud labels and remote metadata. Use a trusted local Ollama installation and downloaded models. You can disconnect the network after setup. The app keeps the transcript in memory, sends up to six prior exchanges and never saves recordings. Ollama and Windows manage their own diagnostics. There is no desktop automation or tool execution.

Replies stream into the window and speech is queued at sentence boundaries. The context window is 4096 tokens and replies are capped at 384 tokens. Large models may take minutes to start. Try qwen3.5:9b for lower latency.

## Smoke tests

From PowerShell run `Start-Process .\VoiceChat.exe -ArgumentList '--test-small' -Wait` then read check.log. This synthesizes a question in memory, transcribes it, enumerates models and asks qwen3.5:9b for a greeting. Use --test for qwen4-35b-agent:latest. No live microphone input is needed.
