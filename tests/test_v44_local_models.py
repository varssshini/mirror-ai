"""V44: local translation models. A small HTTP server stands in for Ollama / llama.cpp; no model is needed."""
import json
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.engine import local_llm, pipeline, translate  # noqa: E402

HY, GEMMA, PLAMO, MADLAD = ("hf.co/tencent/HY-MT1.5-7B-GGUF:Q4_K_M", "translategemma:4b",
                            "hf.co/pfnet/plamo-3-translate-31b-GGUF:Q4_K_M", "madlad400-10b-mt")


def source_of(prompt: str) -> str:
    """The text to translate, cut out of any family's prompt."""
    for rx in (r"<\|plamo:tag\|>input<\|plamo:msg\|>(.*?)<\|plamo:tag\|>output", r"^<2\w+> (.*)$",
               r":\n\n\n(.*?)(?:<end_of_turn>.*)?$", r"\n\n(.*)$", r"：\n(.*)$"):
        m = re.search(rx, prompt, re.S)
        if m:
            return m.group(1)
    raise AssertionError("no source text in " + prompt)


class FakeServer:
    """answer(text) plays the model."""

    def __init__(self, answer, ollama=False):
        self.calls = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def send(self, obj, code=200):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/v1/models":
                    return self.send({"data": [{"id": HY}, {"id": GEMMA}]})
                if self.path == "/api/tags" and ollama:
                    return self.send({"models": []})
                self.send({"error": "not found"}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.calls.append((self.path, body))
                text = body["messages"][0]["content"] if "messages" in body else body["prompt"]
                got = answer(source_of(text))
                usage = {"prompt_tokens": 10, "completion_tokens": 5}
                if self.path == "/api/generate":
                    self.send({"response": got, "done_reason": "stop"})
                elif self.path == "/v1/completions":
                    self.send({"choices": [{"text": got, "finish_reason": "stop"}], "usage": usage})
                else:
                    self.send({"choices": [{"message": {"content": got}, "finish_reason": "stop"}], "usage": usage})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"

    def __enter__(self): return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


def run(answer, text, values=(), model=HY, ollama=False, src="fr", tgt="en", glossary=None):
    with FakeServer(answer, ollama) as srv:
        s = translate.Settings(provider="local", model=model, base_url=srv.url, source_lang=src, target_lang=tgt,
                               glossary=glossary, token_values={"s0": list(values)})
        results, problems = translate.translate_segments([{"id": "s0", "text": text}], s)
        return results.get("s0"), problems.get("s0", []), srv.calls


class Formats(unittest.TestCase):
    def test_each_model_gets_its_own_format(self):
        same = lambda t: t  # noqa: E731
        _, _, calls = run(same, "Le bail commence.")
        self.assertEqual(calls[0][0], "/v1/chat/completions")
        self.assertEqual(calls[0][1]["messages"], [{"role": "user", "content":
                         "Translate the following segment into English, without additional explanation.\n\nLe bail commence."}])
        _, _, calls = run(same, "Le bail commence.", model=GEMMA, ollama=True)
        self.assertEqual(calls[0][0], "/v1/chat/completions")
        self.assertTrue(calls[0][1]["messages"][0]["content"].startswith("You are a professional French (fr) to English (en)"))
        _, _, calls = run(same, "Le bail commence.", model=GEMMA)
        self.assertEqual(calls[0][0], "/v1/completions")
        self.assertTrue(calls[0][1]["prompt"].startswith("<start_of_turn>user\nYou are"))
        _, _, calls = run(same, "Le bail commence.", model=PLAMO, ollama=True)
        self.assertEqual((calls[0][0], calls[0][1]["raw"]), ("/api/generate", True))
        self.assertIn("<|plamo:key|>lang<|plamo:val|>en<|plamo:msg|>", calls[0][1]["prompt"])
        _, _, calls = run(same, "Le bail commence.", model=MADLAD)
        self.assertEqual((calls[0][0], calls[0][1]["prompt"]), ("/v1/completions", "<2en> Le bail commence."))

    def test_families(self):
        want = ["gemma", "gemma", "gemma", "hymt3", "hymt", "hymt", "plamo", "madlad"]
        self.assertEqual([local_llm.family(p["name"]) for p in local_llm.PRESETS], want)
        self.assertEqual(local_llm.family("qwen3:8b"), "generic")

    def test_unsupported_languages_are_refused(self):
        self.assertIn("Swedish", local_llm.unsupported(HY, "sv", "en"))
        self.assertIn("Turkish", local_llm.unsupported(PLAMO, "tr", "en"))
        self.assertTrue(local_llm.unsupported(GEMMA, "auto", "en"))
        self.assertEqual(local_llm.unsupported("tencent/Hy-MT3-30B-A3B", "sv", "en"), "")

    def test_word_list_is_sent(self):
        _, _, calls = run(lambda t: t, "Le bailleur signe.", glossary={"bailleur": "Lessor"}, model="Hy-MT3-30B-A3B")
        self.assertIn("bailleur translates to Lessor", calls[0][1]["messages"][0]["content"])


class Figures(unittest.TestCase):
    TEXT, VALUES = "Le loyer est de ⟦1⟧ euros au ⟦2⟧.", ("1.150,00", "05/02/2027")

    def test_real_figures_are_sent_and_come_back_as_tokens(self):
        got, bad, calls = run(lambda t: "The rent is 1.150,00 euros on 05/02/2027.", self.TEXT, self.VALUES)
        self.assertEqual((got, bad), ("The rent is ⟦1⟧ euros on ⟦2⟧.", []))
        self.assertIn("1.150,00", calls[0][1]["messages"][0]["content"])

    def test_reformatted_figure_is_recognised(self):
        got, _, _ = run(lambda t: "The rent is 1,150.00 euros on 05/02/2027.", self.TEXT, self.VALUES)
        self.assertEqual(got, "The rent is ⟦1⟧ euros on ⟦2⟧.")

    def test_changed_or_lost_figure_never_gets_through(self):
        for wrong in ("The rent is 1,160.00 euros on 05/02/2027.", "The rent is due.", "1.150,00 on 05/02/2027 and 99 more"):
            got, bad, _ = run(lambda t: wrong, self.TEXT, self.VALUES)
            self.assertTrue(got is None or sorted(re.findall(r"⟦\d⟧", got)) == ["⟦1⟧", "⟦2⟧"], got)
            self.assertTrue(got is None or not re.search(r"99|160", got), got)
            self.assertTrue(bad)

    def test_superscript_and_bold_survive(self):
        got, bad, _ = run(lambda t: t.replace("Surface", "Area"), "<b>Surface</b> ⟦1⟧ m<sup>⟦2⟧</sup>", ("87", "2"))
        self.assertEqual((got, bad), ("<b>Area</b> ⟦1⟧ m<sup>⟦2⟧</sup>", []))

    def test_lost_bold_is_reported(self):
        got, bad, _ = run(lambda t: re.sub("</?b>", "", t), "Le <b>bail</b> commence ici.")
        self.assertEqual(got, "Le bail commence ici.")
        self.assertTrue(any(b.startswith("Local model:") for b in bad))

    def test_answer_in_the_wrong_script_is_refused(self):
        answers = iter(["商业租赁合同", "Lease"])
        got, _, calls = run(lambda t: next(answers), "Le bail", glossary={"bail": "lease"})
        self.assertEqual((got, len(calls)), ("Lease", 2))
        self.assertIsNone(run(lambda t: "商业租赁合同", "Le bail commence.")[0])
        self.assertEqual(local_llm.one_currency("TRY 11,776.00 Turkish Liras per month"), "TRY 11,776.00 per month")
        self.assertEqual(local_llm.one_currency("rent of TRY 11,776.00 TL within"), "rent of TRY 11,776.00 within")

    def test_capitals_and_endless_answers(self):
        self.assertEqual(run(lambda t: "Lease agreement", "CONTRAT DE BAIL")[0], "LEASE AGREEMENT")
        self.assertIsNone(run(lambda t: "again " * 200, "Le bail commence.")[0])


class WholeDocument(unittest.TestCase):
    def test_document_is_translated_in_place_at_no_cost(self):
        tmp = Path(tempfile.mkdtemp())
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((60, 90), "CONTRAT DE BAIL", fontsize=14)
        page.insert_text((60, 300), "Le loyer mensuel est de 1 150,00 euros.", fontsize=11)
        doc.save(tmp / "input.pdf")
        words = {"CONTRAT DE BAIL": "Lease agreement", "Le loyer mensuel est de": "The monthly rent is"}

        def answer(t):
            for a, b in words.items():
                t = t.replace(a, b)
            return t
        with FakeServer(answer, ollama=True) as srv:
            s = translate.Settings(provider="local", model=GEMMA, base_url=srv.url, source_lang="fr", target_lang="en")
            pipeline.run(tmp, s, ["pdf", "docx", "review"], False, "t", lambda *a: None)
        page = pymupdf.open(tmp / "out/translated.pdf")[0]
        text = page.get_text()
        self.assertIn("LEASE AGREEMENT", text)
        self.assertIn("The monthly rent is", text)
        self.assertIn("1,150.00", text)
        self.assertLess(abs(page.search_for("The monthly rent")[0].y1 - 303), 4)
        self.assertTrue((tmp / "out/translated.docx").exists())

    def test_server_not_running_is_explained(self):
        s = translate.Settings(provider="local", model=HY, base_url="http://127.0.0.1:9/v1", source_lang="fr")
        with self.assertRaisesRegex(translate.TranslationError, "Could not reach the local model server"):
            translate.translate_segments([{"id": "s0", "text": "Le bail commence."}], s)


if __name__ == "__main__":
    unittest.main()
