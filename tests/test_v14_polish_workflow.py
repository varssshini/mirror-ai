"""Polish: the same real HTTP workflow as Dutch (upload, delete/restore, saved draft, restart, history, export)."""
import os, pathlib, subprocess, sys, tempfile, time, unittest, socket, json
import pymupdf
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright=None
ROOT=pathlib.Path(__file__).resolve().parents[1]
@unittest.skipUnless(sync_playwright, 'Playwright unavailable')
class PolishRealWorkflow(unittest.TestCase):
    def test_polish_history_save_restart_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=pathlib.Path(tmp); source=tmp/'source.pdf'
            with pymupdf.open() as d:
                p=d.new_page(width=400,height=500);p.insert_text((30,25),'www.example.test',fontsize=11);p.insert_text((30,100),'Najemca płaci czynsz.',fontsize=12,fontname='dj',fontfile='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf');p.insert_text((30,170),'Wynajmujący utrzymuje budynek.',fontsize=12,fontname='dj',fontfile='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf');d.save(source)
            with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            url=f'http://127.0.0.1:{port}'
            env={**os.environ,'PYTHONPATH':str(ROOT/'backend'),'DOC_STORAGE':str(tmp/'storage'),'DOC_LOGS':str(tmp/'logs'),'GEMINI_API_KEY':'offline-fixture'}
            code='''import json,uvicorn
from app.engine import translate
from app import config
class Fake(translate.EchoProvider):
 def call(self,system,payload):
  return json.dumps({'translations':[{'id':s['id'],'text':s['text'].replace('Najemca płaci czynsz.','Tenant pays the rent.').replace('Wynajmujący utrzymuje budynek.','Landlord maintains the building.')} for s in payload['segments']]}),{}
translate.make_provider=lambda settings:Fake(settings)
config.configured=lambda provider:True
uvicorn.run('app.main:app',host='127.0.0.1',port=PORT,log_level='warning')'''.replace('PORT',str(port))
            def start():
                f=(tmp/'server.log').open('a');proc=subprocess.Popen([sys.executable,'-c',code],cwd=ROOT,env=env,stdout=f,stderr=f);f.close();return proc
            def stop(proc):
                proc.terminate();proc.wait(timeout=15)
            server=start()
            try:
                with sync_playwright() as pw:
                    req=pw.request.new_context(base_url=url)
                    for _ in range(100):
                        try:
                            if req.get('/api/health',timeout=500).ok:break
                        except Exception:pass
                        time.sleep(.1)
                    response=req.post('/api/jobs',multipart={'file':{'name':'source.pdf','mimeType':'application/pdf','buffer':source.read_bytes()},'source_lang':'pl','target_lang':'en','provider':'gemini','model':'offline-fixture','outputs':'pdf'})
                    self.assertTrue(response.ok,response.text());jid=response.json()['id'];base=f'/api/jobs/{jid}'
                    for _ in range(150):
                        job=req.get(base).json()
                        if job['status'] in ('done','error'):break
                        time.sleep(.1)
                    self.assertEqual(job['status'],'done',job)
                    segs=req.get(base+'/segments').json();self.assertEqual(len(segs),2,segs)
                    # Real HTTP calls, with provider fixture; browser toolbar tested separately.
                    def state(s):
                        return {'html':s['target'] or s['source'],'box':s['fit'].get('box',s['bbox']),'size':s['size'],'family':s['family'],'align':s['align'],'color':s['color'],'spacing':1.15}
                    original=[[s['id'],state(s)] for s in segs]
                    edited=json.loads(json.dumps(original));edited[0][1]['html']='Edited tenant text.';edited[0][1]['box'][3]+=20;edited[1][1]['deleted']=True
                    data={'current':edited,'undo':[{'changes':original}],'redo':[],'pending_export':True}
                    r=req.put(base+'/draft',data=data);self.assertTrue(r.ok,r.text());self.assertEqual(req.get(base+'/download/pdf').status,409)
                    self.assertTrue(any(j['id']==jid for j in req.get('/api/jobs').json()))
                    self.assertTrue(req.get(base+'/draft').json()['current'][1][1]['deleted'])
                    stop(server);server=start()
                    for _ in range(100):
                        try:
                            if req.get('/api/health',timeout=500).ok:break
                        except Exception:pass
                        time.sleep(.1)
                    draft=req.get(base+'/draft').json();self.assertEqual(draft['current'][0][1]['html'],'Edited tenant text.');self.assertTrue(draft['current'][1][1]['deleted']);self.assertEqual(len(draft['undo']),1)
                    edits=[{'id':i,'target':'','rich':d,'accept_warnings':True} for i,d in draft['current']]
                    response=req.patch(base+'/segments',data={'edits':edits});self.assertTrue(response.ok,response.text())
                    for _ in range(150):
                        job=req.get(base).json()
                        if job['status']!='running':break
                        time.sleep(.1)
                    self.assertEqual(job['status'],'done',job);self.assertFalse(job['error'],job)
                    data['pending_export']=False;r=req.put(base+'/draft',data=data);self.assertTrue(r.ok,r.text())
                    response=req.get(base+'/download/pdf');self.assertTrue(response.ok,response.text() if not response.ok else '')
                    with pymupdf.open(stream=response.body(),filetype='pdf') as d:
                        text=d[0].get_text();self.assertIn('Edited tenant text.',text);self.assertNotIn('Landlord maintains',text);self.assertNotIn('Wynajmujący',text);self.assertIn('www.example.test',text)
                    self.assertEqual(req.get(base+'/download/original').body(),source.read_bytes())
                    # Restore the deleted block through the same API and verify PDF output.
                    edited[1][1]['deleted']=False;data['pending_export']=True
                    self.assertTrue(req.put(base+'/draft',data=data).ok)
                    response=req.patch(base+'/segments',data={'edits':[{'id':edited[1][0],'target':'','rich':edited[1][1],'accept_warnings':True}]});self.assertTrue(response.ok,response.text())
                    for _ in range(150):
                        job=req.get(base).json()
                        if job['status']!='running':break
                        time.sleep(.1)
                    self.assertFalse(job['error'],job);data['pending_export']=False;self.assertTrue(req.put(base+'/draft',data=data).ok)
                    with pymupdf.open(stream=req.get(base+'/download/pdf').body(),filetype='pdf') as d:self.assertIn('Landlord maintains',d[0].get_text())
            finally:
                if server.poll() is None:stop(server)
                if sys.exc_info()[0]:print((tmp/'server.log').read_text())
if __name__=='__main__':unittest.main()
