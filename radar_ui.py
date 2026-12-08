from urllib.parse import urlencode
from pathlib import Path
from collections import Counter
from screens import E,field,select,form,box,badge,hero,table,link
import radar
from store import DIRECTIONS,KIND,now,normal

def hidden(k,v):return '<input name="'+E(k)+'" value="'+E(v)+'" type="hidden">'
def form_profile(tok,pr=None):
    c=(pr or {}).get('c',{});i=(pr or {}).get('id',0);countries={'':'همه / بدون شرط',**radar.COUNTRIES};f=field('name','نام پروفایل',(pr or {}).get('name',''),required=True)+select('stream','جریان مورد نظر',radar.STREAM,c.get('stream','up'))+field('goods','نام کالا طبق کارت استخراج، مانند پسته',c.get('goods',''))+field('hs','پیشوند تعرفه: ۴، ۶ یا ۸ رقم',c.get('hs',''))+select('direction','جهت',{'':'همه','export':'صادرات','import':'واردات','transit':'ترانزیت'},c.get('direction',''))+select('origin','کشور مبدأ',countries,c.get('origin',''))+select('destination','کشور مقصد',countries,c.get('destination',''))+field('tons','حداقل وزن قلم سند، تن',c.get('tons') or '')+field('days','حداکثر عمر سند (روز)',c.get('days',45))+select('quality','منبع',{'all':'همه؛ بازنشر برای راستی‌آزمایی','original':'فقط اصل ناشر'},c.get('quality','all'))+field('source','محدود به دامنه، اختیاری',c.get('source',''))+hidden('rev',(pr or {}).get('rev',0));return form('profile-save',f,'ذخیره معیارهای پایش',i,tok)
def checks(items):return table(['معیار','نتیجه','دلیل'],[(E(k),badge({'yes':'سازگار','maybe':'نامعلوم','no':'مغایر'}[s]),E(n)) for k,s,n in items])
def actioncard(r):
    v=radar.traffic(r);rows=[('شرط پایه یا تنها شرط تشخیص‌داده‌شده',v['base'] or 'نامعلوم'),('سایر شرط‌های دیده‌شده','، '.join(v['alternatives']) if v['base'] else '، '.join(v['seen'])),('طرف محتمل ترتیب‌دهنده حمل اصلی',v['side']),('مبنای تفسیر',v['reason']),('گام بعدی',v['action'])];return box('چه کسی احتمالاً حمل اصلی را سفارش می‌دهد؟',table(['موضوع','نتیجه'],[(E(k),E(val or '—')) for k,val in rows])+'<small>تفسیر شرط، جای قرارداد نهایی و اختیار سفارش حمل نیست. <a href="'+E(radar.ICC)+'" target="_blank" rel="noreferrer">مرجع قواعد: ICC Academy</a></small>')
def selected(items,p):return [x for x in items if (p.get('state','new')=='all' or x['state']==p.get('state','new')) and (p.get('match','all')=='all' or x['match']==p.get('match','all'))]
def page(db,p,tok):
    ids=[radar.profile(db,r[0]) for r in db.execute('SELECT id FROM profiles ORDER BY active DESC,id')];pr=radar.profile(db,p['profile']) if p.get('profile') else (ids[0] if ids else None);pid=pr['id'] if pr else 0;s=hero('پایش هدفمند','رادار فرصت‌ها','منطبق یعنی معیارهای همین پروفایل در سند دیده شد، نه اینکه درخواست حمل باز و تأییدشده است. شاخص‌های بازار جدا می‌مانند.')
    if db.execute("SELECT v FROM meta WHERE k='mode'").fetchone()[0]=='demo':s+=box('تمرین با چهار حالت مرزی','<p>چهار سند ساختگی اضافه کن تا تفاوت وزن نامطمئن، مقصد نامعلوم، تناژ ناکافی و مسیر متفاوت را ببینی. دو مورد اخیر عمداً از صندوق این مسیر کنار می‌مانند.</p>'+form('radar-examples','','افزودن چهار مثال آموزشی',tok=tok),True)
    if ids:s+=box('انتخاب پروفایل','<div class="row">'+''.join('<a class="btn '+('' if x['id']==pid else 'alt')+'" href="/radar?profile='+str(x['id'])+'">'+E(x['name'])+(' (غیرفعال)' if not x['active'] else '')+'</a>' for x in ids)+'</div>')
    s+=box('ساخت پروفایل جدید',form_profile(tok),bool(pr))
    if not pr:return s+'<p class="warn">ابتدا یک پروفایل بساز. مثال: «پسته» + «عمان» + «۱۵ تن». برای آغاز کار درج همه معیارها لازم نیست.</p>'
    s+=box('تنظیمات «'+pr['name']+'»',form_profile(tok,pr)+form('profile-toggle',hidden('rev',pr['rev']),'توقف پایش' if pr['active'] else 'فعال‌سازی مجدد',pid,tok),True)
    items=radar.list_items(db,pr);cc=Counter(x['state'] for x in items);mc=Counter(x['match'] for x in items);s+='<div class="cards">'+''.join('<div class="card">'+E(l)+'<strong>'+str(n)+'</strong></div>' for l,n in [('منطبق با معیارها',mc['yes']),('نیازمند مدرک',mc['maybe']),('تازه',cc['new']),('برای یادآوری',cc['later'])])+'</div>'
    f=hidden('profile',pid)+select('state','وضعیت صندوق',{'all':'همه وضعیت‌ها',**radar.STATE},p.get('state','new'))+select('match','نتیجه انطباق',{'all':'هر دو','yes':'منطبق','maybe':'نیازمند مدرک'},p.get('match','all'));s+='<form action="/radar" method="get"><div class="grid">'+f+'<button>نمایش</button></div></form>';res=selected(items,p);pg=max(1,int(p.get('page',1)));n=25;s+='<p><small>'+str(len(res))+' نتیجه در نمای انتخابی • ترتیب: کامل بودن انطباق، اولویت، تازگی. </small><a href="/digest?profile='+str(pid)+'">گزارش مستقلِ موارد تازه همین پروفایل</a></p>'
    if not res:s+='<p class="empty">در این نما موردی نیست. می‌توانی حالت «همه وضعیت‌ها» را انتخاب کنی یا در پایین یک شاهد را مستقیم بیازمایی.</p>'
    for x in res[(pg-1)*n:pg*n]:
        r=x['r'];why='؛ '.join(k+': '+z for k,status,z in x['checks'] if status=='maybe');s+='<section class="box radar-card"><small>'+E(r['publisher'])+' · '+E(KIND[r['a']['kind']])+' · '+E(r['pub'] or 'تاریخ نامعلوم')+'</small><h2>'+link(r['id'],r['title'])+'</h2><div class="row">'+badge(radar.MATCH[x['match']])+badge(radar.STATE[x['state']])+badge('اولویت پیش‌نگر: '+str(r['score']))+'</div>'+('<p class="warn">'+E(why)+'</p>' if why else '')+'<p><b>اقدام بعدی: </b>'+E(x['trade']['action'])+'</p>'+('<p>یادداشت: '+E(x['note'])+'</p>' if x['note'] else '')+('<p>سررسید: '+E(x['until'])+'</p>' if x['state']=='later' else '')+box('چرا اینجا آمده؟',checks(x['checks']),True)+box('تغییر وضعیت در این صندوق',form('radar-mark',hidden('profile',pid)+hidden('sig',x['sig'])+select('state','وضعیت',radar.STATE,x['state'])+field('until','تاریخ یادآوری (فقط برای تعویق)',x['until'])+field('note','یادداشت داخلی',x['note']),'ثبت',r['id'],tok),True)+'</section>'
    s+='<div class="row">'+''.join('<a href="/radar?'+E(urlencode({**p,'profile':pid,'page':v}))+'">'+txt+'</a>' for v,txt in [(pg-1,'قبلی'),(pg+1,'بعدی')] if 1<=v<=(len(res)+n-1)//n)+'</div>'
    s+=box('چرا یک شاهد دیده نمی‌شود؟','<form action="/radar-check" method="get"><div class="grid">'+hidden('profile',pid)+field('id','شماره شاهد',typ='number',required=True)+'<button>آزمون شاهد بدون تغییر داده</button></div></form>');return s

def checkpage(db,p):
    pr=radar.profile(db,p['profile']);r=radar.get(db,int(p['id']));st,rows=radar.decide(r,pr['c']);
    if pr['c']['stream']=='up' and db.execute("SELECT 1 FROM links WHERE srcdoc=? AND relation='rfq_for'",(r['id'],)).fetchone():st='no';rows.append(('ترتیب زمانی','no','استعلام همین پارت قبلاً پیوند داده شده است.'))
    return hero('عیب‌یابی تطبیق',radar.MATCH[st],pr['name'])+'<p>'+link(r['id'],r['title'])+'</p>'+checks(rows)+('<p class="warn">پروفایل غیرفعال است؛ نتیجه فقط تشخیصی است.</p>' if not pr['active'] else '')+actioncard(r)

def digest(db,mode,pid=0):
    pr=[radar.profile(db,pid)] if pid else [radar.profile(db,r[0]) for r in db.execute('SELECT id FROM profiles WHERE active=1 ORDER BY id')];h=hero('گزارش محلی • '+('تمرینی' if mode=='demo' else 'عملیاتی'),'خلاصه فرصت‌های تازه','زمان تولید (UTC): '+now()+' • یک مورد می‌تواند در بیش از یک پروفایل بیاید. اعداد را به‌عنوان تعداد محموله جمع نزن.')
    if mode=='demo':h+='<p class="warn">این گزارش نمایشی است؛ موارد «سرو» ساختگی هستند. هیچ سفارش زنده‌ای معرفی نمی‌شود.</p>'
    if not pr:h+='<p>هیچ پروفایل فعالی در این محیط ثبت نشده است.</p>'
    for pf in pr:
        aa=[x for x in radar.list_items(db,pf) if x['state']=='new'];h+=box(pf['name']+' • '+radar.STREAM[pf['c']['stream']],table(['شاهد و مرجع','انطباق','دلیل / مدرک کم','گام بعدی'],[(f'<a href="{E(x["r"]["url"])}" rel="noreferrer">{E(x["r"]["title"])}</a><br><small>#{x["r"]["id"]} · {E(x["r"]["publisher"])}</small>',E(radar.MATCH[x['match']]),E('؛ '.join(k+': '+n for k,_,n in x['checks'])),E(x['trade']['action'])) for x in aa],'مورد تازه‌ای ندارد.'))
    return '<!doctype html><html dir="rtl" lang="fa"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>گزارش رادار دیده‌بان</title><style>'+Path(__file__).with_name('assets').joinpath('style.css').read_text(encoding='utf-8')+'@media print{body{background:#fff}section{break-inside:avoid}}</style><body><main>'+h+'<p><small>این گزارش یک تصویر ثابت از صندوق است. «منطبق» جای تأیید انسانی را نمی‌گیرد. باز کردن نشانی‌های مرجع اختیاری است.</small></p></main></body></html>'

def diffcard(db,r):
    prev=r.get('previous')
    if not prev:
        m=db.execute("SELECT target FROM links WHERE srcdoc=? AND relation='revision' ORDER BY id DESC LIMIT 1",(r['id'],)).fetchone();prev=m[0] if m else None
    if not prev:return ''
    older=radar.get(db,prev);rows=radar.differences(older,r);from json import dumps
    def fmt(v):return E(dumps(v,ensure_ascii=False) if isinstance(v,(tuple,list,dict)) else v if v not in (None,'') else 'نامعلوم')
    return box('تغییر نسبت به نسخه قبلی', '<p>'+link(prev,'باز کردن نسخه قبلی #'+str(prev))+'</p>'+table(['فیلد','قبل','بعد'],[(E(k),fmt(v),fmt(w)) for k,v,w in rows],'متن تغییر کرده ولی فیلد ساختاریافته متفاوتی پیدا نشد؛ متن دو نسخه را بررسی کن.'))
