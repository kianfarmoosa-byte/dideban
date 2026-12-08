import sys,tempfile,unittest,json,urllib.request,urllib.parse,urllib.error,threading,sqlite3,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import app,radar,radar_ui
from store import *
class Fixture(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'demo.sqlite';app.database(self.path,True);self.db=connect(self.path);self.p=radar.profile(self.db,1)
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def make(self,text,**kw):
        d=dict(url='https://example.org/test',locator='case',title='نمونه',text=text,level='primary',pub=today().isoformat(),permitted='yes',basis='synthetic QA');d.update(kw);i,_=ingest(self.db,d);return get(self.db,i)
    def m(self,text,**kw):return radar.decide(self.make(text,**kw),self.p['c'])[0]
    def test_demo_two_lanes(self):self.assertEqual([i['r']['id'] for i in radar.list_items(self.db,self.p)],[24]);self.assertEqual([i['r']['id'] for i in radar.list_items(self.db,radar.profile(self.db,2))],[25])
    def test_unknown_route(self):self.assertEqual(self.m('مزایده فروش صادراتی ۲۰ تن پسته از ایران از طریق بندرعباس'),'maybe')
    def test_different_destination(self):self.assertEqual(self.m('مزایده فروش صادراتی ۲۰ تن پسته از ایران به عراق'),'no')
    def test_threshold_kg(self):self.assertEqual(self.m('مزایده فروش صادراتی ۱۵۰۰۰ کیلوگرم پسته از ایران به عمان'),'yes')
    def test_tol(self):self.assertEqual(self.m('مزایده فروش صادراتی پسته از ایران به عمان. ۱۶ تن (±۱۰٪)'),'maybe')
    def test_range(self):r=self.make('مزایده فروش صادراتی بین ۱۲ و ۲۰ تن پسته از ایران به عمان');self.assertEqual(r['a']['quantities'][0]['range'],[12,20]);self.assertEqual(radar.decide(r,self.p['c'])[0],'maybe')
    def test_small(self):self.assertEqual(self.m('مزایده فروش صادراتی ۱۰ تا ۱۴ تن پسته از ایران به عمان'),'no')
    def test_container(self):self.assertEqual(self.m('مزایده فروش صادراتی ۴۰ کانتینر پسته از ایران به عمان'),'maybe')
    def test_cap(self):self.assertEqual(self.m('مزایده فروش صادراتی تا سقف ۱۰۰ تن پسته از ایران به عمان'),'maybe')
    def test_no_pool(self):self.assertEqual(self.m('مزایده فروش صادراتی از ایران به عمان. ۸ تن پسته و ۵۰۰ تن قیر'),'no')
    def test_refuse_market(self):self.assertEqual(self.m('تالار صادراتی عرضه ۶۰۰ تن پسته از ایران به عمان'),'no')
    def test_older(self):self.assertEqual(self.m('مزایده فروش صادراتی ۲۰ تن پسته از ایران به عمان',pub=(today()-timedelta(days=91)).isoformat()),'no')
    def test_unknown_date(self):self.assertEqual(self.m('مزایده فروش صادراتی ۲۰ تن پسته از ایران به عمان',pub=''),'maybe')
    def test_secondary(self):r=self.make('مزایده فروش صادراتی ۲۰ تن پسته از ایران به عمان',level='secondary');self.assertEqual(radar.decide(r,self.p['c'])[0],'maybe');self.assertEqual(radar.decide(r,{**self.p['c'],'quality':'original'})[0],'no')
    def test_tariff_proximity(self):r=self.make('مزایده فروش صادراتی ۲۰ تن پسته از ایران به عمان. کد تعرفه ۱۲۳۴۵۶');self.assertEqual(radar.decide(r,{**self.p['c'],'hs':'1234'})[0],'yes');self.assertEqual(radar.decide(r,{**self.p['c'],'hs':'12345678'})[0],'maybe')
    def test_unanchored(self):r=self.make('مناقصه خرید گوشت وارداتی');self.assertEqual(radar.decide(r,radar.clean({'origin':'BR'}))[0],'no')
    def test_incoterm(self):r=self.make('مزایده صادراتی بیلت. Delivery Term: FCA Yazd | FOB Bandar Abbas may also be considered upon buyer request');x=radar.traffic(r);self.assertEqual((x['base'],x['side'],x['alternatives']),('FCA','خریدار',['FOB']))
    def test_cif(self):r=self.make('مزایده صادراتی پسته. CIF عمان');self.assertEqual(radar.traffic(r)['side'],'فروشنده')
    def test_conditional(self):r=self.make('مزایده صادراتی پسته. در صورت درخواست CIF');self.assertEqual(radar.traffic(r)['side'],'نامعلوم')
    def test_ambiguous(self):r=self.make('مزایده صادراتی پسته: FCA / CIF');self.assertEqual(radar.traffic(r)['side'],'نامعلوم')
    def test_profile_validation(self):
        for p in [{},{'goods':'قیر','tons':'NaN'},{'goods':'قیر','hs':'12000'},{'goods':'قیر','days':0},{'source':'bad/domain'}]:
            # days is read from a form, hence the text zero rather than an empty value
            if 'days' in p:p['days']='0'
            self.assertRaises(ValueError,radar.clean,p)
    def test_mark_stale(self):x=radar.list_items(self.db,self.p)[0];radar.mark(self.db,1,24,dict(sig=x['sig'],state='read'));self.assertEqual(radar.list_items(self.db,self.p)[0]['state'],'read');radar.save_profile(self.db,{**self.p['c'],'name':'پروفایل جدید','rev':1,'tons':'12'},1);self.assertEqual(radar.list_items(self.db,radar.profile(self.db,1))[0]['state'],'new');self.assertRaises(ValueError,radar.mark,self.db,1,24,dict(sig=x['sig'],state='read'))
    def test_snooze_wakes(self):x=radar.list_items(self.db,self.p)[0];dt=today()+timedelta(days=1);radar.mark(self.db,1,24,dict(sig=x['sig'],state='later',until=dt.isoformat()));self.assertEqual(radar.list_items(self.db,self.p)[0]['state'],'later');self.assertEqual(radar.list_items(self.db,self.p,dt)[0]['state'],'new')
    def test_link_stops_upstream(self):x=radar.list_items(self.db,self.p)[0];save_link(self.db,24,25,'rfq_for','همان کالا و مسیر','QA');self.assertEqual(radar.list_items(self.db,self.p),[]);self.assertRaises(ValueError,radar.mark,self.db,1,24,dict(sig=x['sig'],state='read'))
    def test_offline_digest(self):s=radar_ui.digest(self.db,'demo',1);self.assertIn('عرضه صادراتی تمرین سرو',s);self.assertNotIn('استعلام حمل تمرین سرو',s);self.assertNotIn('<script',s)
    def test_stop(self):self.db.execute('UPDATE profiles SET active=0 WHERE id=1');self.assertEqual(radar.list_items(self.db,radar.profile(self.db,1)),[])
    def test_wrong_mode(self):self.assertRaises(ValueError,radar.preflight,self.path,False)
    def test_future_schema(self):self.db.execute('pragma user_version=22');self.db.commit();self.assertRaises(ValueError,radar.preflight,self.path,True)
    def test_diff(self):
        old=self.make('مزایده فروش صادراتی ۲۰ تن پسته از ایران به عمان');new=self.make('مزایده فروش صادراتی ۲۸ تن پسته از ایران به عمان');d=radar.differences(old,new);self.assertIn('مقادیر، واحد و نقش',[k for k,a,b in d]);self.assertEqual(new['previous'],old['id']);self.assertIn('28',radar_ui.diffcard(self.db,new))
    def test_inline_terms(self):r=self.make('مزایده صادراتی پسته. Delivery Term: FCA or CIF');self.assertEqual(radar.traffic(r)['side'],'نامعلوم')
    def test_ambiguous_scale(self):self.assertEqual(self.m('مزایده فروش صادراتی ۱۰ تا ۲۰ هزار تن پسته از ایران به عمان'),'maybe')
    def test_http(self):
        server=app.make_server(self.path,0,'demo');thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();u=f'http://127.0.0.1:{server.server_port}'
        try:
            for path in ['/radar','/radar-check?profile=1&id=25','/digest?profile=1']:
                with urllib.request.urlopen(u+path,timeout=3) as r:self.assertEqual(r.status,200);self.assertGreater(len(r.read()),100)
            data=urllib.parse.urlencode(dict(token=server.token,id=0,name='لجستیک قیر',stream='up',goods='قیر',days='30')).encode()
            with urllib.request.urlopen(urllib.request.Request(u+'/profile-save',data=data),timeout=3) as r:self.assertIn('لجستیک قیر',r.read().decode())
        finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':unittest.main()
