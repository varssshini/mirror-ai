import sys, unittest, tempfile, pathlib, hashlib, zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
from app.languages import nl
from app.engine.protect import restore
from app.engine.rich_editor import sanitize,draw,validate_edit
from app.engine.model import Paragraph,Page,DocModel
from app.engine.typeset import render_pdf
import pymupdf

class DutchTests(unittest.TestCase):
    def test_numbers(self):
        pairs=[('1.234,56','1,234.56'),('10.000,00','10,000.00'),('123,45','123.45'),('1.000.000,50','1,000,000.50'),('12,5%','12.5%'),('€ -1.234,56','€ -1,234.56')]
        for a,b in pairs:
            for x,y,src in [(a,b,'nl'),(b,a,'en')]:
                p,v,f=nl.protect(x,src);self.assertEqual(restore(p,v),y);self.assertFalse(nl.validate(p,p))
    def test_protected(self):
        for x in ['4.1.2','392/1978','NL91 ABNA 0417 1643 00','1234 AB','+31 20 123 4567','https://example.com/1.234','ABC-123.45','Artikel 4.1.2']:
            p,v,f=nl.protect(x,'nl');self.assertEqual(restore(p,v),x)
    def test_dates(self):
        for x,y,src in [('14 december 2026','14 December 2026','nl'),('14 December 2026','14 december 2026','en')]:
            p,v,_=nl.protect(x,src);self.assertEqual(restore(p,v),y)
    def test_glossary_and_validation(self):
        p,v,_=nl.protect('contract contractueel 123,45','nl',{'contract':'agreement'});self.assertEqual(restore(p,v),'agreement contractueel 123.45');self.assertTrue(nl.validate(p,p+' 9'));self.assertTrue(nl.validate(p,''));self.assertFalse(nl.validate(p,p))
    def test_rich_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=pathlib.Path(tmp)/'clean.pdf';b=pathlib.Path(tmp)/'out.pdf'
            with pymupdf.open() as doc: doc.new_page(width=400,height=500);doc.save(a)
            p=Paragraph('x',0,(20,20,350,100),(20,20,350,100),'original',[],12)
            pm=Page(0,400,500,'digital',[p]);p.rich=validate_edit({'rich':{'html':'<b>financiën</b> <i>coördinatie</i> <u>IJsselmeer</u> <span style="color:#ff0000;font-size:16pt">ruïne</span><ul><li>Test bullet</li></ul>','box':[20,20,350,100],'size':12}},p,pm)
            render_pdf(DocModel([pm]),str(a),str(b));
            with pymupdf.open(b) as doc:
                text=doc[0].get_text(flags=pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES);self.assertIn('financiën',text);self.assertIn('coördinatie',text);self.assertIn('ruïne',text);self.assertIn('Test bullet',text);self.assertNotIn('original',text)
                spans=[s for bl in doc[0].get_text('dict')['blocks'] if 'lines' in bl for ln in bl['lines'] for s in ln['spans']];self.assertTrue(any(s['color']==0xff0000 for s in spans));self.assertTrue(any('Bold' in s['font'] for s in spans));self.assertTrue(any(abs(s['size']-16)<0.5 for s in spans))
            p.rich['deleted']=True;render_pdf(DocModel([pm]),str(a),str(b));
            with pymupdf.open(b) as doc:self.assertFalse(doc[0].get_text().strip())
    def test_overflow(self):
        p=Paragraph('x',0,(10,10,30,20),(10,10,30,20),'x',[],12);pm=Page(0,100,100,'digital',[p]);p.rich=validate_edit({'rich':{'html':'a long sentence '*30,'box':[10,10,30,20],'size':12}},p,pm)
        with pymupdf.open() as d:
            pg=d.new_page(width=100,height=100)
            with self.assertRaises(ValueError):draw(pg,p)
    def test_boundary_rounding(self):
        p=Paragraph('edge',0,(0,0,100,100),(0,0,100,100),'x',[],12);pm=Page(0,100,100,'digital',[p])
        d=validate_edit({'rich':{'html':'x','box':[-.01,-.02,100.02,100.01]}},p,pm)
        self.assertEqual(d['box'],[0,0,100,100])
        for box in ([0,0,105,100],[10,10,9,20],[0,0,float('nan'),100]):
            with self.assertRaises(ValueError):validate_edit({'rich':{'html':'x','box':box}},p,pm)
    def test_sanitize(self):
        self.assertNotIn('onclick',sanitize('<b onclick="x">text</b>'));self.assertNotIn('img',sanitize('<img src="x">'))
if __name__=='__main__':unittest.main(verbosity=2)
