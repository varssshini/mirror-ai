"""V15: the Word export is flowing content - no text boxes / frames - and keeps the layout."""
import sys, pathlib, tempfile, unittest, zipfile, json, shutil
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from app.engine.pipeline import run
from app.engine.translate import Settings, EchoProvider

SAMPLE = pathlib.Path(__file__).resolve().parents[1] / 'samples' / 'bail_habitation_digital.pdf'


class Echo(EchoProvider):
    def call(self, system, payload):
        return json.dumps({'translations': [{'id': s['id'], 'text': s['text']} for s in payload['segments']]}), {}


class DocxFlow(unittest.TestCase):
    def test_no_text_boxes_and_all_text_present(self):
        with tempfile.TemporaryDirectory() as temp:
            f = pathlib.Path(temp)
            shutil.copyfile(SAMPLE, f / 'input.pdf')
            s = Settings('gemini', 'fake', source_lang='fr', target_lang='en', glossary={})
            with patch('app.engine.translate.make_provider', return_value=Echo(s)):
                run(f, s, ['docx'], True, 'Test', lambda *a: None)
            xml = zipfile.ZipFile(f / 'out' / 'translated.docx').read('word/document.xml').decode()
        self.assertNotIn('w:framePr', xml)       # no frames (Word shows frames as text boxes)
        self.assertNotIn('<w:txbxContent', xml)  # no DrawingML/VML text boxes
        self.assertIn('Jean-Pierre DURAND', xml)  # the real text is in the document
        self.assertIn('w:pageBreakBefore', xml)   # page 2 starts a new Word page


if __name__ == '__main__':
    unittest.main()
