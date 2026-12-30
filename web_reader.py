"""Public-page research for LocalVoice. No session cookies or script execution."""
import concurrent.futures as futures
import http.client
import ipaddress
import re
import socket
import ssl
import urllib.parse as url
import xml.etree.ElementTree as ET
from lxml import html

UA = "LocalVoice/1.0 (+https://github.com/prabudda/LocalVoice)"
TLS = ssl.create_default_context()
AU = ["https://www.abc.net.au/news/feed/51120/rss.xml",
      "https://www.theguardian.com/australia-news/rss"]
WORLD = ["https://feeds.bbci.co.uk/news/world/rss.xml",
         "https://www.theguardian.com/world/rss"]
URL = re.compile(r'https?://[^\s<>"\]]+', re.I)
NEWS = re.compile(r"\b(news|headlines|breaking|current events|top stories)\b", re.I)
STOP = set("a about all an and are as at happening around now compare coverage summarise summarize give doing deep dive out reports major important australia australian be breaking browse by can check could current do find for from give going headlines i in is it latest look me my news of on online please read recent research search show some stories tell that the this to today top up us web what whats with would you your".split())


def fetch(link, feed=False):
    """Validate each hop and connect to the exact address checked, retaining TLS SNI."""
    for _ in range(5):
        u = url.urlsplit(link)
        if (u.scheme not in ("http", "https") or not u.hostname or u.username is not None
                or u.port not in (None, 80, 443) or len(link)>3000 or "\\" in link):
            raise ValueError("Only public HTTP or HTTPS links are supported")
        host = u.hostname.encode("idna").decode()
        port = u.port or (443 if u.scheme=="https" else 80)
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        for info in addresses:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved:
                raise ValueError("Private or local address blocked")
        addr = next((a for a in addresses if a[0]==socket.AF_INET), addresses[0])
        conn = (http.client.HTTPSConnection(host,port,context=TLS,timeout=5)
                if u.scheme=="https" else http.client.HTTPConnection(host,port,timeout=5))
        try:
            sock = socket.create_connection(addr[4][:2],timeout=5)
            conn.sock = sock
            if u.scheme=="https":
                conn.sock = TLS.wrap_socket(sock,server_hostname=host)
            path = url.quote(url.urlunsplit(("","",u.path or "/",u.query,"")),safe="/%?&=;:+,@!$'()*~-")
            conn.request("GET",path,headers={"User-Agent":UA,"Accept-Encoding":"identity"})
            r = conn.getresponse()
            if r.status in (301,302,303,307,308) and r.getheader("Location"):
                link = url.urljoin(link,r.getheader("Location"))
                continue
            if r.status!=200:
                raise ValueError("HTTP "+str(r.status))
            mime = r.headers.get_content_type()
            if not feed and mime not in ("text/html","application/xhtml+xml","text/plain"):
                raise ValueError("Unsupported content type "+mime)
            raw = r.read(3000000)
            return link, raw, mime, r.headers.get_content_charset()
        finally:
            conn.close()
    raise ValueError("Too many redirects")


def clean(s):
    return " ".join(s.split())


def terms(s):
    return set(re.findall(r"[a-z0-9]{3,}|\b(?:ai|ev|uk|eu|vr|ar|it)\b|[\u0d80-\u0dff]{2,}",s.lower())) - STOP


def article(link):
    link, raw, mime, charset = fetch(link)
    if mime=="text/plain":
        return link, url.urlsplit(link).hostname, "", [clean(x) for x in raw.decode(charset or 'utf8','replace').splitlines() if x.strip()]
    root = html.fromstring(raw,parser=html.HTMLParser(encoding=charset or "utf-8",no_network=True))
    title = clean(root.xpath('string(//h1[1])') or root.xpath('string(//title)'))[:180]
    date = root.xpath('//meta[@property="article:published_time"]/@content | //time/@datetime')
    for el in root.xpath('//script|//style|//noscript|//nav|//aside|//form|//footer|//svg|//button|//*[@hidden]'):
        el.drop_tree()
    body = (root.xpath('//article') or root.xpath('//main') or [root])
    node = max(body,key=lambda x:len(x.text_content()))
    parts = [clean(p.text_content()) for p in node.xpath('.//p|.//h2|.//h3|.//li[not(.//p)]|.//pre|.//tr')]
    parts = list(dict.fromkeys(p for p in parts if len(p)>=25))
    if sum(map(len,parts))<120 or re.search(r"just a moment|access denied|verify you are human",title,re.I):
        raise ValueError("No readable text (possibly script, login or access restriction)")
    return link, title or url.urlsplit(link).hostname, date[0][:25] if date else "", parts


def feed(link):
    raw = fetch(link,True)[1]
    if b'<!ENTITY' in raw: return []
    try:
        items = ET.fromstring(raw).findall('.//item')
    except ET.ParseError:
        from lxml import etree
        items = etree.fromstring(raw,etree.XMLParser(no_network=True,recover=True,resolve_entities=False)).findall('.//item')
    return [(i.findtext("title",""),i.findtext("link","")) for i in items[:24]]


def discover(query):
    news = NEWS.search(query)
    local = re.search(r'\b(australia[n]?|sydney|nsw|melbourne|queensland|perth|brisbane)\b',query,re.I)
    feeds = (AU if local else WORLD) if news else []
    sri_lanka = re.search(r"\bsri lank(?:a|an)\b|ලංකා",query,re.I)
    if news and sri_lanka:
        feeds=["https://www.adaderana.lk/rss.php","https://www.dailymirror.lk/RSS_Feeds/Breaking-News/108"]
    keywords = terms(query)
    if news and sri_lanka: keywords-=set(["sri","lanka","lankan"])
    pages = []
    urls = feeds + (["https://www.bing.com/search?format=rss&q="+url.quote_plus(query)] if keywords or not feeds else [])
    with futures.ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(feed,u) for u in urls]
        for j,job in enumerate(jobs):
            try:
                for rank,(title,link) in enumerate(job.result()):
                    overlap = len(keywords & terms(title+" "+link))
                    if keywords and not overlap: continue
                    if link.startswith(('http://','https://')):
                        pages.append((overlap*100-rank*2-j, link))
            except Exception:
                continue
    if keywords and (not pages or max(p[0] for p in pages)<50):
        try:
            from ddgs import DDGS
            for rank,h in enumerate(DDGS(timeout=4).text(query,max_results=6,backend="duckduckgo,yahoo,startpage")):
                if keywords & terms(h["title"]+" "+h["body"]):
                    pages.append((90-rank,h["href"]))
        except Exception:
            pass
    ranked = list(dict.fromkeys(p for _,p in sorted(pages,reverse=True)))
    unique,extra,seen=[],[],set()
    for link in ranked:
        host=url.urlsplit(link).hostname
        (extra if host in seen else unique).append(link)
        seen.add(host)
    return (unique+extra)[:6]


def excerpt(parts, query, limit):
    keys=terms(URL.sub('',query))
    order=sorted(range(len(parts)),key=lambda i:(0 if i==0 else 1,-len(keys & terms(parts[i])),i))
    selected={}
    for i in order:
        if limit<80: break
        selected[i]=parts[i][:min(1100,limit)]
        limit-=len(selected[i])+1
    return " ".join(selected[i] for i in sorted(selected))


cache=[]

def research(query):
    global cache
    if query.startswith("NEW\n"):
        cache=[]
        query=query[4:]
    links=[x.rstrip(".,;!)") for x in URL.findall(query)][:4]
    choice=re.search(r'\b(first|second|third|fourth) (?:source|link|article|story|page)|\b(?:source|link|article|story|page) (?:number )?(one|two|three|four|[1-4])\b',query,re.I)
    errors=[]
    if query.startswith("FOLLOW\n") and not cache and not links:
        return "NO PAGES READ. Prior pages unavailable. Please repeat the search."
    if links or not query.startswith("FOLLOW\n"):
        cache=[]
        if not links: links=discover(query)
        with futures.ThreadPoolExecutor(6) as pool:
            jobs=[pool.submit(article,link) for link in links]
            for link,job in zip(links,jobs):
                try:
                    page=job.result()
                    if page[3] and not any(page[1]==p[1] for p in cache): cache.append(page)
                except Exception as err:
                    reason=str(err) if isinstance(err,ValueError) else "Connection or parsing failed"
                    errors.append(str(url.urlsplit(link).hostname)+" — "+reason[:110])
        cache=cache[:4]
    pages=list(enumerate(cache,1))
    if choice and query.startswith("FOLLOW\n"):
        n=(choice[1] or choice[2]).lower()
        index=int(n) if n.isdigit() else 1+("first second third fourth one two three four".split().index(n)%4)
        pages=pages[index-1:index]
    if not pages:
        return "NO PAGES READ. "+("; ".join(errors) or "No matching readable sources. Try a direct URL.")
    refs,content=[],[]
    for number,(link,title,date,parts) in pages:
        label=f"[{number}] {title} {date}".strip()
        refs.append(label+"\n"+link)
        content.append(label+" ("+url.urlsplit(link).hostname+")\n"+excerpt(parts,query,7200//len(pages)))
    if errors: refs.append("Could not read: "+"; ".join(errors[:3]))
    return "Pages read\n"+"\n".join(refs)+"\n---EXCERPTS---\n"+"\n\n".join(content)
