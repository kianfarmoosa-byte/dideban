import sqlite3,json,csv,re,urllib.parse,math,statistics
from pathlib import Path
from collections import Counter
from datetime import date,timedelta
from engine import *
ROOT=Path(__file__).resolve().parent
SOURCES=[('IASCO','فولاد آلیاژی ایران','iasco.ir','فروش صادراتی / خرید خدمت',4),('DASHT','سیمان دشتستان','dashtestancement.com','مزایده صادراتی',4),('HORMOZ','سیمان هرمزگان','hormozgancement.com','مزایده صادراتی',4),('GTC','شرکت بازرگانی دولتی ایران','gtc.ir','خرید خارجی',4),('SLAL','پشتیبانی امور دام','iranslal.com','خرید نهاده',3),('SETAD','ستاد ایران','setadiran.ir','فراخوان و اصلاحیه',4),('CODAL','کدال','codal.ir','قرارداد آتی / عملکرد دوره‌ای',5),('IME','بورس کالای ایران','ime.co.ir','نتیجه معامله یا عرضه',3),('NTSW','سامانه جامع تجارت','ntsw.ir','اطلاعیه عمومی ثبت سفارش',2),('CBI','بانک مرکزی','cbi.ir','گزارش تجمیعی ارز',1),('ICE','مرکز مبادله ایران','ice.ir','نرخ حواله؛ نه تراکنش اشخاص',1),('IRICA','گمرک ایران','irica.ir','تجارت تجمیعی / مقررات',1),('PMO','سازمان بنادر','pmo.ir','عملکرد تجمیعی',1),('RMTO','سازمان راهداری','rmto.ir','آمار ترانزیت',1),('IRJCC','اتاق مشترک ایران و روسیه','irjcc.ir','تقاضای خرید / رویداد',2),('ICC','اتاق مشترک ایران و چین','iccci.ir','فرصت تجاری',2),('FAIR','تقویم نمایشگاهی','iranfair.com','مشارکت یا حمل نمونه',1),('ITCA','انجمن صنفی حمل‌ونقل بین‌المللی','itcai.ir','اعلان صنفی عمومی',1)]
STAGES={'new':'جدید','follow':'در پیگیری','confirmed':'درخواست تأییدشده','archived':'بایگانی','rejected':'ردشده','superseded':'نسخه جایگزین‌شده','quarantine':'متوقف برای بازبینی','expired':'منقضی'}
OWN=['نامعلوم','دولتی','عمومی غیردولتی / تحت کنترل عمومی','خصوصی'];SHIP=['نامعلوم','فله خشک','فله مایع','کانتینری','بسته‌ای','پروژه‌ای','هوایی خرد'];TEMP=['نامعلوم','عادی','فاسدشدنی','منجمد / زنجیره سرد']
SCHEMA='''PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT NOT NULL,domain TEXT NOT NULL UNIQUE,category TEXT,weight INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY,src INTEGER REFERENCES sources(id),url TEXT NOT NULL,locator TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,hash TEXT NOT NULL,pub TEXT NOT NULL,seen TEXT NOT NULL,level TEXT NOT NULL,basis TEXT NOT NULL,analysis TEXT NOT NULL,searchtext TEXT NOT NULL,stage TEXT NOT NULL,previous INTEGER REFERENCES docs(id),owner TEXT DEFAULT '',next_date TEXT DEFAULT '',next_action TEXT DEFAULT '',orgtype TEXT DEFAULT 'نامعلوم',shipping TEXT DEFAULT 'نامعلوم',temp TEXT DEFAULT 'نامعلوم',lot TEXT DEFAULT '',org TEXT DEFAULT '',valid_until TEXT DEFAULT '',review TEXT DEFAULT '{}',UNIQUE(url,locator,hash));
CREATE INDEX IF NOT EXISTS dsrc ON docs(src);CREATE INDEX IF NOT EXISTS dver ON docs(url,locator,id);CREATE INDEX IF NOT EXISTS dhash ON docs(hash);
CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY,srcdoc INTEGER REFERENCES docs(id),target INTEGER REFERENCES docs(id),relation TEXT,reason TEXT,at TEXT,UNIQUE(srcdoc,target,relation));
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,doc INTEGER UNIQUE REFERENCES docs(id),lot TEXT UNIQUE NOT NULL,at TEXT NOT NULL,score INTEGER,kind TEXT,dir TEXT,hash TEXT,reviewer TEXT,reason TEXT,snapshot TEXT DEFAULT '{}',outcome TEXT DEFAULT 'unknown',observed TEXT DEFAULT '',checked TEXT DEFAULT '',labeldoc INTEGER REFERENCES docs(id),basis TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at TEXT,action TEXT,doc INTEGER,actor TEXT,note TEXT);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
'''
def jd(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def req(x,label,limit=300):
    x=str(x or '').strip()
    if not x or len(x)>limit:raise ValueError(label+' خالی یا بیش از حد بلند است.')
    return x
def url_ok(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme not in ('https','http') or not u.hostname or u.username or u.password or len(url)>3000 or any(c in url for c in '\r\n\t '):raise ValueError('نشانی عمومی کامل و بدون رمز یا فاصله لازم است.')
    return u.hostname.lower().strip('.')
def connect(path):
    db=sqlite3.connect(str(path),timeout=8);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON');return db
def init(path,demo=False):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with connect(path) as db:
        db.executescript(SCHEMA);db.executemany('INSERT OR IGNORE INTO sources(code,name,domain,category,weight) VALUES (?,?,?,?,?)',SOURCES);db.execute("INSERT OR IGNORE INTO meta VALUES('mode',?)",('demo' if demo else 'live',));mode=db.execute("SELECT v FROM meta WHERE k='mode'").fetchone()[0]
        if mode!=('demo' if demo else 'live'):raise ValueError('پایگاه تمرینی و عملیاتی یکسان نیستند؛ مسیر دیگری انتخاب کن.')
        if demo and not db.execute("SELECT 1 FROM meta WHERE k='seeded'").fetchone():
            seed(db);db.execute("INSERT INTO meta VALUES('seeded','1')")
    db.close()
def log(db,act,id,who,note):db.execute('INSERT INTO audit(at,action,doc,actor,note) VALUES(?,?,?,?,?)',(now(),act,id,who,note))
def get(db,i):
    r=db.execute('SELECT d.*,s.name publisher,s.domain FROM docs d JOIN sources s ON d.src=s.id WHERE d.id=?',(int(i),)).fetchone()
    if not r:raise ValueError('شاهد پیدا نشد.')
    r=dict(r);r['a']=json.loads(r['analysis']);r['effective']=effective(r);r['score'],r['why']=priority(r['a'],r['level'],r['pub'],r['effective']);
    if r['effective'] in ('confirmed','expired'):r['score']=0
    att=json.loads(r['review']);a=r['a'];spec=5*sum((bool(a['goods']),any(q['amount'] is not None for q in a['quantities']),bool(a['locations'].get('origin') and a['locations'].get('destination')),bool(a['relative'])))
    r['trust']=att.get('evidence_score',90) if r['effective']=='confirmed' else {'primary':20,'index':10,'secondary':5,'conflict':0}[r['level']]+spec
    return r
def effective(r):
    s=r['stage'];td=today().isoformat();a=r['a']
    if s not in ('superseded','archived','quarantine','rejected') and (r['valid_until'] and r['valid_until']<td or a.get('deadline') and a['deadline']<td):return 'expired'
    return s
def allrows(db):return [get(db,r[0]) for r in db.execute('SELECT id FROM docs ORDER BY id DESC')]
def source_for(db,domain,name):
    for s in db.execute('SELECT * FROM sources ORDER BY length(domain) DESC'):
        if domain==s['domain'] or domain.endswith('.'+s['domain']):return s['id']
    cur=db.execute('INSERT INTO sources(code,name,domain,category,weight) VALUES(?,?,?,?,?)',('local-'+fingerprint(domain)[:12],name or domain,domain,'افزوده کاربر؛ نیازمند ارزیابی',1));return cur.lastrowid

def invalidate_dependents(db,ids,who,reason):
    if not ids:return
    ph=','.join('?'*len(ids));cases=[r[0] for r in db.execute('SELECT srcdoc FROM links WHERE relation=\'rfq_for\' AND target IN ('+ph+')',ids)]
    for row in db.execute("SELECT doc FROM alerts WHERE outcome='positive' AND labeldoc IN ("+ph+")",ids).fetchall():
        db.execute("UPDATE alerts SET outcome='unknown',checked='',basis='تغییر سند پیامد؛ بازبینی لازم است' WHERE doc=?",(row[0],));log(db,'label_recheck',row[0],who,reason)
    for i in set(ids+cases):
        if db.execute("UPDATE docs SET stage='quarantine',valid_until='' WHERE id=? AND stage='confirmed'",(i,)).rowcount:log(db,'recheck',i,who,reason)

def ingest(db,p):
    if str(p.get('permitted','')).lower() not in ('yes','true','1','on'):raise ValueError('مجاز بودن مشاهده و پردازش را تأیید کن.')
    body=req(p.get('text') or p.get('body'),'متن شاهد',30000);title=req(p.get('title'),'عنوان',240);url=req(p.get('url'),'نشانی',3000);domain=url_ok(url);level=p.get('level','secondary');loc=req(p.get('locator') or 'main','محل شاهد',240);basis=req(p.get('basis'),'مبنای استفاده',600);pub=iso(p.get('pub'));publisher=str(p.get('publisher',''))[:200];who=str(p.get('actor') or 'تحلیلگر محلی')[:100]
    if level not in LEVELS:raise ValueError('سطح منبع نامعتبر است.')
    if pub and pub>today().isoformat():raise ValueError('تاریخ انتشار نمی‌تواند در آینده باشد.')
    src=source_for(db,domain,publisher);h=fingerprint(title+' | '+body);prev=db.execute('SELECT * FROM docs WHERE url=? AND locator=? ORDER BY id DESC LIMIT 1',(url,loc)).fetchone();existing=db.execute('SELECT id FROM docs WHERE url=? AND locator=? AND hash=?',(url,loc,h)).fetchone()
    if existing:return existing[0],'تکراری؛ ورودی جدید ساخته نشد'
    a=analyze(body,title,publisher or db.execute('SELECT name FROM sources WHERE id=?',(src,)).fetchone()[0]);stage='quarantine' if level=='conflict' or prev else 'new';prior=prev['id'] if prev else None
    cur=db.execute('INSERT INTO docs(src,url,locator,title,body,hash,pub,seen,level,basis,analysis,searchtext,stage,previous) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(src,url,loc,title,body,h,pub,now(),level,basis,jd(a),normal(title+' '+body+' '+publisher).lower(),stage,prior));i=cur.lastrowid
    if prev:
        invalidate_dependents(db,[prior],who,'تغییر نسخه سند مرجع');db.execute("UPDATE docs SET stage='superseded' WHERE id=?",(prior,));db.execute('INSERT INTO links(srcdoc,target,relation,reason,at) VALUES(?,?,?,?,?)',(i,prior,'revision','همان URL و محل شاهد؛ بازبینی تغییر لازم است',now()))
    log(db,'ingest',i,who,level+' | '+basis);return i,('نسخه جدید: مدیر پرونده تغییر را بررسی کند' if prev else 'شاهد ثبت شد')

def seed(db):
    with (ROOT/'examples/archive.tsv').open(encoding='utf-8') as f:
        for d in csv.DictReader(f,delimiter='\t'):
            pr=d['published_raw'];pub=pr if re.fullmatch(r'[۱۲۳۴۵۶۷۸۹۰\d]{4}[-/][۱۲۳۴۵۶۷۸۹۰\d]{2}[-/][۱۲۳۴۵۶۷۸۹۰\d]{2}',pr) else ''
            if pub and iso(pub)>today().isoformat():pub=''
            p=dict(url=d['url'],locator='archive-'+d['id'],title='شاهد آرشیوی '+d['id'],text=d['text'],publisher=d['publisher'],level={'primary_page':'primary','primary_index':'index','index_page_conflict':'conflict'}.get(d['access'],'secondary'),pub=pub,basis='شاهد کوتاه گردآوری‌شده در پایلوت؛ تاریخ متن: '+(pr or 'نامعلوم'),permitted='yes',actor='بازیابی آرشیو');i,_=ingest(db,p)
            db.execute('UPDATE docs SET stage=? WHERE id=?',('quarantine' if p['level']=='conflict' else 'archived',i))
    fixture=(ROOT/'examples/tutorial.json').read_text(encoding='utf-8').replace('@TODAY@',today().isoformat()).replace('@END@',(today()+timedelta(days=14)).isoformat()).replace('@READY@',(today()+timedelta(days=10)).isoformat())
    for p in json.loads(fixture):ingest(db,p)

def suggestions(db,r):
    def features(x):return {normal(i) for i in x['a']['goods']},x['a']['reference'],x['a']['locations']
    g,ref,loc=features(r);out=[]
    for o in allrows(db):
        if o['id']==r['id']:continue
        h,other,l=features(o);s=0;re=[]
        if fingerprint(r['body'])==fingerprint(o['body']):s+=65;re.append('متن شاهد یکسان')
        if ref and ref==other:s+=55;re.append('شماره مرجع مشترک')
        if r['src']==o['src']:s+=12;re.append('ناشر مشترک')
        if g&h:s+=13;re.append('کالای مشترک')
        if loc and l and sum(v==l.get(k) for k,v in loc.items() if v)>=2:s+=20;re.append('دو نقطه مسیر مشترک')
        if s>=30:out.append((min(s,100),o['id'],o['title'],'؛ '.join(re)))
    return sorted(out,reverse=True)[:8]

def update_work(db,i,p):
    r=get(db,i);s=p.get('stage','follow');who=req(p.get('actor'),'نام تحلیلگر',100);note=req(p.get('reason'),'یادداشت تصمیم',1500)
    if s not in ('new','follow','archived','rejected','quarantine'):raise ValueError('وضعیت انتخابی نامعتبر است.')
    if r['stage']=='superseded':raise ValueError('نسخه جایگزین‌شده قابل فعال‌کردن نیست.')
    if r['level']=='conflict' and s in ('new','follow'):raise ValueError('برای رفع تعارض یک شاهد اصلی جدید وارد کن.')
    own=p.get('orgtype','نامعلوم');ship=p.get('shipping','نامعلوم');temp=p.get('temp','نامعلوم');d=iso(p.get('next_date'))
    if own not in OWN or ship not in SHIP or temp not in TEMP:raise ValueError('دسته نامعتبر است.')
    if own!='نامعلوم' and not p.get('ownership_basis','').strip():raise ValueError('برای مالکیت، مرجع لازم است.')
    if s=='follow' and not (p.get('next_action','').strip() and d and p.get('owner','').strip()):raise ValueError('پیگیری به مسئول، موعد و اقدام بعدی نیاز دارد.')
    invalidate_dependents(db,[i],who,'تغییر وضعیت سند');db.execute('UPDATE docs SET stage=?,owner=?,next_date=?,next_action=?,orgtype=?,shipping=?,temp=?,valid_until=\'\' WHERE id=?',(s,str(p.get('owner',''))[:100],d,str(p.get('next_action',''))[:500],own,ship,temp,i));log(db,'review',i,who,s+' | '+note+' | '+str(p.get('ownership_basis',''))[:300]);return 'وضعیت به‌روز شد'

def save_link(db,i,j,relation,reason,actor):
    get(db,i);get(db,j)
    if relation=='revision':
        new,old=get(db,i),get(db,j)
        if new['src']!=old['src'] or not new['a']['reference'] or new['a']['reference']!=old['a']['reference'] or old['stage']=='superseded' or new['stage']=='superseded':raise ValueError('اصلاحیه نیازمند ناشر و مرجع یکتا و نسخه‌های غیرجایگزین است.')
    if i==j or relation not in ('same_lot','rfq_for','reprint','revision','context'):raise ValueError('پیوند نامعتبر است.')
    req(reason,'دلیل تطبیق',1200);req(actor,'نام تحلیلگر',100)
    if relation=='rfq_for' and get(db,j)['a']['kind']!='rfq':raise ValueError('شاهد دوم استعلام حمل تشخیص داده نشده است.')
    db.execute('INSERT OR IGNORE INTO links(srcdoc,target,relation,reason,at) VALUES(?,?,?,?,?)',(i,j,relation,reason,now()));log(db,'link',i,actor,f'{relation} #{j}: '+reason)
    if relation=='reprint':
        invalidate_dependents(db,[i],actor,'بازنشر شاهد مرجع');db.execute("UPDATE docs SET stage='archived' WHERE id=?",(i,))
    if relation=='revision':
        invalidate_dependents(db,[j],actor,'اصلاحیه با سند و نشانی جدید');db.execute("UPDATE docs SET stage='superseded' WHERE id=?",(j,))
    return 'پیوند ثبت شد'

def evidence_value(p,k,body):
    v=req(p.get(k),'عبارت عین سند: '+k,500)
    if normal(v).lower() not in normal(body).lower():raise ValueError('عبارت «'+v[:70]+'» در متن شاهد انتخابی نیست.')
    return v

def confirm(db,i,p):
    r=get(db,i);j=int(p.get('rfq_id') or i);q=get(db,j);who=req(p.get('actor'),'تحلیلگر',100);att={};td=today().isoformat()
    if r['effective'] in ('superseded','quarantine','rejected','archived','expired') or q['effective'] in ('superseded','quarantine','rejected','archived','expired') or q['level']!='primary' or q['a']['kind']!='rfq' or q['a']['direction']=='internal':raise ValueError('تأیید به اصل استعلام جاری، غیرمتعارض و فرامرزی نیاز دارد.')
    if analyze(q['body'])['kind']!='rfq':raise ValueError('موضوع استعلام باید در متن اصلی باشد، نه فقط در عنوانی که کاربر داده است.')
    if i!=j and not db.execute("SELECT 1 FROM links WHERE srcdoc=? AND target=? AND relation='rfq_for'",(i,j)).fetchone():raise ValueError('ابتدا پیوند «استعلام همین پارت» را با دلیل ثبت کن.')
    lot=req(p.get('lot'),'شناسه یکتای پارت و بخش مسیر',160);org=req(p.get('org'),'شناسه/نام حقوقی صاحب اختیار',180);dr=p.get('direction');until=iso(req(p.get('valid_until'),'تاریخ اعتبار',16))
    if dr not in ('export','import','transit') or q['a']['direction'] not in (dr,'unknown'):raise ValueError('جهت مسیر و شاهد همخوان نیستند.')
    if until<td or q['a']['deadline'] and until>q['a']['deadline']:raise ValueError('اعتبار منقضی یا فراتر از مهلت سند است.')
    for k in ('cargo','qty','origin','destination','window','mandate','explicit','valid_quote'):att[k]=evidence_value(p,k,q['body'])
    if normal(org) not in normal(att['mandate']) and normal(org) not in normal(q['body']):raise ValueError('نام یا شناسه سفارش‌دهنده باید در متن استعلام آمده باشد.')
    if not any(ch.isdigit() for ch in normal(att['qty'])) and not any(w in att['qty'] for w in ('یک','دو','سه','صد','هزار')):raise ValueError('شاهد مقدار به عدد یا تعداد مشخص نیاز دارد.')
    if normal(att['origin'])==normal(att['destination']):raise ValueError('مبدأ و مقصد متفاوت لازم است.')
    if dr=='transit':att['via']=evidence_value(p,'via',q['body'])
    if p.get('checks')!='yes':raise ValueError('نبود لغو، واگذاری و تعارض و انطباق مهلت باید بررسی شود.')
    other=db.execute("SELECT id FROM docs WHERE lot=? AND stage='confirmed' AND id!=?",(lot,i)).fetchone()
    if other:raise ValueError('برای این پارت و بخش مسیر قبلاً تأیید ثبت شده است: '+str(other[0]))
    att.update(rfq=j,source_hash=q['hash'],actor=who,direction=dr,valid_until=until,at=now(),evidence_score=90+(10 if p.get('history_url') else 0));hist=p.get('history_url','')
    if hist:url_ok(hist);att['named_history']=hist
    db.execute("UPDATE docs SET stage='confirmed',valid_until=?,review=?,org=?,lot=? WHERE id=?",(until,jd(att),org,lot,i));log(db,'confirmed',i,who,jd(att));return 'درخواست به اتکای تأیید تحلیلگر ثبت شد'

def freeze(db,i,p):
    r=get(db,i);lot=req(p.get('lot'),'شناسه پارت و بخش',160);actor=req(p.get('actor'),'تحلیلگر',100);reason=req(p.get('reason'),'فرضیه و شاهد',800)
    if not r['pub']:raise ValueError('برای هشدار پژوهشی تاریخ انتشار مستند لازم است؛ مورد بدون تاریخ فقط برای پیگیری دستی است.')
    if r['effective'] not in ('new','follow') or r['score']<=0 or r['a']['kind'] not in ('contract','offer','purchase','transit_plan') or r['level'] not in ('primary','index'):raise ValueError('هشدار به شاهد بالادستی فعال و نام‌دار نیاز دارد؛ شاخص بازار یا استعلام خودِ حمل پذیرفته نیست.')
    if db.execute("SELECT 1 FROM links WHERE srcdoc=? AND relation='rfq_for'",(i,)).fetchone():raise ValueError('استعلام پیش‌تر شناسایی شده است؛ این هشدار پیش‌نگر نیست.')
    if db.execute('SELECT 1 FROM alerts WHERE lot=? OR doc=?',(lot,i)).fetchone():raise ValueError('برای این پارت یا شاهد هشدار قبلاً منجمد شده است.')
    db.execute('INSERT INTO alerts(doc,lot,at,score,kind,dir,hash,reviewer,reason,snapshot) VALUES(?,?,?,?,?,?,?,?,?,?)',(i,lot,now(),r['score'],r['a']['kind'],r['a']['direction'],r['hash'],actor,reason,jd(dict(analysis=r['a'],level=r['level'],seen=r['seen'],pub=r['pub'],why=r['why']))));log(db,'freeze_alert',i,actor,lot+' | '+reason);return 'هشدار با زمان سرور ثبت شد؛ زمان هشدار تغییرپذیر نیست'

def label(db,i,p):
    a=db.execute('SELECT * FROM alerts WHERE doc=?',(i,)).fetchone();who=req(p.get('actor'),'تحلیلگر',100);out=p.get('outcome','unknown');basis=req(p.get('reason'),'مدرک یا محدوده بررسی',1200);checked=today().isoformat();obs='';target=None
    if not a:raise ValueError('ابتدا هشدار ثبت شود.')
    if out=='positive':
        target=int(p.get('rfq_id') or 0);q=get(db,target)
        if q['level']!='primary' or q['a']['kind']!='rfq' or not q['pub'] or q['effective'] in ('superseded','quarantine','rejected') or q['a']['direction']=='internal' or not db.execute("SELECT 1 FROM links WHERE srcdoc=? AND target=? AND relation='rfq_for'",(i,target)).fetchone():raise ValueError('مثبت پژوهشی به اصل استعلام دارای تاریخ انتشار و پیوند پارت نیاز دارد.')
        obs=q['pub']
    elif out not in ('negative','unknown'):raise ValueError('برچسب نامعتبر است.')
    db.execute('UPDATE alerts SET outcome=?,observed=?,checked=?,labeldoc=?,basis=? WHERE doc=?',(out,obs,checked,target,basis,i));log(db,'label',i,who,out+' | '+str(target)+' | '+basis);return 'نتیجه پژوهش ثبت شد'

def metrics(rows,h=30,asof=None):
    day=asof or today();c=Counter();leads=[]
    for a in rows:
        t=date.fromisoformat(a['at'][:10]);end=t+timedelta(days=h)
        if end>day:c['immature']+=1;continue
        if a['outcome']=='positive' and a['observed'] and a['checked'] and a['checked']<=day.isoformat():
            delta=(date.fromisoformat(a['observed'])-t).days
            if 0<delta<=h:c['early']+=1;leads.append(delta)
            else:c['late_or_not_early']+=1
        elif a['outcome']=='negative' and end.isoformat()<=a['checked']<=day.isoformat():c['negative']+=1
        else:c['unknown']+=1
    denom=c['early']+c['late_or_not_early']+c['negative'];mature=denom+c['unknown'];return dict(n=len(rows),mature=mature,known=denom,early=c['early'],unknown=c['unknown'],immature=c['immature'],precision=round(c['early']/denom,3) if denom else None,coverage=round(denom/mature,3) if mature else None,median_days=statistics.median(leads) if leads else None)

def empirical(db,kind,direction,h=30,asof=None):
    rr=[dict(x) for x in db.execute('SELECT * FROM alerts WHERE kind=? AND dir=?',(kind,direction))];m=metrics(rr,h,asof);n=m['known'];v={'known':n,'mature':m['mature'],'coverage':m['coverage'],'prob':None,'interval':None,'typical_lag':None}
    if n<30 or (m['coverage'] or 0)<.8:return v
    # Conditional observed rate, not an externally calibrated probability; 95% Wilson interval.
    p=m['early']/n;z=1.96;q=1+z*z/n;ctr=(p+z*z/(2*n))/q;half=z*((p*(1-p)/n+z*z/(4*n*n))**.5)/q;v.update(prob=round(p,3),interval=[round(max(0,ctr-half),3),round(min(1,ctr+half),3)],typical_lag=m['median_days'] if m['early']>=10 else None);return v

def correct(db,i,p):
    r=get(db,i);a=r['a'];k=p.get('prop');val=req(p.get('value'),'مقدار',120);quote_=evidence_value(p,'quote',r['body']);who=req(p.get('actor'),'عامل',100);why=req(p.get('reason'),'دلیل',600)
    if r['stage']=='superseded' or k not in ('goods','origin','destination','via','reference','deadline'):raise ValueError('اصلاح فیلد یا نسخه مجاز نیست.')
    if normal(val).lower() not in normal(quote_).lower():raise ValueError('مقدار باید در عبارت انتخابی سند باشد.')
    if k=='goods':old=list(a['goods']);a['goods']=list(dict.fromkeys(a['goods']+[val]))
    elif k in ('origin','destination','via'):old=a['locations'].get(k);a['locations'][k]=val
    else:old=a[k];a[k]=iso(val) if k=='deadline' else val
    pos=a['normalized'].lower().find(normal(quote_).lower());a['evidence'].append(dict(field='بازبینی انسانی: '+k,value=val,start=pos,end=pos+len(normal(quote_)),quote=quote_));invalidate_dependents(db,[i],who,'اصلاح استخراج؛ بازبینی دوباره');db.execute('UPDATE docs SET analysis=? WHERE id=?',(jd(a),i));log(db,'correction',i,who,jd(dict(field=k,old=old,new=val,quote=quote_,why=why)));return 'اصلاح مستند ثبت شد؛ هشدار قدیمی تغییر نکرد'
