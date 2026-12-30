"""Private pipe worker. Only search mode has network access by design."""
import base64, io, json, re, sys, wave

def search(query):
    from ddgs import DDGS
    hits = DDGS(timeout=5).text(query, max_results=5, backend="duckduckgo,brave,bing")
    return "\n".join(f"{h['title']} — {h['body'][:360]}\n{h['href']}" for h in hits if h['href'].startswith(('https://','http://')))

def audio(text):
    text = re.sub(r'https?://\S+|[`*#]', '', text).strip() or 'See the link on screen.'
    samples, rate = engine.create(text, voice="af_heart", speed=1.06, lang="en-us")
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setparams((1,2,rate,0,'NONE',''))
        w.writeframes((samples.clip(-1,1)*32000).astype('<i2').tobytes())
    return base64.b64encode(buf.getvalue()).decode()

if __name__ == '__main__':
    online = '--web' in sys.argv
    if not online:
        from kokoro_onnx import Kokoro
        engine = Kokoro('speech/kokoro-v1.0.int8.onnx','speech/voices-v1.0.bin')
        audio("Hi.")
    for line in sys.stdin:
        try:
            value = json.loads(line)
            print(json.dumps(search(value) if online else audio(value)),flush=True)
        except Exception as e:
            print(json.dumps("ERROR "+str(e)),flush=True)
