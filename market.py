"""Market series stay distinct from lot-level evidence. First-observed timestamp is immutable; revisions append."""
import csv,io,statistics as st,math
from store import *
FIELDS=['dataset','commodity','direction','market','period','frequency','measure','unit','value','published','url']
MEASURES={'offer':'حجم عرضه','traded':'حجم معامله','demand':'حجم تقاضای تابلو','output':'تولید','export_sales':'فروش صادراتی','fx_rate':'نرخ حواله','border_weight':'وزن عبوری'}
FREQ={'week':7,'day':1,'week_session':7,'month':30};KEY=('dataset','commodity','direction','market','frequency','unit');
def schema(db):db.executescript('''CREATE TABLE IF NOT EXISTS market_seq(id INTEGER PRIMARY KEY,dataset TEXT,commodity TEXT,direction TEXT,market TEXT,period TEXT,frequency TEXT,measure TEXT,unit TEXT,value REAL,published TEXT,url TEXT,seen TEXT,basis TEXT,UNIQUE(dataset,commodity,direction,market,period,frequency,measure,unit,published,url,value));CREATE INDEX IF NOT EXISTS ms_period ON market_seq(period);''')
def load(db,rows,basis,actor):
    req(basis,'مبنای مجاز استفاده',600);req(actor,'عامل ورود',100);n=0
    if not 1<=len(rows)<=1000:raise ValueError('بین ۱ تا ۱۰۰۰ مشاهده وارد کن.')
    for j,x in enumerate(rows,1):
        try:
            v={k:req(x.get(k),k,3000 if k=='url' else 200) for k in FIELDS};url_ok(v['url']);v['period']=iso(v['period']);v['published']=iso(v['published']);v['value']=float(normal(v['value']).replace('٫','.').replace('٬',''))
            if v['period']>v['published'] or v['published']>today().isoformat() or not math.isfinite(v['value']) or v['value']<0 or v['measure'] not in MEASURES or v['frequency'] not in FREQ or v['direction'] not in DIRECTIONS:raise ValueError('مقدار، تاریخ، جهت یا نوع شاخص نامعتبر است')
            n+=db.execute('INSERT OR IGNORE INTO market_seq('+','.join(FIELDS)+',seen,basis) VALUES('+','.join(['?']*13)+')',[v[k] for k in FIELDS]+[now(),basis]).rowcount
        except (TypeError,ValueError) as exc:raise ValueError(f'ردیف {j}: {exc}')
    log(db,'series_import',None,actor,f'{n}/{len(rows)} | '+basis);return n

def features(rows,asof=None):
    nowdate=asof or today().isoformat();buckets={};last={}
    for x in sorted(rows,key=lambda x:(x['published'],x['seen'],x['id'])):
        if x['published']>nowdate or x['seen'][:10]>nowdate:continue
        key=tuple(x[k] for k in KEY);last[(key,x['period'],x['measure'])]=x
    for (key,p,m),x in last.items():buckets.setdefault((key,m),[]).append(x)
    out=[]
    for (k,m),series in buckets.items():
        ss=sorted(series,key=lambda x:x['period']);x=ss[-1];values=[p['value'] for p in ss[:-1][-12:]];pr=ss[-2] if len(ss)>1 else None;gap=(date.fromisoformat(x['period'])-date.fromisoformat(pr['period'])).days if pr else None;expected=FREQ[x['frequency']];comparable=gap==expected if x['frequency']!='month' else gap in (28,29,30,31);chg=100*(x['value']/pr['value']-1) if pr and pr['value'] and comparable else None
        vals=ss[-13:];gaps=[(date.fromisoformat(b['period'])-date.fromisoformat(a['period'])).days for a,b in zip(vals,vals[1:])];regular=all(v==expected if x['frequency']!='month' else 28<=v<=31 for v in gaps);z=None
        if len(values)>=8 and regular:
            md=st.median(values);mad=st.median(abs(v-md) for v in values);z=0.67449*(x['value']-md)/mad if mad>0 else None
        ft=last.get((k,x['period'],'traded'));of=last.get((k,x['period'],'offer'));ratio=ft['value']/of['value'] if ft and of and 0<of['value'] and ft['value']<=of['value'] else None
        out.append(dict(**{f:x[f] for f in FIELDS},n=len(ss),previous=pr['value'] if pr else None,gap=gap,change=round(chg,2) if chg is not None else None,z=round(z,2) if z is not None else None,absorption=round(ratio,4) if ratio is not None and m=='offer' else None,comparable=comparable,previous_period=pr['period'] if pr else '',unusual=bool(z is not None and abs(z)>=3.5)))
    return sorted(out,key=lambda r:(r['unusual'],r['period'],r['commodity']),reverse=True)
