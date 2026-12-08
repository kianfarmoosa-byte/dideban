"""2.1: transparent lane/commodity matching. A profile match is never an RFQ confirmation."""
import json,math,re,sqlite3,os,tempfile
from contextlib import closing
from pathlib import Path
from datetime import date,timedelta
from store import normal,iso,now,today,jd,req,PL,analyze,get,log,allrows,connect,fingerprint
V=21
UP={'offer','purchase','contract','transit_plan'}
ICC='https://academy.iccwbo.org/incoterms/article/insider-thoughts-bob-ronai-on-incoterms-2020-rules-what-are-they-about/'
STREAM={'up':'نشانه پیش از آگهی','rfq':'استعلام حمل منتشرشده'}
MATCH={'yes':'منطبق با معیارها','maybe':'نیازمند مدرک','no':'نامنطبق / خارج از دامنه'}
STATE={'new':'تازه','read':'بررسی‌شده','later':'یادآوری در آینده'}
COUNTRIES={'IR':'ایران','CN':'چین','OM':'عمان','IQ':'عراق','AF':'افغانستان','TR':'ترکیه','AE':'امارات','RU':'روسیه','IN':'هند','KR':'کره جنوبی','DE':'آلمان','AM':'ارمنستان','AZ':'آذربایجان','KZ':'قزاقستان','PK':'پاکستان','BR':'برزیل'}
DDL=['CREATE TABLE IF NOT EXISTS profiles(id INTEGER PRIMARY KEY,name TEXT NOT NULL,criteria TEXT NOT NULL,rev INTEGER NOT NULL DEFAULT 1,active INTEGER NOT NULL DEFAULT 1,created TEXT NOT NULL,updated TEXT NOT NULL)','CREATE TABLE IF NOT EXISTS radar_marks(profile INTEGER REFERENCES profiles(id),doc INTEGER REFERENCES docs(id),signature TEXT NOT NULL,state TEXT NOT NULL,until_day TEXT NOT NULL,note TEXT NOT NULL,updated TEXT NOT NULL,PRIMARY KEY(profile,doc))','CREATE INDEX IF NOT EXISTS radar_profile_marks ON radar_marks(profile,state)']

def preflight(path,demo):
    path=Path(path)
    if not path.exists() or path.stat().st_size==0:return None
    with closing(connect(path)) as db:
        ver=db.execute('PRAGMA user_version').fetchone()[0];mode='demo' if demo else 'live'
        if ver>V:raise ValueError('نسخه پایگاه از این نرم‌افزار جدیدتر است؛ ارتقا متوقف شد.')
        names={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not names:return None
        if not {'meta','docs','alerts','sources','audit'}<=names:raise ValueError('این فایل یک پایگاه شناخته‌شده دیده‌بان نیست.')
        m=db.execute("SELECT v FROM meta WHERE k='mode'").fetchone()
        if not m or m[0]!=mode:raise ValueError('محیط پایگاه و حالت انتخاب‌شده یکسان نیستند.')
        if ver==V:return None
        if ver!=0:raise ValueError('نسخه مبدأ ناشناخته است؛ فایل تغییر نکرد.')
        fd,bak=tempfile.mkstemp(prefix=path.name+'.pre-2.1-',suffix='.sqlite',dir=path.parent);os.close(fd)
        try:
            with closing(sqlite3.connect(bak)) as target:
                db.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('سلامت نسخه پشتیبان تأیید نشد.')
        except BaseException:
            Path(bak).unlink(missing_ok=True);raise
        return bak

def install(db,demo):
    with db:
        for s in DDL:db.execute(s)
        if demo and not db.execute("SELECT 1 FROM meta WHERE k='radar_tutorial'").fetchone():
            for name,stream in [('تمرین: عرضه پسته ایران به عمان','up'),('تمرین: استعلام پسته ایران به عمان','rfq')]:save_profile(db,dict(name=name,stream=stream,goods='پسته',origin='IR',destination='OM',direction='export',tons='15',days='90'),0)
            db.execute("INSERT INTO meta VALUES('radar_tutorial','1')")
        db.execute('PRAGMA user_version=21')

def clean(p):
    goods=normal(p.get('goods','')).strip();hs=normal(p.get('hs','')).strip();d=p.get('direction','');origin=p.get('origin','');dest=p.get('destination','');stream=p.get('stream','up');quality=p.get('quality','all');s=normal(p.get('tons','')).strip().replace('٫','.');source=normal(p.get('source','')).strip().lower()
    if len(goods)>90 or len(source)>180 or hs and not re.fullmatch(r'(?:\d{4}|\d{6}|\d{8})',hs):raise ValueError('کالا تا ۹۰ نویسه؛ تعرفه به‌صورت پیشوند ۴، ۶ یا ۸ رقمی است.')
    if d not in ('','export','transit','import') or stream not in STREAM or quality not in ('all','original'):raise ValueError('نوع معیار نامعتبر است.')
    if origin and origin not in COUNTRIES or dest and dest not in COUNTRIES:raise ValueError('کشور ناشناخته است.')
    if origin and dest==origin:raise ValueError('مبدأ و مقصد خارجی یکسان انتخاب شده‌اند؛ این پروفایل ویژه مسیرهای معمول فرامرزی است.')
    if not any((goods,hs,origin,dest,source)):raise ValueError('حداقل کالا، تعرفه، کشور یا دامنه منبع را مشخص کن.')
    if source and not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+',source):raise ValueError('فقط دامنه منبع وارد شود، بدون https یا مسیر.')
    try:t=float(s) if s else None;days=int(normal('45' if p.get('days') in (None,'') else p['days']))
    except ValueError:raise ValueError('تناژ و عمر سند باید عدد باشند.')
    if t is not None and (not math.isfinite(t) or not 0<t<=1e9) or not 1<=days<=365:raise ValueError('حد وزن باید مثبت و حداکثر یک میلیارد تن؛ عمر سند ۱ تا ۳۶۵ روز باشد.')
    return dict(stream=stream,goods=goods,hs=hs,direction=d,origin=origin,destination=dest,tons=t,days=days,source=source,quality=quality)

def save_profile(db,p,i=0):
    c=clean(p);name=req(p.get('name'),'نام پروفایل',100)
    if i:
        rr=profile(db,i);expected=int(p.get('rev',0));
        if rr['rev']!=expected:raise ValueError('پروفایل در پنجره دیگری تغییر کرده است؛ دوباره بارگذاری کن.')
        db.execute('UPDATE profiles SET name=?,criteria=?,rev=rev+1,updated=? WHERE id=?',(name,jd(c),now(),i))
    else:i=db.execute('INSERT INTO profiles(name,criteria,created,updated) VALUES(?,?,?,?)',(name,jd(c),now(),now())).lastrowid
    log(db,'profile_saved',None,'کاربر محلی',f'#{i} {name} | '+jd(c));return i

def profile(db,i):
    r=db.execute('SELECT * FROM profiles WHERE id=?',(int(i),)).fetchone()
    if r is None:raise ValueError('پروفایل پیدا نشد.')
    return {**dict(r),'c':json.loads(r['criteria'])}

def traffic(r):
    a=r['a'];text=normal(r['body']);terms=list(dict.fromkeys(m[0].upper() for m in re.finditer(r'\b(?:EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DDP)\b',text,re.I)));base='';reason='';side='نامعلوم'
    if not terms:reason='شرط تحویل در متن شاهد مشخص نیست.'
    else:
        mm=re.findall(r'(?:Delivery Term\s*[:：]|شرط (?:پایه|اصلی)(?: تحویل)?\s*[:：])\s*(EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DDP)\b',text,re.I);explicit=list(dict.fromkeys(t.upper() for t in mm))
        inline_alternative=bool(re.search(r'(?:Delivery Term\s*[:：]|شرط (?:پایه|اصلی)(?: تحویل)?\s*[:：])[^|؛.]{0,80}(?:\bor\b| یا |در صورت|upon request)[^|؛.]{0,45}\b(?:FCA|FOB|CFR|CIF|CPT|CIP|EXW|DAP|DDP|DPU|FAS)\b',text,re.I))
        if len(explicit)==1 and not inline_alternative:base=explicit[0];reason='شرط پایه با برچسب صریح در متن آمده است.'
        elif len(terms)==1 and not re.search(r'مشروط|در صورت|گزینه|alternative|may (?:also )?be considered|upon.{0,20}request|به درخواست|قابل مذاکره',text,re.I):base=terms[0];reason='یک شرط تجاری در متن دیده شد؛ لازم‌الاجرا بودن آن باید بررسی شود.'
        else:reason='چند شرط یا شرط انتخابی وجود دارد؛ گزینه نهایی را از قرارداد بررسی کن.'
    if base:side='خریدار' if base in ('EXW','FCA','FAS','FOB') else 'فروشنده'
    alt=[x for x in terms if x!=base] if base else []
    if r['effective'] in ('archived','expired','rejected','superseded','quarantine'):action='این شاهد فعال نیست؛ نسخه جاری و وضعیت پرونده را بررسی کن.'
    elif a['direction']=='internal' or a['kind']=='domestic':action='بخش واگذاری داخلی است؛ آن را به‌عنوان درخواست حمل اصلی پیگیری نکن.'
    elif a['kind']=='purchase' and not a['locations'].get('origin'):action='محل فعلی کالا را روشن کن: انبار داخل یا بارگیری در خارج؟'
    elif a['kind']=='rfq':action='اصل جاری استعلام، مهلت، هویت متقاضی و اختیار او برای همین بخش مسیر را بررسی کن.'
    elif a['kind'] in UP and base:action='نتیجه معامله، نام '+side+' یا نماینده مجاز او و واگذار نشدن حمل اصلی را مستند کن.'
    elif a['kind'] in UP:action='نتیجه خرید/فروش، محل تحویل و طرف مسئول حمل اصلی را پیدا کن.'
    else:action='این شاهد زمینه‌ای است؛ برای ساخت پرونده به سند نام‌دارِ همان پارت نیاز است.'
    return dict(base=base,alternatives=alt,seen=terms,side=side,reason=reason,action=action)

def mass_check(r,c):
    a=r['a'];goods=normal(c['goods']).lower();qs=analyze(r['body'],publisher=r['publisher'])['quantities'] if a.get('version')!='2.1.0' else a['quantities'];candidates=[];loose=False
    for q in qs:
        if q['unit'] not in ('t','kg') or (q.get('amount') is None and not q.get('range')) or q.get('role') not in ('حجم عرضه','حجم قرارداد','حجم خرید درخواستی','مقدار استعلام'):continue
        named=normal(q.get('item') or '').lower()
        if goods and named and goods!=named:continue
        if goods and not named and not (len(a['goods'])==1 and normal(a['goods'][0]).lower()==goods):loose=True;continue
        bounds=q.get('range') or [q['amount'],q['amount']];div=1000 if q['unit']=='kg' else 1;candidates.append((bounds[0]/div,bounds[1]/div))
    if len(candidates)!=1 or loose:return 'maybe','تناژ یکتای قابل‌انتساب به کالای هدف معلوم نیست؛ سقف، تعداد تجهیز و جمع اقلام قابل استفاده نیستند.'
    low,high=candidates[0];min_t=c['tons'];rng=f'{low:g}' if low==high else f'{low:g} تا {high:g}'
    if high<min_t:return 'no',f'{rng} تن؛ کمتر از حد {min_t:g} تن.'
    if low<min_t:return 'maybe',f'بازه {rng} تن از آستانه {min_t:g} تن عبور می‌کند؛ مقدار نهایی را بگیر.'
    return 'yes',f'{rng} تن در قلم سند؛ دست‌کم {min_t:g} تن. این عدد لزوماً حجم یک سفر نیست.'

def decide(r,c,day=None):
    a=r['a'];day=day or today();checks=[];anchor=False
    def add(k,s,n):checks.append((k,s,n))
    if r['effective'] not in ('new','follow','confirmed') or a['direction']=='internal' or r['level']=='conflict':return 'no',[('وضعیت','no','داخلی، بسته، منقضی یا متعارض است.')]
    if (c['stream']=='up' and (a['kind'] not in UP or r['effective']=='confirmed')) or (c['stream']=='rfq' and a['kind']!='rfq'):return 'no',[('نوع','no','این رویداد در جریان انتخاب‌شده نیست.')]
    if r['pub']:
        age=(day-date.fromisoformat(r['pub'])).days;add('تازگی','yes' if 0<=age<=c['days'] else 'no',f'{age} روز از انتشار؛ حد {c["days"]} روز')
    else:add('تازگی','maybe','تاریخ انتشار مشخص نیست؛ زمان مشاهده جای آن نیست.')
    if c['quality']=='original':add('اصالت','yes' if r['level']=='primary' else 'no','اصل ناشر' if r['level']=='primary' else 'اصل ناشر در دست نیست.')
    elif r['level']!='primary':add('اصالت','maybe','نمایه/بازنشر؛ اصل جاری باید بازیابی شود.')
    if c['source']:
        dm=r['domain'].lower();ok=dm==c['source'] or dm.endswith('.'+c['source']);anchor|=ok;add('منبع','yes' if ok else 'no',dm)
    if c['goods']:
        # Use item-level goods (incl. evidence-backed correction), not raw page/organisation names.
        g=normal(c['goods']).lower();known={normal(x).lower() for x in a['goods']};ok=g in known;anchor|=ok;add('کالا','yes' if ok else ('no' if known else 'maybe'),'، '.join(a['goods']) or 'کالای استخراج‌شده مشخص نیست؛ امکان اصلاح مستند در پرونده.')
    if c['hs']:
        h=a.get('hs','');prefix=c['hs'];st='yes' if h.startswith(prefix) else ('maybe' if not h or prefix.startswith(h) else 'no');anchor|=st=='yes';add('تعرفه',st,h or 'کد تصریح نشده است.')
    if c['direction']:
        dr=a['direction'];add('جهت','maybe' if dr=='unknown' else 'yes' if dr==c['direction'] else 'no',{'unknown':'نامعلوم','export':'صادرات','import':'واردات','transit':'ترانزیت','internal':'داخلی'}.get(dr,dr))
    for k,label in [('origin','مبدأ'),('destination','مقصد')]:
        if c[k]:
            name=a['locations'].get(k,'');cc=PL.get(normal(name).lower());st='maybe' if not cc else 'yes' if cc==c[k] else 'no';anchor|=st=='yes';add(label,st,name or 'نامعلوم؛ محل عبور را جایگزین نمی‌کنیم.')
    if c.get('tons') is not None:
        st,n=mass_check(r,c);add('وزن',st,n)
    if not anchor:add('لنگر تطبیق','no','هیچ کالا، تعرفه، کشور یا منبع هدف به‌طور مثبت منطبق نشده است.')
    return ('no' if any(x[1]=='no' for x in checks) else 'maybe' if any(x[1]=='maybe' for x in checks) else 'yes'),checks

def signature(pr,r,st,checks):
    sig=(pr['rev'],r['id'],r['hash'],r['effective'],r['level'],r['pub'],r['a']['kind'],r['a']['direction'],r['a']['locations'],r['a']['goods'],r['a']['quantities'],r['a'].get('hs'),st,[(k,s) for k,s,n in checks]);return fingerprint(jd(sig))

def list_items(db,pr,day=None):
    if not pr['active']:return []
    day=day or today();marks={x['doc']:x for x in db.execute('SELECT * FROM radar_marks WHERE profile=?',(pr['id'],))};result=[]
    # Archived/superseded/market rows are excluded before NLP/serialization.
    for x in db.execute("SELECT id FROM docs WHERE stage IN ('new','follow','confirmed') ORDER BY id"):
        r=get(db,x[0]);st,checks=decide(r,pr['c'],day)
        if pr['c']['stream']=='up' and db.execute("SELECT 1 FROM links WHERE srcdoc=? AND relation='rfq_for'",(r['id'],)).fetchone():continue
        if st=='no':continue
        sig=signature(pr,r,st,checks);m=marks.get(r['id']);state='new';until='';note=''
        if m and sig==m['signature']:
            until=m['until_day'];note=m['note'];state=m['state'];state='new' if state=='later' and until<=day.isoformat() else state
        result.append(dict(r=r,match=st,checks=checks,state=state,until=until,note=note,sig=sig,trade=traffic(r)))
    return sorted(result,key=lambda x:(x['match']!='yes',-x['r']['score'], -(date.fromisoformat(x['r']['pub']).toordinal() if x['r']['pub'] else 0),-x['r']['id']))

def mark(db,pr_id,i,p):
    pr=profile(db,pr_id);r=get(db,i);st,checks=decide(r,pr['c']);sig=signature(pr,r,st,checks)
    if not pr['active'] or st=='no' or sig!=p.get('sig') or pr['c']['stream']=='up' and db.execute("SELECT 1 FROM links WHERE srcdoc=? AND relation='rfq_for'",(i,)).fetchone():raise ValueError('نتیجه یا معیار تغییر کرده؛ فهرست را تازه کن.')
    state=p.get('state','');until=iso(p.get('until')) if state=='later' else '';note=normal(p.get('note',''))[:500]
    if state not in STATE:raise ValueError('وضعیت صندوق نامعتبر است.')
    if state=='later' and not today().isoformat()<until<=(today()+timedelta(days=90)).isoformat():raise ValueError('تاریخ یادآوری باید در ۱ تا ۹۰ روز آینده باشد.')
    db.execute('INSERT INTO radar_marks VALUES(?,?,?,?,?,?,?) ON CONFLICT(profile,doc) DO UPDATE SET signature=excluded.signature,state=excluded.state,until_day=excluded.until_day,note=excluded.note,updated=excluded.updated',(pr_id,i,sig,state,until,note,now()));log(db,'radar_mark',i,'کاربر محلی',f'#{pr_id} {state} {until} {note}')

def differences(old,new):
    def flat(r):
        a=r['a'];return {'عنوان':r['title'],'کیفیت منبع':r['level'],'نوع رویداد':a['kind'],'جهت':a['direction'],'کالا':sorted(a['goods']),'مقادیر، واحد و نقش':[(q['amount'],q['unit'],q['role'],q.get('item'),q.get('range')) for q in a['quantities']],'مبدأ':a['locations'].get('origin'),'مقصد':a['locations'].get('destination'),'عبور':a['locations'].get('via'),'مرجع':a['reference'],'مهلت پیشنهاد':a['deadline'],'پنجره بارگیری':a.get('load_window'),'تحویل نسبی':a['relative'],'شرط تحویل':a['terms'],'تعرفه':a.get('hs')}
    a,b=flat(old),flat(new);return [(k,a[k],b[k]) for k in a if a[k]!=b[k]]
