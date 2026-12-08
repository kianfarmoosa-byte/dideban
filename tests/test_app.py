import sys,tempfile,unittest,threading,urllib.request,urllib.error,json,csv,io,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import app,collect,market
from store import *
class DB(unittest.TestCase):
    def setUp(self):self.t=tempfile.TemporaryDirectory();self.path=Path(self.t.name)/'a.db';app.database(self.path,True);self.db=connect(self.path);self.sale=24;self.rfq=25
    def tearDown(self):self.db.close();self.t.cleanup()
    def lk(self):save_link(self.db,24,25,'rfq_for','مرجع S-401 و کالا و مسیر یکسان','تحلیلگر')
    def att(self):return dict(rfq_id=25,actor='تحلیلگر',lot='demo-S-401|main',org='شرکت فرضی سرو',direction='export',valid_until=(today()+timedelta(days=14)).isoformat(),cargo='پسته',qty='۲۰ تن',origin='ایران',destination='عمان',window='بارگیری در تاریخ',mandate='شرکت فرضی سرو مسئول سفارش حمل است',explicit='استعلام نرخ حمل',valid_quote=(today()+timedelta(days=14)).isoformat(),checks='yes')
    def test_seed(self):self.assertEqual(len(allrows(self.db)),25);self.assertEqual(self.db.execute('SELECT count(*) FROM feeds').fetchone()[0],0)
    def test_separate(self):self.assertRaises(ValueError,app.database,self.path,False)
    def test_revision(self):
        self.lk();confirm(self.db,24,self.att());p=json.loads((ROOT/'examples/tutorial.json').read_text())[1];p.update(text='استعلام نرخ حمل ۲۵ تن پسته از ایران به عمان',pub=today().isoformat());j,_=ingest(self.db,p);self.assertEqual(j,26);self.assertEqual(get(self.db,25)['stage'],'superseded');self.assertEqual(get(self.db,24)['stage'],'quarantine');self.assertEqual(get(self.db,j)['stage'],'quarantine')
    def test_duplicate(self):p=dict(url='https://example.org/test',title='تست',text='۲۰ تن قیر',basis='test',permitted='yes');i,_=ingest(self.db,p);j,m=ingest(self.db,p);self.assertEqual(i,j);self.assertIn('تکراری',m)
    def test_no_permission(self):self.assertRaises(ValueError,ingest,self.db,dict(url='https://example.org/',text='تست'))
    def test_confirm(self):self.lk();confirm(self.db,24,self.att());self.assertEqual(get(self.db,24)['effective'],'confirmed');self.assertEqual(get(self.db,24)['trust'],90)
    def test_needs_link(self):self.assertRaises(ValueError,confirm,self.db,24,self.att())
    def test_source(self):self.lk();self.db.execute("UPDATE docs SET level='secondary' WHERE id=25");self.assertRaises(ValueError,confirm,self.db,24,self.att())
    def test_quote(self):self.lk();self.assertRaises(ValueError,confirm,self.db,24,{**self.att(),'qty':'۹۹۹ تن'})
    def test_expiry(self):self.lk();self.assertRaises(ValueError,confirm,self.db,24,{**self.att(),'valid_until':(today()-timedelta(days=1)).isoformat()})
    def test_baseline(self):p=dict(actor='QA',lot='S-401/main',reason='آزمون');freeze(self.db,24,p);self.assertRaises(ValueError,freeze,self.db,24,p);self.assertRaises(ValueError,freeze,self.db,25,p);self.lk();label(self.db,24,dict(actor='QA',outcome='positive',reason='آزمون',rfq_id=25));aa=self.db.execute('SELECT * FROM alerts').fetchone();self.assertEqual(aa['observed'],today().isoformat());self.assertEqual(metrics([aa])['immature'],1)
    def test_already_rfq(self):self.lk();self.assertRaises(ValueError,freeze,self.db,24,dict(actor='QA',lot='s',reason='why'))
    def test_follow(self):self.assertRaises(ValueError,update_work,self.db,24,dict(stage='follow',actor='qa',reason='t'));update_work(self.db,24,dict(stage='follow',actor='q',reason='follow',next_date=today().isoformat(),next_action='بررسی اصل',owner='QA'));self.assertEqual(len(app.ui.filter_rows(self.db,{'group':'due'})),1)
    def test_threshold(self):self.assertIsNone(empirical(self.db,'offer','export')['prob'])
    def test_market_series(self):
        r=dict(dataset='test',commodity='قیر',direction='export',market='K',frequency='day',measure='offer',unit='t',url='https://example.org/market');rows=[]
        for i in range(12):
            day=(today()-timedelta(days=12-i)).isoformat();rows.append(dict(r,period=day,published=day,value=100+i%3 if i<11 else 200))
        rows.append(dict(rows[-1],measure='traded',value=100));market.load(self.db,rows,'test','qa');x=next(x for x in market.features([dict(r) for r in self.db.execute("select * from market_seq where dataset='test'")]) if x['measure']=='offer');self.assertEqual(x['absorption'],.5);self.assertTrue(x['unusual']);self.assertGreater(x['z'],3.5)
    def test_no_lookahead(self):self.assertEqual(market.features([dict(id=1,published='2026-01-05',seen='2026-02-07')],asof='2026-02-01'),[])
    def test_metrics(self):
        r=dict(at='2025-01-01T00:00:00+00:00',checked='2025-02-03',outcome='positive',observed='2025-01-04');m=metrics([r,dict(r,observed='2025-01-01'),dict(r,outcome='negative'),dict(r,outcome='unknown')],30,date(2025,2,4));self.assertEqual(m['precision'],.333);self.assertEqual(m['median_days'],3);self.assertEqual(m['coverage'],.75)
    def test_manual_correction_snapshot(self):
        freeze(self.db,24,dict(lot='s-401/qa',actor='tester',reason='test'));before=self.db.execute('SELECT snapshot FROM alerts').fetchone()[0];correct(self.db,24,dict(prop='goods',value='پسته',quote='تن پسته',reason='test',actor='reviewer'));after=self.db.execute('SELECT snapshot FROM alerts').fetchone()[0];self.assertEqual(before,after);self.assertTrue(get(self.db,24)['a']['evidence'][-1]['field'].startswith('بازبینی'))
    def test_negative_is_not_unknown(self):
        items=[dict(at='2025-01-01',checked='2025-01-05',outcome='negative',observed='')];self.assertEqual(metrics(items,30,date(2025,3,1))['unknown'],1)
class Rules(unittest.TestCase):
    def test_hs_window(self):
        a=analyze('کد تعرفه ۱۲۳۴۵۶۷۸، بارگیری از ۱۴۰۵/۰۹/۱۷ تا ۱۴۰۵/۰۹/۲۰');self.assertEqual(a['hs'],'12345678');self.assertEqual(a['load_window'],['2026-12-08','2026-12-11'])

    def test_dates(self):self.assertEqual(iso('۱۴۰۵/۰۹/۱۷'),'2026-12-08');self.assertEqual(iso('۱۴۰۳/۱۲/۳۰'),'2025-03-20');self.assertRaises(ValueError,iso,'۱۴۰۴/۱۲/۳۰');self.assertRaises(ValueError,iso,'۱۴۰۵/۰۷/۳۱')
    def test_qualifiers(self):a=analyze('مزایده صادراتی بیلت | Quantity: 30,000 MT (±10%) for each Grade.');q=a['quantities'][0];self.assertEqual(q['role'],'به ازای هر گرید');self.assertEqual(q['range'],[27000,33000]);self.assertIsNone(asnum('2.345'))
    def test_warehouse(self):self.assertEqual(analyze('تخصیص ارز واردات تایر برای کالاهای در گمرکات موجود')['kind'],'arrived')
    def test_port(self):a=analyze('مزایده فروش کلینکر صادراتی ۳۰ هزار تن از طریق بندر نگین بوشهر');self.assertNotIn('destination',a['locations']);self.assertEqual(a['locations']['via'],'بندر نگین بوشهر')
    def test_internal(self):a=analyze('حمل ریلی تا سقف ۲۰۰ هزار تن محصولات صادراتی از مبدا انبار صاحب کالا به مقصد بندرعباس');self.assertEqual(a['direction'],'internal');self.assertEqual(a['quantities'][0]['role'],'سقف قرارداد')
    def test_transit(self):self.assertEqual(analyze('استعلام حمل از هند از طریق چابهار به افغانستان')['direction'],'transit')
    def test_units(self):self.assertEqual([x['unit'] for x in analyze('۲۰ دستگاه واگن و ۴۰ کانتینر')['quantities']],['wagon','container'])
    def test_rss(self):j=dict(url='https://iasco.ir/feed',name='test',kind='rss',basis='QA',selector='');d=b'<rss><channel><item><title>sample</title><link>https://iasco.ir/a</link><description>hello</description></item></channel></rss>';r=collect.parse_feed(j,d);self.assertEqual(r[0]['level'],'index');self.assertEqual(r[0]['text'],'hello')
    def test_html(self):j=dict(url='https://iasco.ir/a',name='A',kind='html',basis='QA',selector='notice');r=collect.parse_feed(j,b'<div id="notice">hello<script>noise</script></div>');self.assertEqual(r[0]['text'],'hello');self.assertRaises(ValueError,collect.parse_feed,j,b'<html>captcha</html>')
    def test_jsonfeed(self):j=dict(url='https://cbi.ir/n',name='CBI',kind='json',basis='QA',selector='');r=collect.parse_feed(j,b'{"items":[{"url":"/q","title":"test"}]}');self.assertEqual(r[0]['url'],'https://cbi.ir/q')
    def test_no_arbitrary_url(self):self.assertFalse(collect.host_allowed('http://iasco.ir'));self.assertFalse(collect.host_allowed('https://example.org/private'));self.assertTrue(collect.host_allowed('https://iasco.ir/news'))
    def test_poll_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'db';app.database(p,False)
            with connect(p) as db:collect.configure(db,dict(url='https://iasco.ir/test',kind='html',selector='one',name='notice',basis='QA',actor='tester',until=today().isoformat(),permitted='yes'))
            def simulated(u,h):return (b'User-agent: *\nAllow: /' if u.endswith('robots.txt') else b'<p id="one">test</p>'),{}
            out=collect.poll(p,get_bytes=simulated,pause=lambda x:None);self.assertIn('1',out[0][1]);self.assertFalse(collect.poll(p,get_bytes=simulated,pause=lambda x:None))
            with connect(p) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM docs').fetchone()[0],1)
class HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.path=Path(cls.tmp.name)/'db';app.database(cls.path,True);cls.s=app.make_server(cls.path,0,'demo');cls.t=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.t.start();cls.url=f'http://127.0.0.1:{cls.s.server_port}'
    @classmethod
    def tearDownClass(cls):cls.s.shutdown();cls.s.server_close();cls.t.join();cls.tmp.cleanup()
    def post(self,path,p):return urllib.request.urlopen(urllib.request.Request(self.url+path,data=urllib.parse.urlencode({'token':self.s.token,**p}).encode()),timeout=4)
    def test_pages(self):
        for path in ['/','/queue','/doc?id=24','/new','/research','/market','/sources','/help','/assets/app.js','/assets/style.css','/alerts.json']:
            with self.subTest(path=path),urllib.request.urlopen(self.url+path) as r:self.assertEqual(r.status,200);self.assertGreater(len(r.read()),10)
    def test_csv(self):b=urllib.request.urlopen(self.url+'/export?q=S-401').read();self.assertEqual(len(list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))),2)
    def test_backup(self):
        b=urllib.request.urlopen(self.url+'/backup.sqlite').read();p=Path(self.tmp.name)/'saved.db';p.write_bytes(b)
        with connect(p) as db:self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertGreaterEqual(db.execute('SELECT count(*) FROM docs').fetchone()[0],25)
    def test_atomic_batch(self):
        with connect(self.path) as db:n=db.execute('SELECT COUNT(*) FROM docs').fetchone()[0]
        good=dict(title='QA',text='test',url='https://example.org/bulk',level='secondary')
        with self.assertRaises(urllib.error.HTTPError) as ctx:self.post('/import',dict(fmt='json',batch=json.dumps([good,{**good,'url':'broken'}]),basis='QA',permitted='yes')); 
        self.assertEqual(ctx.exception.code,422)
        with connect(self.path) as db:self.assertEqual(n,db.execute('SELECT COUNT(*) FROM docs').fetchone()[0])
    def test_http_flow(self):
        url='https://example.org/webcase';s=dict(title='QA case',text='مزایده فروش صادراتی ۱۰ تن پسته از ایران به عمان',url=url,basis='QA',permitted='yes',level='primary')
        with self.post('/add',s) as r:self.assertEqual(r.status,200)
        with connect(self.path) as db:i=db.execute('SELECT id FROM docs WHERE url=?',(url,)).fetchone()[0]
        with self.post('/work',dict(id=i,stage='follow',owner='QA',actor='QA',reason='آزمون',next_action='دریافت نتیجه',next_date=today().isoformat())) as r:self.assertEqual(r.status,200)
        with connect(self.path) as db:self.assertEqual(get(db,i)['effective'],'follow')
    def test_csrf(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:self.post('/add',dict(token='bad'))
        self.assertEqual(ctx.exception.code,403)
if __name__=='__main__':unittest.main(verbosity=2)
