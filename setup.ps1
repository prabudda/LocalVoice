$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
function Receive-VerifiedFile($url,$dest,$hash){
    if(!(Test-Path $dest)){curl.exe -fLsS --retry 2 $url -o $dest}
    if((Get-FileHash $dest).Hash -ne $hash){throw "Invalid checksum for $dest"}
}
Receive-VerifiedFile 'https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip' 'speech.zip' 'ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b'
Expand-Archive speech.zip speech -Force
Receive-VerifiedFile 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin' 'speech/base.en.bin' 'a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002'
