"""Private pipe worker. Only search mode has network access by design."""
import base64, io, json, re, sys, wave

def search(query):
    import urllib.request, urllib.parse, xml.etree.ElementTree as ET
    url = "https://www.bing.com/search?format=rss&q=" + urllib.parse.quote_plus(query)
    try:
        with urllib.request.urlopen(url, timeout=4) as response:
            items = ET.fromstring(response.read(1000000)).findall("./channel/item")
        hits = [dict(title=i.findtext("title",""), body=i.findtext("description",""),
                     href=i.findtext("link","")) for i in items[:5]]
        if not hits:
            raise ValueError("Empty results")
    except (OSError, ValueError, ET.ParseError):
        from ddgs import DDGS
        hits = DDGS(timeout=4).text(query, max_results=5, backend="duckduckgo,yahoo,startpage")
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
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 6
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        session = ort.InferenceSession('speech/kokoro-v1.0.int8.onnx', opts)
        engine = Kokoro.from_session(session, 'speech/voices-v1.0.bin')
        audio("Hi.")
    for line in sys.stdin:
        try:
            value = json.loads(line)
            print(json.dumps(search(value) if online else audio(value)),flush=True)
        except Exception as e:
            print(json.dumps("ERROR "+str(e)),flush=True)
