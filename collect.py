"""Public, explicit opt-in sources only. No crawling, redirects, login, CAPTCHA handling or discovery of endpoints."""
import time,email.utils,xml.etree.ElementTree as ET,urllib.robotparser,urllib.request,urllib.error,urllib.parse,json,hashlib
from datetime import datetime,timedelta,timezone
from html.parser import HTMLParser
from store import connect,SOURCES,url_ok,iso,now,today,ingest,log
AGENT='DidbanLogistics/2.0';HOSTS={s[2] for s in SOURCES};LIMIT=2_000_000
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
class Part(HTMLParser):
    void={'img','br','hr','wbr','meta','link','input','source','track','col','area','base','embed','param'}
    def __init__(self,target):super().__init__();self.target=target;self.depth=0;self.skipping=0;self.words=[];self.hits=0
    def handle_starttag(self,t,attrs):
        if t in self.void:return
        if self.depth:self.depth+=1
        elif self.target and dict(attrs).get('id')==self.target:self.depth=1;self.hits+=1
        if self.depth and t in ('script','style','noscript'):self.skipping+=1
    def handle_endtag(self,t):
        if t in self.void:return
        if t in ('script','style','noscript') and self.skipping:self.skipping-=1
        if self.depth:self.depth-=1
    def handle_data(self,s):
        if self.depth and not self.skipping:self.words.append(s)

def schema(db):db.executescript('''CREATE TABLE IF NOT EXISTS feeds(id INTEGER PRIMARY KEY,url TEXT UNIQUE,name TEXT,kind TEXT,selector TEXT,basis TEXT,reviewer TEXT,until_date TEXT,active INTEGER DEFAULT 0,last TEXT DEFAULT '',status TEXT DEFAULT '',etag TEXT DEFAULT '',modified TEXT DEFAULT '');''')
def host_allowed(url):
    u=urllib.parse.urlsplit(url);return u.scheme=='https' and (u.hostname or '').removeprefix('www.') in HOSTS and not u.username and not u.password and not u.port and not u.fragment and not any(x in u.query.lower() for x in ('token','session','password','auth='))
def configure(db,p):
    url=p.get('url','').strip();url_ok(url)
    if not host_allowed(url):raise ValueError('برای دریافت خودکار فقط نشانی HTTPS عمومی از دامنه‌های مشخص کاتالوگ مجاز است.')
    kind=p.get('kind');sel=p.get('selector','').strip();basis=p.get('basis','').strip();who=p.get('actor','').strip();until=iso(p.get('until'))
    if kind not in ('html','rss','json') or kind=='html' and not sel or not basis or not who or not until or until<today().isoformat() or p.get('permitted')!='yes':raise ValueError('نوع، مجوز، بازبین، اعتبار و برای HTML شناسه بخش لازم است.')
    db.execute('INSERT INTO feeds(url,name,kind,selector,basis,reviewer,until_date,active) VALUES(?,?,?,?,?,?,?,1) ON CONFLICT(url) DO UPDATE SET name=excluded.name,kind=excluded.kind,selector=excluded.selector,basis=excluded.basis,reviewer=excluded.reviewer,until_date=excluded.until_date,active=1,etag=\'\',modified=\'\'',(url,(p.get('name') or url)[:200],kind,sel[:120],basis[:500],who[:80],until));log(db,'feed_approved',None,who,url+' | '+basis);return 'منبع مجاز ثبت شد؛ تنها هنگام اجرای پایشگر بررسی می‌شود'

def parse_feed(job,data):
    u=job['url'];level='index';entries=[];kind=job['kind'];raw=data.decode('utf-8-sig',errors='strict')
    if any(x in raw.lower() for x in ('type="password"','type=\'password\'','cloudflare challenge','access denied','captcha')):raise ValueError('نشانه محدودیت تعاملی؛ بررسی دستی لازم است')
    if kind=='html':
        h=Part(job['selector']);h.feed(raw);h.close();s=' '.join(' '.join(h.words).split());
        if h.hits!=1 or not s or len(s)>30000:raise ValueError('بخش HTML یکتا، خوانا و محدود به یک رویداد نیست')
        entries=[(u,job['name'],s,'id:'+job['selector'],'')];level='primary'
    elif kind=='rss':
        if '<!doctype' in raw.lower() or '<!entity' in raw.lower():raise ValueError('خوراک XML نامعتبر')
        root=ET.fromstring(data)
        for x in root.iter():
            if x.tag.rsplit('}',1)[-1] not in ('item','entry'):continue
            d={c.tag.rsplit('}',1)[-1]:c for c in x};title=d['title'].text if 'title' in d else '';link=d.get('link');url=(link.get('href') or link.text) if link is not None else '';body=' '.join(d[k].text or '' for k in ('summary','description') if k in d) or title
            if not url or not title:continue
            stamp=next((d[k].text for k in ('published','pubDate') if k in d),'') or '';pub=''
            try:pub=iso(stamp[:10])
            except ValueError:
                try:pub=email.utils.parsedate_to_datetime(stamp).date().isoformat()
                except (TypeError,ValueError):pass
            entries.append((urllib.parse.urljoin(u,url),title,body,'feed-entry',pub))
    else:
        l=json.loads(raw);l=l.get('items',[]) if isinstance(l,dict) else l
        if not isinstance(l,list):raise ValueError('JSON باید آرایه یا دارای items باشد')
        for x in l:
            if isinstance(x,dict) and x.get('url') and x.get('title'):entries.append((urllib.parse.urljoin(u,x['url']),x['title'],x.get('text') or x['title'],str(x.get('id') or 'feed-entry'),iso(x.get('published'))))
    if not entries:raise ValueError('خوراک خالی یا ساختارش تغییر کرده است')
    if len(entries)>200:raise ValueError('خوراک بزرگ‌تر از ۲۰۰ ردیف؛ دامنه را محدود کن')
    result=[]
    for url,ti,body,loc,pub in entries:
        if not host_allowed(url) or url_ok(u).removeprefix('www.')!=url_ok(url).removeprefix('www.'):continue
        result.append(dict(title=ti,text=body,url=url,locator=loc,level=level,pub=pub,basis=job['basis'],permitted='yes',actor='گردآورنده'))
    if not result:raise ValueError('هیچ ردیف هم‌دامنه معتبر وجود ندارد')
    return result

def fetch(url,headers):
    req=urllib.request.Request(url,headers={'User-Agent':AGENT,**headers});client=urllib.request.build_opener(NoRedirect)
    with client.open(req,timeout=12) as f:
        data=f.read(LIMIT+1)
        if len(data)>LIMIT:raise ValueError('اندازه بیش از حد مجاز')
        return data,f.headers

def poll(path,get_bytes=fetch,pause=time.sleep):
    with connect(path) as db:jobs=[dict(x) for x in db.execute('SELECT * FROM feeds WHERE active=1 ORDER BY last,id')]
    db.close();used=set();results=[]
    for j in jobs:
        host=url_ok(j['url']);current=now();td=today().isoformat()
        if host in used or j['last'] and (datetime.fromisoformat(current)-datetime.fromisoformat(j['last'])).total_seconds()<21600:continue
        used.add(host);status='';active=1;etag=j['etag'];mod=j['modified']
        try:
            if not host_allowed(j['url']) or j['until_date']<td:raise ValueError('مجوز غیرفعال یا منقضی')
            with connect(path) as db:
                # Claim before network I/O: another process cannot claim this job again while in flight.
                if db.execute('UPDATE feeds SET last=? WHERE id=? AND last=? AND active=1',(current,j['id'],j['last'])).rowcount!=1:continue
            data,_=get_bytes('https://'+host+'/robots.txt',{});rules=urllib.robotparser.RobotFileParser();rules.parse(data.decode('utf8','replace').splitlines());delay=max(rules.crawl_delay(AGENT) or 0,rules.crawl_delay('*') or 0,2)
            if not rules.can_fetch(AGENT,j['url']) or delay>30 or rules.request_rate(AGENT) or rules.request_rate('*'):raise ValueError('محدودیت robots؛ دریافت متوقف شد')
            pause(delay);body,h=get_bytes(j['url'],{k:v for k,v in [('If-None-Match',etag),('If-Modified-Since',mod)] if v});rows=parse_feed(j,body);new=0
            with connect(path) as db:
                for p in rows:
                    _,msg=ingest(db,p);new+=int(not msg.startswith('تکراری'))
            status=f'{len(rows)} ردیف؛ {new} تازه/تغییرکرده';etag=h.get('ETag','');mod=h.get('Last-Modified','')
        except urllib.error.HTTPError as e:
            status='بدون تغییر' if e.code==304 else 'HTTP '+str(e.code);active=int(e.code in (304,429,500,502,503,504))
        except Exception as e:status='توقف: '+str(e)[:240];active=0
        with connect(path) as db:db.execute('UPDATE feeds SET last=?,status=?,active=CASE WHEN active=0 THEN 0 ELSE ? END,etag=?,modified=? WHERE id=?',(current,status,active,etag,mod,j['id']));log(db,'poll',None,'گردآورنده',host+' | '+status)
        results.append([j['name'],status])
    return results
