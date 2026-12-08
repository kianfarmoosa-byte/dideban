"""Convert explicitly selected fields of authorised LOCAL files to capture TSV; no network. Python >=3.9. XLSX needs openpyxl, PDF needs pypdf. No OCR; reject empty evidence."""
import argparse,csv,hashlib,json,re
from html.parser import HTMLParser
from pathlib import Path
COLS=['title','publisher','level','url','pub','locator','text']
class FieldHTML(HTMLParser):
    def __init__(self,target):super().__init__();self.target=target;self.depth=0;self.chunks=[];self.count=0
    def handle_starttag(self,tag,attrs):
        if tag in ('br','img','meta','input','hr','link','source','wbr','area','base','col','embed','param','track'):return
        if self.depth:self.depth+=1
        elif dict(attrs).get('id')==self.target:self.depth=1;self.count+=1
    def handle_endtag(self,tag):
        if self.depth and tag not in ('br','img','meta','input','hr','link','source','wbr','area','base','col','embed','param','track'):self.depth-=1
    def handle_data(self,s):
        if self.depth:self.chunks.append(s)

def convert(manifest,destination):
    items=json.loads(manifest.read_text(encoding='utf-8'));out=[];log=[]
    for i in items:
        if not i.get('public_and_permitted') or not i.get('basis') or not i.get('observed_at') or not i['url'].startswith('https://'):raise ValueError('permission, basis, timestamp and URL required')
        p=(manifest.parent/i['file']).resolve();ext=p.suffix.lower();sel=i['selector']
        if ext=='.html':
            h=FieldHTML(sel['html_id']);h.feed(p.read_text(encoding='utf-8'));h.close();text=' '.join(h.chunks)
            if h.count!=1:raise ValueError('HTML selector must match exactly one element')
        elif ext in ('.csv','.tsv'):
            with p.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f,delimiter='\t' if ext=='.tsv' else ','))
            n=sel['data_row'];assert n>=1;row=rows[n-1];text=' | '.join(k+': '+row[k] for k in sel['fields'])
        elif ext=='.xlsx':
            import openpyxl
            wb=openpyxl.load_workbook(p,read_only=True,data_only=True)
            try:sheet=wb[sel['sheet']];text=' | '.join(str(k)+': '+str(sheet[v].value) for k,v in sel['cells'].items() if sheet[v].value is not None)
            finally:wb.close()
        elif ext=='.pdf':
            from pypdf import PdfReader
            n=sel['page'];assert n>=1;text=PdfReader(str(p)).pages[n-1].extract_text() or ''
        elif ext=='.txt':text=p.read_text(encoding='utf-8')
        else:raise ValueError('unsupported file format')
        text=' '.join(text.split())
        if sel.get('quote'):
            q=' '.join(sel['quote'].split());
            if text.count(q)!=1:raise ValueError('quote must match once in selected field')
            text=q
        if not text or len(text)>6000:raise ValueError('unreadable or overlong text: select one event, original layout or manually transcribe with provenance')
        out.append({**{k:i.get(k,'') for k in COLS},'title':i['title'],'locator':i.get('locator') or json.dumps(sel,ensure_ascii=False,sort_keys=True),'level':i.get('level','secondary'),'text':text});log.append(dict(id=i['id'],url=i['url'],selector=sel,input_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),observed_at=i['observed_at'],basis=i['basis']))
    if len(log)!=len({r['id'] for r in log}):raise ValueError('ids must be unique')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open('w',encoding='utf-8',newline='') as f:w=csv.DictWriter(f,fieldnames=COLS,delimiter='\t');w.writeheader();w.writerows(out)
    destination.with_suffix('.provenance.json').write_text(json.dumps(log,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('manifest',type=Path);a.add_argument('output',type=Path);v=a.parse_args();convert(v.manifest,v.output)
