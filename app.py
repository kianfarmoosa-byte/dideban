#!/usr/bin/env python3
"""Dideban local single-user server. Python >=3.9. No external packages for the core."""
import argparse,threading,webbrowser,secrets,io,re,sys,tempfile,time,traceback
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,quote
from contextlib import closing
import collect,market,screens as ui,radar,radar_ui as ru,tg,tg_ui as tgui
from store import *
def csvbytes(rows):
    # Spreadsheet formula guard; JSON preserves the exact original values.
    buff=io.StringIO(newline='');w=csv.writer(buff)
    for row in rows:w.writerow([("'"+str(x)) if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x for x in row]);
    return buff.getvalue().encode('utf-8-sig')
def parsebatch(s,fmt):
    if fmt=='json':rows=json.loads(s.lstrip('\ufeff'))
    elif fmt in ('csv','tsv'):rows=list(csv.DictReader(io.StringIO(s.lstrip('\ufeff')),delimiter='\t' if fmt=='tsv' else ','))
    else:raise ValueError('قالب ورودی نامعتبر است.')
    if not isinstance(rows,list) or not 1<=len(rows)<=200 or not all(isinstance(x,dict) for x in rows):raise ValueError('۱ تا ۲۰۰ شیء/ردیف وارد کن.')
    return rows
class Web(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def reply(self,data,ct='text/html; charset=utf-8',status=200,name=None):
        if isinstance(data,str):data=data.encode('utf8')
        self.send_response(status);self.send_header('Content-Type',ct);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
        if name:self.send_header('Content-Disposition','attachment; filename="'+name+'"')
        self.end_headers();self.wfile.write(data)
    def local(self):
        port=self.server.server_port;return self.headers.get('Host') in (f'127.0.0.1:{port}',f'localhost:{port}') and self.headers.get('Sec-Fetch-Site','') not in ('cross-site',)
    def redirect(self,path,message):
        self.send_response(303);self.send_header('Location',path+('&' if '?' in path else '?')+'msg='+quote(message));self.send_header('Content-Length','0');self.end_headers()
    def fail(self,msg,status=422):
        self.reply(ui.layout('خطا',ui.hero('کنترل ورودی','عملیات انجام نشد',str(msg))+'<p><a href="/">میز کار</a> · از دکمه برگشت مرورگر برای اصلاح فرم استفاده کن.</p>',self.server.token,self.server.mode,''),'text/html; charset=utf-8',status)
    def do_GET(self):
        if not self.local():return self.reply('Local access only','text/plain',403)
        u=urlsplit(self.path);p={k:v[0] for k,v in parse_qs(u.query).items()};tok=self.server.token;mode=self.server.mode
        try:
            if u.path in ('/assets/style.css','/assets/app.js'):return self.reply((ROOT/u.path[1:]).read_bytes(),'text/css; charset=utf-8' if u.path.endswith('css') else 'application/javascript; charset=utf-8')
            with closing(connect(self.server.path)) as db:
                if u.path=='/':b=ui.home(db,mode);title='میز کار'
                elif u.path=='/radar':b=ru.page(db,p,tok);title='رادار فرصت‌ها'
                elif u.path=='/radar-check':b=ru.checkpage(db,p);title='دلایل تطبیق'
                elif u.path=='/digest':return self.reply(ru.digest(db,mode,int(p.get('profile') or 0)),'text/html; charset=utf-8',name='dideban-digest.html')
                elif u.path=='/queue':b=ui.queue(db,p);title='دفتر شواهد'
                elif u.path=='/doc':b=ui.detail(db,int(p['id']),tok)+ru.actioncard(get(db,int(p['id'])))+ru.diffcard(db,get(db,int(p['id'])));title='بررسی شاهد'
                elif u.path=='/new':b=ui.newdoc(tok);title='ورود داده'
                elif u.path=='/sources':b=ui.sources(db,tok,mode);title='منابع'
                elif u.path=='/market':b=ui.marketpage(db,tok);title='رصد بازار'
                elif u.path=='/market-template':return self.reply(csvbytes([market.FIELDS]),'text/csv; charset=utf-8',name='market-template.csv')
                elif u.path=='/research':b=ui.research(db);title='سنجش هشدارها'
                elif u.path=='/telegram':b=tgui.page(tg.db_path(self.server.path),p,tok,mode);title='کشف بار تلگرام'
                elif u.path=='/tg-xlsx':
                    data,ov=tg.export_xlsx(tg.db_path(self.server.path),p.get('channel',''))
                    return self.reply(data,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',name=tg.export_name())
                elif u.path=='/tg-status.json':
                    st=tg.job_status(tg.db_path(self.server.path),int(p.get('job') or 0))
                    return self.reply(jd(st),'application/json; charset=utf-8',name='tg-job.json')
                elif u.path=='/help':b=ui.hero('راهنما','کار با سامانه کشف بار هوشمند','از یک سند عمومی شروع کن و تا بازبینی قابل‌ممیزی ادامه بده.')+ui.box('راهنمای بهره‌برداری',ui.HELP);title='راهنما'
                elif u.path=='/backup.sqlite':
                    with tempfile.TemporaryDirectory() as td:
                        path=Path(td)/'backup.sqlite';other=sqlite3.connect(path);db.backup(other);other.close();data=path.read_bytes()
                    return self.reply(data,'application/octet-stream',name=f'dideban-{mode}-{today()}.sqlite')
                elif u.path=='/export':
                    rr=ui.filter_rows(db,p);rows=[['id','title','url','source','publication_date','observed_utc','type','direction','status','rank','lot','owner','next_action','next_date','org_type','shipping','temp','quantities_json','version_sha256']]+[[r['id'],r['title'],r['url'],r['publisher'],r['pub'],r['seen'],KIND[r['a']['kind']],DIRECTIONS[r['a']['direction']],STAGES[r['effective']],r['score'],r['lot'],r['owner'],r['next_action'],r['next_date'],r['orgtype'],r['shipping'],r['temp'],jd(r['a']['quantities']),r['hash']] for r in rr];return self.reply(csvbytes(rows),'text/csv; charset=utf-8',name='signals.csv')
                elif u.path=='/alerts.json':return self.reply(jd(dict(environment=mode,exported_at=now(),alerts=[dict(x) for x in db.execute('SELECT * FROM alerts')])),'application/json; charset=utf-8',name='alerts.json')
                elif u.path=='/template':return self.reply(csvbytes([['title','url','text','level','locator','pub','publisher']]),'text/csv; charset=utf-8',name='import-template.csv')
                else:return self.fail('صفحه پیدا نشد.',404)
            self.reply(ui.layout(title,b,tok,mode,u.path,p.get('msg','')[:550]))
        except (ValueError,KeyError,sqlite3.IntegrityError) as e:self.fail(str(e))
        except Exception:traceback.print_exc();self.fail('خطای داخلی؛ پنجره اجرای برنامه را بررسی کن.',500)
    def do_POST(self):
        if not self.local():return self.reply('Local access only','text/plain',403)
        if self.headers.get_content_type()!='application/x-www-form-urlencoded':return self.fail('فرمت فرم پذیرفته نیست.',415)
        try:
            length=int(self.headers.get('Content-Length',0))
            if not 0<length<=4_000_000:return self.fail('اندازه ورودی نامعتبر است.',413)
            p={k:v[0] for k,v in parse_qs(self.rfile.read(length).decode('utf8'),keep_blank_values=True,max_num_fields=75).items()};tok=p.pop('token','')
            if not secrets.compare_digest(tok,self.server.token):return self.fail('فرم معتبر نیست؛ صفحه را دوباره باز کن.',403)
            act=urlsplit(self.path).path;red='/queue';i=int(p.get('id') or 0)
            with closing(connect(self.server.path)) as db,db:
                if act=='/add':i,msg=ingest(db,p);red='/doc?id='+str(i)
                elif act=='/radar-examples':
                    if self.server.mode!='demo':raise ValueError('مثال‌های ساختگی فقط در محیط آموزشی مجازند.')
                    n=0
                    for x in json.loads((ROOT/'examples/radar_cases.json').read_text(encoding='utf-8')):
                        _,m=ingest(db,{**x,'pub':today().isoformat(),'permitted':'yes','basis':'صرفاً محیط ساختگی آزمون رادار','actor':'مثال تمرینی'});n+=int(not m.startswith('تکراری'))
                    msg=f'{n} مثال آموزشی تازه اضافه شد';red='/radar'
                elif act=='/profile-save':
                    pid=radar.save_profile(db,p,i);msg='معیارها ثبت شدند';red='/radar?profile='+str(pid)
                elif act=='/profile-toggle':
                    pf=radar.profile(db,i)
                    if pf['rev']!=int(p.get('rev',0)):raise ValueError('صفحه را تازه کن.')
                    db.execute('UPDATE profiles SET active=1-active,rev=rev+1,updated=? WHERE id=?',(now(),i));log(db,'profile_toggle',None,'کاربر محلی',str(i));msg='وضعیت تغییر کرد';red='/radar?profile='+str(i)
                elif act=='/radar-mark':
                    pid=int(p['profile']);radar.mark(db,pid,i,p);msg='وضعیت صندوق ثبت شد';red='/radar?profile='+str(pid)
                elif act=='/import':
                    rows=parsebatch(p.get('batch',''),p.get('fmt',''));n=0
                    for idx,x in enumerate(rows,1):
                        try:
                            _,m=ingest(db,{**x,'basis':p.get('basis',''),'permitted':p.get('permitted',''),'actor':'ورود گروهی'});n+=int(not m.startswith('تکراری'))
                        except (TypeError,ValueError) as e:raise ValueError(f'ردیف {idx}: {e}')
                    msg=f'{n} شاهد تازه یا اصلاحی از {len(rows)} ردیف'
                elif act=='/series':
                    if p.get('permitted')!='yes':raise ValueError('تأیید مجوز لازم است.')
                    vals=list(csv.DictReader(io.StringIO(p.get('batch','').lstrip('\ufeff'))));n=market.load(db,vals,p.get('basis'),p.get('actor'));msg=f'{n} مشاهده سری زمانی تازه ثبت شد';red='/market'
                elif act=='/feed':
                    if self.server.mode=='demo':raise ValueError('شبکه در محیط تمرینی غیرفعال است.')
                    msg=collect.configure(db,p);red='/sources'
                elif act=='/tg-sync':
                    if self.server.mode=='demo':raise ValueError('استخراج تلگرام در محیط تمرینی غیرفعال است؛ با --live اجرا کن.')
                    tp=tg.db_path(self.server.path);full=p.get('mode')=='full';scope=p.get('scope','all')
                    chans=[p['channel']] if scope=='one' and p.get('channel') else None
                    known=[c['username'] for c in tg.overview(tp)['channels']]
                    if chans and chans[0] not in known:raise ValueError('این کانال در فهرست نیست.')
                    job=tg.start_job(tp,full=full,channels=chans);msg='استخراج در پس‌زمینه آغاز شد؛ صفحه خودکار تازه می‌شود.';red='/telegram?job='+str(job)
                elif act=='/tg-add':
                    uname=str(p.get('username','')).strip().lstrip('@')
                    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{3,31}',uname):raise ValueError('نام کاربری کانال معتبر نیست (۴ تا ۳۲ نویسه لاتین/رقم/زیرخط).')
                    tp=tg.db_path(self.server.path)
                    with closing(connect(tp)) as tdb,tdb:tdb.execute('INSERT OR IGNORE INTO channels(username,url) VALUES(?,?)',(uname,'https://t.me/'+uname))
                    msg='کانال افزوده شد؛ برای دریافت پست‌ها دکمهٔ به‌روزرسانی را بزن.';red='/telegram'
                elif act=='/disable':db.execute('UPDATE feeds SET active=0 WHERE id=?',(i,));log(db,'feed_disabled',None,'کاربر محلی',str(i));msg='اتصال متوقف شد';red='/sources'
                else:
                    if act=='/work':msg=update_work(db,i,p)
                    elif act=='/correct':msg=correct(db,i,p)
                    elif act=='/link':msg=save_link(db,i,int(p.get('target') or 0),p.get('relation',''),p.get('reason',''),p.get('actor',''))
                    elif act=='/confirm':msg=confirm(db,i,p)
                    elif act=='/freeze':msg=freeze(db,i,p)
                    elif act=='/label':msg=label(db,i,p)
                    else:raise ValueError('عملیات ناشناخته')
                    red='/doc?id='+str(i)
            self.redirect(red,msg)
        except (ValueError,KeyError,TypeError,sqlite3.IntegrityError) as e:self.fail(str(e))
        except Exception:traceback.print_exc();self.fail('عملیات ناموفق؛ تغییرات ثبت نشد.',500)
class Server(ThreadingHTTPServer):daemon_threads=True

def database(path,demo):
    backup=radar.preflight(path,demo)
    if backup:print('Verified pre-upgrade backup:',backup,flush=True)
    init(path,demo)
    tg.init(tg.db_path(path))
    with closing(connect(path)) as db,db:
        collect.schema(db);market.schema(db)
        if demo and not db.execute("SELECT 1 FROM meta WHERE k='market_demo'").fetchone():
            with (ROOT/'examples/market_demo.csv').open(encoding='utf-8') as f:rows=[x for x in csv.DictReader(f) if x['published']<=today().isoformat()]
            if rows:market.load(db,rows,'نمونه عمومی آرشیوی از دو گزارش عرضه؛ محیط تمرینی','بازپخش')
            db.execute("INSERT INTO meta VALUES('market_demo','1')")
        radar.install(db,demo)

def make_server(path,port,mode):
    s=Server(('127.0.0.1',port),Web);s.token=secrets.token_urlsafe(36);s.path=path;s.mode=mode;return s

def main():
    ap=argparse.ArgumentParser(description='Dideban local logistics intelligence');ap.add_argument('--demo',action='store_true');ap.add_argument('--db',type=Path);ap.add_argument('--port',type=int,default=8765);ap.add_argument('--no-browser',action='store_true');ap.add_argument('--auto',action='store_true');ap.add_argument('--sync',action='store_true');ap.add_argument('--digest',type=Path,help='write the local unread radar summary as HTML and exit');ap.add_argument('--profile',type=int,default=0);cfg=ap.parse_args();mode='demo' if cfg.demo else 'live';path=cfg.db or Path.home()/'.dideban-logistics'/(mode+'.sqlite');database(path,cfg.demo)
    if cfg.demo and (cfg.auto or cfg.sync):ap.error('No network jobs permitted in demo mode.')
    if cfg.digest:
        if cfg.digest.suffix.lower() not in ('.html','.htm'):ap.error('Digest needs a .html destination')
        if cfg.digest.resolve()==path.resolve():ap.error('Destination must differ from the database')
        with closing(connect(path)) as db:cfg.digest.write_text(ru.digest(db,mode,cfg.profile),encoding='utf-8')
        print('Digest written:',cfg.digest);return
    if cfg.sync:print(jd(collect.poll(path)));return
    try:s=make_server(path,cfg.port,mode)
    except OSError:ap.error('Cannot bind to loopback. Close the other instance or choose --port 8766.')
    if mode=='live':
        # A pull interrupted by a restart continues from its saved page pointer.
        try:
            resumed=tg.resume_all(tg.db_path(path))
            if resumed:print('Resuming extraction job(s):',resumed,flush=True)
        except Exception:traceback.print_exc()
    stop=threading.Event()
    def tick():
        while not stop.is_set():
            try:collect.poll(path)
            except Exception:traceback.print_exc()
            stop.wait(1800)
    if cfg.auto:threading.Thread(target=tick,daemon=True).start()
    u=f'http://127.0.0.1:{s.server_port}/';print('KashfBar',VERSION,mode,'|',u,'| database:',path,flush=True)
    if not cfg.no_browser:threading.Timer(.25,lambda:webbrowser.open(u)).start()
    try:s.serve_forever()
    except KeyboardInterrupt:pass
    finally:stop.set();s.server_close()
if __name__=='__main__':main()
