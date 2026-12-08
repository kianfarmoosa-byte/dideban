"""Conservative rule engine; no third-party runtime dependency. Positions refer to normalized text."""
import re,unicodedata,hashlib
from datetime import date,timedelta,datetime,timezone
VERSION='2.1.0'
def now():return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
def today():return datetime.now(timezone.utc).date()
def normal(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s)).translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك\u200c\u200f','01234567890123456789یک  '))).strip()
def fingerprint(s):return hashlib.sha256(normal(s).encode()).hexdigest()
# Jalali ↔ Gregorian for modern civil dates; round-trip prevents accepting Esfand 30 in common years.
def _jstart(y):
    breaks=[-61,9,38,199,426,686,756,818,1111,1181,1210,1635,2060,2097,2192,2262,2324,2394,2456,3178];gy=y+621;j=-14;prev=breaks[0]
    for b in breaks[1:]:
        jump=b-prev
        if y<b:break
        j+=(jump//33)*8+(jump%33)//4;prev=b
    n=y-prev;j+=n//33*8+(n%33+3)//4
    if jump%33==4 and jump-n==4:j+=1
    g=gy//4-((gy//100+1)*3)//4-150
    return date(gy,3,20+j-g)
def iso(s):
    s=normal(s or '');
    if not s:return ''
    m=re.fullmatch(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})',s)
    if not m:raise ValueError('تاریخ را به صورت ۱۴۰۵/۰۹/۱۷ یا 2026-12-08 وارد کن.')
    y,mo,d=map(int,m.groups())
    if 1200<=y<=1599:
        start=_jstart(y);length=31 if mo<=6 else 30 if mo<12 else (_jstart(y+1)-start).days-336
        if not 1<=mo<=12 or not 1<=d<=length:raise ValueError('تاریخ شمسی نامعتبر است.')
        return (start+timedelta(days=(mo-1)*31 if mo<=6 else 186+(mo-7)*30)+timedelta(days=d-1)).isoformat()
    if 1900<=y<=2199:return date(y,mo,d).isoformat()
    raise ValueError('سال خارج از دامنه است.')
KIND={'contract':'قرارداد خارجی با تحویل آتی','offer':'مزایده فروش صادراتی','purchase':'خرید خارجی/کالای وارداتی','market_offer':'عرضه بازار','trade':'معامله بازار','policy':'سیاست ثبت سفارش','transit_plan':'برنامه ترانزیت','rfq':'استعلام حمل','logistics':'خدمات لجستیکی نامعین','arrived':'کالای رسیده یا حمل انجام‌شده','domestic':'بخش داخلی زنجیره','capacity':'عرضه ظرفیت ناوگان','history':'عملکرد گذشته / آمار کلان','fair':'رویداد نمایشگاهی','closed':'لغو یا واگذاری','unknown':'نیازمند تفسیر'}
DIRECTIONS={'export':'صادرات','import':'واردات','transit':'ترانزیت','internal':'داخلی','unknown':'نامعلوم'}
LEVELS={'primary':'صفحه اصلی ناشر','index':'نمایه ناشر، بدون اصل سند','secondary':'رسانه/بازنشر','conflict':'تعارض نمایه و اصل'}
RULES=[('closed',r'(?:مناقصه|مزایده|حمل|فراخوان|استعلام).{0,30}(?:لغو (?:شد|گردید)|ابطال شد|واگذار شد)|حمل کننده انتخاب شد|بدون درخواست حمل|نیاز به حمل ندارد'),('capacity',r'کامیون خالی|ظرفیت خالی ناوگان|empty trucks? available'),('arrived',r'در گمرکات موجود|حمل شد|ارسال شد(?:[.، ]|$)|was used by india to send'),('domestic',r'از مبدا انبار صاحب کالا به مقصد بندرعباس|حمل داخلی|حمل از کارخانه تا بندر'),('rfq',r'استعلام (?:نرخ |قیمت |کرایه )?(?:حمل|کرایه)|درخواست (?:نرخ حمل|حمل بین المللی)|دعوت از (?:شرکت های حمل|حمل کنندگان)|freight (?:rfq|quotation)'),('logistics',r'فورواردینگ|تشریفات گمرکی|انبارداری'),('policy',r'(?:ثبت سفارش واردات|پنجره ثبت سفارش|سهمیه واردات)'),('history',r'گزارش فعالیت ماهانه|اقلام کالاهای دریافت کننده ارز|آمار تجارت خارجی|تخلیه و بارگیری انجام شده'),('trade',r'تالار صادراتی.{0,450}(?:معامله شد|دادوستد)'),('market_offer',r'تالار صادراتی.{0,150}عرضه|عرضه.{0,60}تالار صادراتی'),('transit_plan',r'برنامه ترانزیت|ترانزیت.{0,75}از طریق ایران|assistance to afghanistan.{0,100}chabahar'),('contract',r'(?:انعقاد قرارداد|قرارداد فروش|قرارداد خرید).{0,70}(?:صادرات|خارجی|واردات).{0,120}(?:تحویل|بارگیری)'),('offer',r'مزایده.{0,160}(?:صادراتی|فروش بین المللی)|صادراتی.{0,70}مزایده|فروش بیلت آلیاژی صادراتی'),('purchase',r'خرید خارجی|مناقصه خرید.{0,120}وارداتی|تأمین و واردات'),('fair',r'پاویون|شرکت در نمایشگاه|مشارکت کنندگان نمایشگاه')]
GOODS={'کلینکر':r'کلین[کگ]ر','بیلت فولادی':r'بیلت|شمش فولاد|steel billet','سیمان':r'سیمان','گوشت منجمد':r'گوشت گوساله(?: منجمد)?','ذرت':r'ذرت','گندم':r'گندم|wheat','قیر':r'قیر','فولاد':r'فولاد','گوگرد':r'گوگرد','روغن خام':r'روغن خام','برنج':r'برنج','شکر':r'شکر','کاسه نمد':r'کاسه نمد','تایر':r'تایر','موز':r'موز','کاکائو':r'کاکائو','پسته':r'پسته','عایق رطوبتی':r'عایق رطوبتی','سنگ آهن':r'سنگ آهن','سیم و کابل':r'کابل','گندله':r'گندله','مواد شیمیایی':r'مواد شیمیایی'}
# Place type is important: named delivery point, via, origin and final destination have different meanings.
PL={'بندرعباس':'IR','بندر عباس':'IR','اشکذر':'IR','یزد':'IR','تهران':'IR','بندر نگین بوشهر':'IR','بندرنگین بوشهر':'IR','چابهار':'IR','فرودگاه امام خمینی':'IR','ایران':'IR','بوشهر':'IR','شانگهای':'CN','چین':'CN','بوسان':'KR','کره جنوبی':'KR','برزیل':'BR','عمان':'OM','روسیه':'RU','افغانستان':'AF','هند':'IN','ترکیه':'TR','عراق':'IQ','امارات':'AE','قزاقستان':'KZ','آذربایجان':'AZ','ارمنستان':'AM','مسکو':'RU','بندر جبل علی':'AE','هامبورگ':'DE','آلمان':'DE','پاکستان':'PK','india':'IN','afghanistan':'AF','chabahar':'IR'}
QNUM=r'(?:یک|\d+(?:[,٬،.٫]\d+)*)(?:\s*هزار(?:\s*(?:و\s*)?\d+)?)?'
QRE=re.compile(r'(?<![\d.٫])('+QNUM+r')(?:\s*\(پانصد\))?\s*(metric tonnes?|tonnes?|mt\b|کیلوگرم|تن(?=\s|[،.,|]|$)|کانتینر|(?:دستگاه\s+)?واگن)',re.I)
def asnum(s):
    if 'هزار' in s:
        a,b=s.split('هزار');a=asnum(a.strip());return a*1000+int(b.strip(' و') or 0) if a is not None else None
    if s=='یک':return 1
    if re.fullmatch(r'\d{1,3}(?:[,،٬]\d{3})+',s):return int(re.sub(r'[,،٬]','',s))
    if s.isdigit():return int(s)
    if re.fullmatch(r'\d+[.٫]\d{1,2}',s):return float(s.replace('٫','.'))
    return None

def analyze(text,title='',publisher=''):
    t=normal(title+' | '+text);l=t.lower();ev=[];flags=[]
    def put(f,v,m):
        ev.append({'field':f,'value':v,'start':m.start(),'end':m.end(),'quote':t[m.start():m.end()]});return v
    kind='unknown'
    for k,p in RULES:
        m=re.search(p,l,re.I)
        if m:kind=put('رویداد',k,m);break
    goods=[]
    for g,p in GOODS.items():
        m=re.search(p,l)
        if m:goods.append(put('کالای احتمالی',g,m))
    quantities=[];seen=set()
    # Guard numerical ranges: 12 to 20 tonnes is not an exact 20-tonne load.
    numrange=re.compile(r'(?<![\d.٫])(?:بین\s+)?('+QNUM+r')\s*(?:(تن|کیلوگرم)\s*)?(?:تا|الی|–|—|(?<=\s)و(?=\s))\s*('+QNUM+r')\s*(تن|کیلوگرم)(?!\w)',re.I)
    spans=[]
    for rr in numrange.finditer(t):
        if ' و ' in rr[0] and 'بین ' not in rr[0]:continue
        first,last=asnum(rr[1]),asnum(rr[3]); same=not rr[2] or rr[2]==rr[4]
        role={'offer':'حجم عرضه','purchase':'حجم خرید درخواستی','rfq':'مقدار استعلام','contract':'حجم قرارداد'}.get(kind,'مقدار مذکور');unit='t' if rr[4]=='تن' else 'kg';item=next((g for g,p in GOODS.items() if re.match(p,t[rr.end():].strip(),re.I)),None)
        ok=first is not None and last is not None and first<=last and same and not ('هزار' in rr[3] and 'هزار' not in rr[1] and not rr[2]);spans.append((rr.start(),rr.end()));quantities.append(dict(amount=None,unit=unit,role=role,item=item,tolerance=None,range=[first,last] if ok else None,raw=rr[0]));put('بازه مقدار',rr[0],rr)
        if not ok:flags.append('بازه مبهم یا واحدها متفاوت؛ بازبینی مقدار لازم است')
    for m in QRE.finditer(t):
        if any(i<=m.start()<j for i,j in spans):continue
        n=asnum(m[1]);unit=m[2].lower();unit='t' if unit in ['تن','metric tonnes','metric tonne','tonnes','tonne','mt'] else 'kg' if unit=='کیلوگرم' else 'wagon' if 'واگن' in unit else 'container';tail=t[m.end():].strip();left=t[max(0,m.start()-18):m.start()]
        if n is None and 'دشتستان' in publisher and re.fullmatch(r'(30|50)[٫.]000',m[1]):n=int(re.sub(r'[٫.]','',m[1]));flags.append('هزارگان ناشر: با عنوان سند تطبیق داده شود')
        if n is None:flags.append('جداکننده مبهم؛ مقدار قطعی ثبت نشد')
        role={'offer':'حجم عرضه','market_offer':'حجم عرضه','purchase':'حجم خرید درخواستی','contract':'حجم قرارداد','trade':'حجم معامله','transit_plan':'کل برنامه','arrived':'عملکرد گذشته','rfq':'مقدار استعلام'}.get(kind,'مقدار مذکور');pct=None
        if re.search(r'تا سقف|حداکثر|حد اکثر|حدود ظرفیت|ظرفیت سالانه',left) or re.match(r'(?:در سال|سالانه)',tail):role='سقف قرارداد'
        if tail.startswith(('محصول است که شامل','محصول شامل')):role='جمع تالار'
        if re.match(r'\(±\s*\d+%\) for each Grade',tail,re.I):role='به ازای هر گرید'
        pm=re.match(r'\(?\s*(?:±|\+/-|با تلرانس)\s*(\d+(?:\.\d+)?)\s*(?:%|٪|درصد)',tail)
        if pm:pct=float(pm[1]);pct=pct if pct<=100 else None
        item=next((g for g,p in GOODS.items() if re.match(r'(?:of |حامل )?(?:'+p+')',tail,re.I)),None)
        q={'amount':n,'unit':unit,'role':role,'item':item,'tolerance':pct,'range':[round(n*(1-pct/100),3),round(n*(1+pct/100),3)] if n is not None and pct is not None else None,'raw':m.group()}
        ident=(n,unit,role,item,m.group());
        if ident not in seen:quantities.append(q);seen.add(ident)
        put('مقدار',role,m)
    places='|'.join(map(re.escape,sorted(PL,key=len,reverse=True)));loc={}
    for key,p in {'origin':r'(?:از (?:مبدأ |مبدا |کشور )?|مبدأ[: ]+|مبدا[: ]+)','destination':r'(?:به (?:مقصد |کشور )?|مقصد[: ]+)','via':r'(?:از طریق (?:بندر )?|عبور از |through )'}.items():
        m=re.search(p+'('+places+')',l,re.I)
        if m:loc[key]=put(key,m[1],m)
    o,d,v=[PL.get(loc.get(k,'')) for k in ('origin','destination','via')];dr='unknown'
    if o and d:
        if o==d=='IR':dr='internal'
        elif o=='IR' and d!='IR':dr='export'
        elif d=='IR' and o!='IR':dr='import'
        elif o!='IR' and d!='IR' and v=='IR':dr='transit'
    if kind=='domestic':dr='internal'
    elif dr=='unknown' and kind in ('offer','contract','trade','market_offer') and ('صادراتی' in l or 'صادرات' in l):dr='export'
    elif kind=='transit_plan':dr='transit'
    if 'وارداتی' in t and not (o and d):flags.append('کالای وارداتی لزوماً حمل خارجی آتی ندارد')
    if kind=='rfq' and dr=='internal':flags.append('بخش مورد درخواست داخلی است')
    g=lambda pat:re.search(pat,t,re.I)
    terms=[put('شرط تجاری',m[1].upper(),m) for m in re.finditer(r'\b(FCA|FOB|CFR|CIF|CPT|CIP|EXW|DAP|DDP|DPU|FAS)\b',t,re.I)]
    rel=g(r'\d+ days after receipt of advance payment|(?:یک|\d+) ماهه|(?:\d+|یک) روز پس از (?:وصول |دریافت )?پیش پرداخت');window=put('تحویل نسبی',rel.group(),rel) if rel else ''
    ref=g(r'IASCO-EXPT[- ]\d+(?:-\d+)?|\d{2,4}/[خ/م]+/\d{4}|(?:شماره (?:فراخوان|مرجع|نیاز|مناقصه)\s*[:：]?\s*)([A-Z\d][\w/-]{1,35})');reference=put('مرجع',(ref.group(1) or ref.group()),ref) if ref else ''
    deadline='';dm=g(r'(?:مهلت (?:جدید )?(?:ارسال|تحویل اسناد|ارائه پیشنهاد|پاسخ)|تا پایان روز)[^|؛.]{0,65}?(1[34]\d{2}[/-]\d{1,2}[/-]\d{1,2}|20\d{2}-\d{2}-\d{2})')
    if dm:
        try:deadline=put('مهلت پیشنهاد',iso(dm[1]),dm)
        except ValueError:flags.append('تاریخ مبهم یا نامعتبر')
    else:
        dm=g(r'deadline for offer submission:\s*(?:[a-z]+, )?([a-z]+ \d{1,2}, \d{4})')
        if dm:
            try:deadline=put('مهلت پیشنهاد',datetime.strptime(dm[1],'%B %d, %Y').date().isoformat(),dm)
            except ValueError:pass
    pack=next((s for s in ['فله','کانتینر','کارتنی','بسته بندی'] if s in t),'');cold=next((s for s in ['منجمد','یخچالی','فاسدشدنی'] if s in t),'')
    hm=g(r'(?:ردیف تعرفه|کد تعرفه|HS(?: Code)?)\s*[:：]?\s*(\d{6,8})(?!\d)');hs=put('تعرفه تصریح شده',hm[1],hm) if hm else ''
    lm=g(r'(?:بارگیری|آماده بارگیری|تاریخ حمل)\s*(?:از|در)?\s*(?:تاریخ)?\s*((?:1[34]\d{2}|20\d{2})[/-]\d{1,2}[/-]\d{1,2})(?:\s*تا\s*((?:1[34]\d{2}|20\d{2})[/-]\d{1,2}[/-]\d{1,2}))?');load_window=[]
    if lm:
        try:
            load_window=[iso(lm[1]),iso(lm[2] or lm[1])]
            if load_window[0]>load_window[1]:raise ValueError('order')
            put('پنجره بارگیری', ' / '.join(load_window),lm)
        except ValueError:load_window=[];flags.append('پنجره بارگیری نامعتبر؛ بررسی انسانی لازم است')
    if terms and len(set(terms))>1:flags.append('شرط جایگزین ممکن است؛ قرارداد جاری تعیین‌کننده است')
    if not loc.get('destination'):flags.append('مقصد نهایی احراز نشده')
    return dict(kind=kind,direction=dr,goods=goods,quantities=quantities,locations=loc,terms=terms,relative=window,reference=reference,deadline=deadline,pack=pack,cold=cold,hs=hs,load_window=load_window,flags=flags,evidence=ev,normalized=t,version=VERSION)

BASE={'contract':48,'offer':38,'purchase':28,'transit_plan':30,'market_offer':12,'trade':16,'policy':10,'fair':5,'rfq':0,'logistics':5}
def priority(a,level,published,stage='new',asof=None):
    td=asof or today();blocked=stage in ('archived','rejected','superseded','quarantine') or level=='conflict' or a['direction']=='internal' or a['kind'] in ('closed','arrived','capacity','history','domestic','rfq') or a.get('deadline','') and a['deadline']<td.isoformat()
    age=(td-date.fromisoformat(published)).days if published else None
    if age is not None and (age>90 or age<0):blocked=True
    if blocked:return 0,'خارج از صف پیش‌بینی؛ سابقه، استعلام، تعارض یا انقضا'
    base=BASE.get(a['kind'],0);parts=[base,{'primary':12,'index':6,'secondary':3}.get(level,0),5*bool(a['goods']),8*any(q['amount'] is not None for q in a['quantities']),8*bool(a['locations'].get('destination') and a['locations'].get('origin')),5*bool(a['relative']),6 if age is not None and 0<=age<=7 else 3 if age is not None and age<=30 else 0]
    return (min(sum(parts),99) if base else 0),'مرحله + اصالت + کالا + مقدار + مسیر + زمان تحویل + تازگی: '+' + '.join(map(str,parts))
