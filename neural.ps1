$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
function Fetch-Asset($url,$file){
 if(!(Test-Path $file)){
  curl.exe -fsSL --retry 3 $url -o "$file.part"
  if($LASTEXITCODE){throw $url}
  Move-Item "$file.part" $file
 }
}
Fetch-Asset https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip speech/python.zip
Expand-Archive speech/python.zip speech/python -Force
Add-Content speech/python/python312._pth "Lib\site-packages`nimport site"
Fetch-Asset https://bootstrap.pypa.io/get-pip.py speech/get-pip.py
& .\speech\python\python.exe speech/get-pip.py --no-warn-script-location
& .\speech\python\python.exe -m pip install --no-warn-script-location kokoro-onnx==0.7.0 ddgs==9.16.3
if($LASTEXITCODE){throw 'Installation failed'}
foreach($asset in 'kokoro-v1.0.int8.onnx','voices-v1.0.bin'){
 Fetch-Asset "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$asset" "speech/$asset"
}

if((Get-FileHash speech/kokoro-v1.0.int8.onnx).Hash -ne '6E742170D309016E5891A994E1CE1559C702A2CCD0075E67EF7157974F6406CB'){throw 'Invalid model'}
if((Get-FileHash speech/voices-v1.0.bin).Hash -ne 'BCA610B8308E8D99F32E6FE4197E7EC01679264EFED0CAC9140FE9C29F1FBF7D'){throw 'Invalid voices'}
