"""Offline integration tests: no network or API keys required."""
import json, sys, pathlib, tempfile, unittest, hashlib
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import pymupdf
from app.engine.pipeline import run, load_model
from app.engine.translate import Settings, EchoProvider

class FakeProvider(EchoProvider):
    prompts=[]
    def call(self,system,payload):
        self.prompts.append(system)
        return json.dumps({'translations':[{'id':s['id'],'text':s['text']} for s in payload['segments']]}),{}

class Integration(unittest.TestCase):
    def test_dutch_pipeline_both_directions(self):
        for src,tgt,amount,expected,rule in [('nl','en','1.234,56','1.234,56','British English'),('en','nl','1,234.56','1,234.56','Netherlands Dutch')]:
            with tempfile.TemporaryDirectory() as temp:
                folder=pathlib.Path(temp); doc=pymupdf.open();page=doc.new_page();page.insert_text((50,60),'Contract: '+amount,fontsize=12);page.insert_text((50,100),amount,fontsize=12);doc.save(folder/'input.pdf');doc.close()
                original=(folder/'input.pdf').read_bytes();FakeProvider.prompts=[]
                s=Settings('gemini','offline-fake',source_lang=src,target_lang=tgt,glossary={'Contract':'Agreement'})
                with patch('app.engine.translate.make_provider',return_value=FakeProvider(s)):
                    result=run(folder,s,['pdf','review','docx'],True,'Test',lambda *args:None)
                model=load_model(folder/'model.json');targets=[p.target for p in model.paragraphs()];self.assertTrue(any(expected in t for t in targets if t));self.assertTrue(any('Agreement' in t for t in targets if t));self.assertEqual((folder/'input.pdf').read_bytes(),original);self.assertTrue((folder/'editor.pdf').exists());self.assertIn('pdf',result['files'])
                # A glossary-only/number-only segment can be handled without a model call.
                # The direction-specific model rules are tested separately below.
    def test_direction_prompt_isolation(self):
        from app.engine.translate import translate_segments
        for src,tgt,rule in [('nl','en','British English'),('en','nl','Netherlands Dutch'),('en','fr',None),('it','en',None)]:
            s=Settings('gemini','offline-fake',source_lang=src,target_lang=tgt);FakeProvider.prompts=[]
            with patch('app.engine.translate.make_provider',return_value=FakeProvider(s)):
                translate_segments([{'id':'s1','text':'Test wording'}],s)
            prompt=FakeProvider.prompts[0]
            if rule:self.assertIn(rule,prompt)
            else:self.assertNotIn('Netherlands Dutch',prompt)
    def test_scanned_layout_check(self):
        import shutil
        source=pathlib.Path(__file__).resolve().parents[1]/'samples'/'bail_habitation_scanned.pdf'
        with tempfile.TemporaryDirectory() as temp:
            folder=pathlib.Path(temp);shutil.copyfile(source,folder/'input.pdf');original=(folder/'input.pdf').read_bytes()
            result=run(folder,Settings('none','layout-check',source_lang='nl',target_lang='en'),['pdf'],False,'Scan',lambda *args:None)
            self.assertGreater(result['stats']['scanned_pages'],0);self.assertEqual((folder/'input.pdf').read_bytes(),original);self.assertTrue((folder/'editor.pdf').exists())
if __name__=='__main__': unittest.main(verbosity=2)
