"""One-time download. Inference never calls this installer."""
import concurrent.futures, hashlib, pathlib, subprocess
root = pathlib.Path(__file__).resolve().parent / 'speech' / 'si'
root.mkdir(parents=True, exist_ok=True)
tts = 'chan4lk/piper-tts-sinhala/resolve/18cd56d74b4860714193224d8a333ebb6f2958c4/'
asr = 'varuna2009/whisper-small-sinhala-onnx/resolve/06a3335ff59edac0ee7c92e13eedfb9c0e071393/'
male = 'intellisr/sinhala-tts-piper-v1/resolve/aecd28735028f6653084c41a696d233d81d8e300/'
files = {
    male+'model.onnx': '9cb7aa530c19a7e948d34cb2c1cb4b31b8a45fd3d4095158540edf922b2018be',
    male+'model.onnx.json': 'bc9144e155890466ee483a3c7bba61586ea6496b37da09bd2e62d0eb058dbbf5',
    tts+'si_LK-sinhala-medium.onnx.json': 'ab55a924395e70c73819d20ea620860a08821a6f1776ccfbac4bbf9f42074598',
    tts+'si_LK-sinhala-medium.onnx': '64265b84e6ea227070b0eed61838dd03463a17cf0c34a2cc64297cdbbee9b5d3',
    asr+'tokenizer.json': '7b469ff15eb7816315aa45eec391f5943d639b9d73d110f5c003df5192fd54e3',
    asr+'onnx/encoder_model_quantized.onnx': 'd770b141d3a92fbddea6edd8a7a40f91b133b5f9c3afc797daf54e301d4feb22',
    asr+'onnx/decoder_model_quantized.onnx': 'b67ec2f555227c1902c52ddb1eb99e2a6e15ee2eaaa70b7af608f3bd111dda49',
    asr+'onnx/decoder_with_past_model_quantized.onnx': '36c13036e285626c1926ed66779e0128b7b1d10ebbe05acefd416335246ecff7',
}
def fetch(item):
    name, digest = item
    dest = root / name.split('/')[-1]
    temp = dest.with_suffix('.part'+dest.suffix)
    if not dest.exists():
        subprocess.run(['curl.exe','-fsSL','--retry','3','https://huggingface.co/'+name,'-o',str(temp)],check=True)
    with (dest if dest.exists() else temp).open('rb') as stream:
        actual=hashlib.file_digest(stream,'sha256').hexdigest()
    if digest and actual!=digest:
        raise ValueError('Invalid checksum for '+name)
    if not dest.exists(): temp.replace(dest)
    print(dest.name,actual,flush=True)
with concurrent.futures.ThreadPoolExecutor(5) as pool:
    list(pool.map(fetch,files.items()))
