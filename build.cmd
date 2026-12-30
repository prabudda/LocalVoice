@echo off
cd /d "%~dp0"
for /r "%windir%\Microsoft.NET\assembly\GAC_MSIL\System.Speech" %%i in (System.Speech.dll) do if exist "%%i" set "speech=%%i"
"%windir%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /out:VoiceChat.exe /r:"%speech%" /r:System.Net.Http.dll /r:System.Web.Extensions.dll Voice.cs Capture.cs Tools.cs Playback.cs
exit /b %errorlevel%
