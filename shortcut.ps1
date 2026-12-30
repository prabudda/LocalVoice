$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$runtime=Join-Path $PSScriptRoot 'speech\python\pythonw.exe'
if(!(Test-Path $runtime)){throw 'Run neural.ps1 first'}
$desktop=[Environment]::GetFolderPath('Desktop')
$path=Join-Path $desktop 'LocalVoice.lnk'
$shell=New-Object -ComObject WScript.Shell
$link=$shell.CreateShortcut($path)
if((Test-Path $path) -and $link.TargetPath -ne $runtime){throw 'An unrelated shortcut already uses this name'}
$link.TargetPath=$runtime
$link.Arguments='-X utf8 "'+(Join-Path $PSScriptRoot 'desktop.py')+'"'
$link.WorkingDirectory=$PSScriptRoot
$link.Description='LocalVoice for Windows - English and Sinhala'
$link.IconLocation=(Join-Path $PSScriptRoot 'LocalVoice.ico')+',0'
$link.Save()
