import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import numpy as np
from app.engine.layout_regions import colored_cells,split_words,preflight
from app.engine.layout_clean import erase_words
from app.engine.model import Paragraph,Page,DocModel,retyped
class Regions(unittest.TestCase):
    def test_color_cell(self):
        img=np.full((200,200,3),255,np.uint8);img[40:80,20:180]=(40,120,180)
        cells=colored_cells(img,100,100)
        self.assertTrue(any(abs(c[0]-10)<2 and abs(c[1]-20)<2 for c in cells))
    def test_gutter_split(self):
        words=[('a',(10,10,20,20),90),('b',(22,10,30,20),90),('c',(100,10,110,20),90)]
        self.assertEqual([len(x) for x in split_words(words,[])],[2,1])
    def test_color_clean_preserves_unselected_pixels(self):
        img=np.full((100,100,3),(40,120,180),np.uint8);img[42:48,42:48]=255;img[:,20]=0
        out=img.copy();mask=np.zeros((100,100),np.uint8);mask[:,20]=255
        erase_words(out,img,[(38,38,52,52)],mask,1)
        self.assertTrue(np.array_equal(out[:30],img[:30]));self.assertTrue(np.array_equal(out[:,20],img[:,20]));self.assertLess(np.abs(out[45,45].astype(int)-img[30,30]).max(),10)
    def test_defer_oversized_cell(self):
        p=Paragraph('a',0,(10,10,40,20),(10,10,40,20),'source',[],10,cell=(9,9,41,21),target='Long translation '*100)
        pm=Page(0,100,100,'scanned',[p]);m=DocModel([pm],source_lang='nl',target_lang='en')
        self.assertTrue(preflight(m));self.assertTrue(p.fit['layout_deferred']);self.assertFalse(retyped(p,'scanned'));self.assertTrue(p.target.startswith('Long translation'))
if __name__=='__main__':unittest.main()
