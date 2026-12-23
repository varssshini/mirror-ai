"""V48: Russian <-> English. The client's two prompts, the number rules, scans with an unusable text layer, and the proof
that no other language gets any of it."""
import hashlib, json, os, pathlib, re, sys, tempfile, unittest
from unittest import mock

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import analyze, pipeline, ru_layout, ru_ocr, rule_check, translate
from app.engine.protect import restore
from app.languages import ru
from app.languages.features import ADVANCED

FONT = ru_ocr._fonts()[0]


def both_ways(text, src):
    """What the reader gets when the AI leaves the words alone. -> (text, flags)"""
    masked, values, flags = ru.protect(text, src, {})
    out = restore(masked, values)
    return ru.tidy(out[0] if isinstance(out, tuple) else out, "en" if src == "ru" else "ru").replace("\xa0", " "), flags


def instructions(src, tgt):
    """The system prompt the AI receives for this language pair."""
    seen = []

    class Spy(translate.EchoProvider):
        def call(self, system, payload):
            seen.append(system)
            return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]],
                               "newly_established_terms": [], "review_notes": []}), {}
    run(page_pdf([(60, 100, "Text number one 5 days")]), src, tgt, Spy)
    return seen[0]


def page_pdf(lines, size=11):
    doc = pymupdf.open(); page = doc.new_page()
    w = pymupdf.TextWriter(page.rect)
    for x, y, t in lines:
        w.append((x, y), t, font=FONT, fontsize=size)
    w.write_text(page)
    return doc.tobytes()


def run(data, src, tgt, provider):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
            mock.patch.object(translate, "make_provider", lambda s: provider(s)):
        d = pathlib.Path(d); (d / "input.pdf").write_bytes(data)
        settings = translate.Settings(provider="anthropic", api_key="x", model="x", source_lang=src, target_lang=tgt)
        result = pipeline.run(d, settings, ["pdf"], False, "t", lambda *a: None)
        model = pipeline.load_model(d / "model.json")
        return [p.target for p in model.paragraphs()], result


class Prompts(unittest.TestCase):
    def test_word_for_word(self):
        for text, want in ((ru.PROMPT_RULES, "f9bb8bfa739385874343560acb3a18464aef7dc9a607a25a3c3006f70bb23586"),
                           (ru.TO_RUSSIAN, "8ce79f5327e737e575a3132395539fc86038d6700e570ffb905a11c2f5171a8e")):
            self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), want, "the client's prompt was changed")

    def test_each_direction_gets_its_own_prompt_and_it_wins(self):
        for src, tgt, mine, other in (("ru", "en", ru.PROMPT_RULES, ru.TO_RUSSIAN), ("en", "ru", ru.TO_RUSSIAN, ru.PROMPT_RULES)):
            text = instructions(src, tgt)
            self.assertIn(mine.strip(), text)
            self.assertNotIn(other.strip()[:300], text)
            self.assertGreater(text.index(ru.PRECEDENCE.strip()[:80]), text.index(translate.MANDATORY_RULES.strip()[:80]))

    def test_no_other_language_gets_any_of_it(self):
        for src, tgt in (("fr", "en"), ("en", "fr"), ("it", "en"), ("pl", "en"), ("nl", "en"), ("en", "nl"), ("sv", "en"),
                         ("en", "sv"), ("tr", "en"), ("en", "tr"), ("de", "en"), ("es", "en")):
            text = instructions(src, tgt)
            for part in (ru.PROMPT_RULES[:200], ru.TO_RUSSIAN[:200], ru.PRECEDENCE.strip()[:80], "ru-RU"):
                self.assertNotIn(part, text, (src, tgt))


class Numbers(unittest.TestCase):
    def check(self, src, pairs):
        for text, want in pairs:
            out, flags = both_ways(text, src)
            self.assertEqual(out, want); self.assertEqual(flags, [], text)

    def test_russian_to_english(self):
        self.check("ru", (
            ("составляет 1 234 567,89 руб. в месяц.", "составляет 1,234,567.89 RUB в месяц."),
            ("с 01.02.2025 до 18:00", "с February 1, 2025 до 6:00 PM"),
            ("площадь 695,14 кв. м, ставка 18%", "площадь 695.14 sq. m, ставка 18%"),
            ("150 000 (Сто пятьдесят тысяч) рублей 50 копеек", "150,000.50 RUB"),
            ("ИНН 7701640763, БИК 044525476", "ИНН 7701640763, БИК 044525476")))

    def test_english_to_russian(self):
        self.check("en", (
            ("by February 1, 2025, from 9:00 a.m. to 6:00 p.m. daily", "by 1 февраля 2025 г., from 9:00 to 18:00 daily"),
            ("an area of 695.14 sq. m at 18%", "an area of 695,14 кв. м at 18 %"),
            ("within 21 days", "within 21 days")))

    def test_words_and_figures_that_differ_are_reported(self):
        out, flags = both_ways("1 000 (Две тысячи) рублей 00 копеек", "ru")
        self.assertIn("1,000 RUB", out); self.assertIn("Две тысячи", out); self.assertIn(ru.NOTE_EN, out); self.assertEqual(len(flags), 1)

    def test_amounts_are_written_figure_then_code(self):
        self.check("ru", (
            ("в размере 25 700-00 (Двадцать пять тысяч семьсот) рублей 00 копеек, кроме того", "в размере 25,700 RUB, кроме того"),
            ("29 520 000-00 (Двадцать девять миллионов пятьсот двадцать тысяч) рублей 00 копеек в т.ч.", "29,520,000 RUB в т.ч."),
            ("674 450-20 (Шестьсот семьдесят четыре тысячи четыреста пятьдесят) рублей 20 копеек", "674,450.20 RUB"),
            ("10 966,67 (Десять тысяч девятьсот шестьдесят шесть) рублей 67 копеек", "10,966.67 RUB"),
            ("50 000 (Пятьдесят тысяч) рублей.", "50,000 RUB."), ("500-00 руб.,", "500 RUB,"),
            ("50 000 (Пятьдесят тысяч рублей 50 копеек) рублей", "50,000.50 RUB"),
            ("1,5 млн рублей", "1.5 million RUB"), ("5 000,00 (Пять тысяч) долларов США", "USD 5,000.00 (Пять тысяч долларов США)")))
        self.assertNotIn("25.30", both_ways("25-30 рублей", "ru")[0])          # a range, not kopecks

    def test_a_first_1_read_as_a_stroke_is_put_back_and_reported(self):
        words = "(Один миллион пятьсот восемьдесят тысяч пятьсот пятьдесят) рублей 00 копеек"
        out, flags = both_ways("составляет | 580 550-00 " + words, "ru")
        self.assertEqual(out, "составляет 1,580,550 RUB"); self.assertEqual(len(flags), 1)
        out, flags = both_ways("составляет 580 550-00 " + words, "ru")          # no stroke: nothing is guessed
        self.assertIn("580,550 RUB (Один миллион", out); self.assertIn(ru.NOTE_EN, out); self.assertEqual(len(flags), 1)

    def test_kopecks_are_never_lost(self):
        out, flags = both_ways("100 (Сто рублей пятьдесят копеек) рублей", "ru")
        self.assertIn("пятьдесят копеек", out)
        out, flags = both_ways("100,20 (Сто) рублей 50 копеек", "ru")
        self.assertIn(ru.NOTE_EN, out); self.assertEqual(len(flags), 1)

    def test_a_unit_the_ai_adds_is_removed(self):
        for text in ("25,700 RUB rubles", "RUB 25,700 RUB", "25,700 RUB RUB"):
            self.assertEqual(ru.tidy(text, "en"), "25,700 RUB")

    def test_number_words(self):
        for n in (0, 1, 2, 11, 21, 40, 90, 115, 1000, 2002, 21345, 1000000, 5400321):
            self.assertEqual(ru.words_to_int(ru.int_to_words(n)), n)


class RuleCheck(unittest.TestCase):
    def test_lost_negation_and_changed_duty(self):
        for name in ("NEG_SOURCE", "NEG_TARGET", "MUST", "MAY"):
            self.assertIn("ru", getattr(rule_check, name))
        self.assertTrue(rule_check.NEG_SOURCE["ru"].search("Арендатор не вправе сдавать"))
        self.assertFalse(rule_check.NEG_SOURCE["ru"].search("не позднее 5 дней"))
        self.assertTrue(rule_check.MUST["ru"].search("Арендатор обязан оплатить"))
        self.assertTrue(rule_check.MAY["ru"].search("Арендодатель вправе изменять"))


class Reading(unittest.TestCase):
    """ru_ocr / ru_layout with a stand-in for Tesseract: the real program is not needed for the tests."""
    LINES = [(237, 60, "1. Предмет договора"), (72, 80, "1.1. Арендодатель передает, а Арендатор принимает во временное владение и пользование"),
             (93, 92, "нежилые помещения общей площадью 695,14 кв. м."), (72, 104, "1.2. Арендатор не вправе передавать Помещение третьим лицам без письменного согласия"),
             (93, 116, "Арендодателя."), (72, 140, "ИНН 7701640763"), (72, 152, "Р/счет 40701810800000004532"), (72, 170, "Договор № 05-24/51")]

    @classmethod
    def scan(cls, layer="feHepa.n:1,:s:oro AHpeKTopa rop1rnHa B~nannsr,r"):
        pix = pymupdf.open("pdf", page_pdf(cls.LINES))[0].get_pixmap(dpi=150)
        doc = pymupdf.open(); page = doc.new_page()
        page.insert_image(page.rect, pixmap=pix)
        for k in range(8 if layer else 0):
            page.insert_text((72, 80 + 12 * k), layer, fontsize=10, render_mode=3)
        return doc.tobytes()

    @classmethod
    def reader(cls, png):
        out = []
        for x, y, text in cls.LINES:
            line, at = [], x
            for word in text.split():
                width = FONT.text_length(word, fontsize=11)
                line.append((pymupdf.Rect(at, y - 7.6, at + width, y + 2), word)); at += width + FONT.text_length(" ", fontsize=11)
            out.append(line)
        return out

    def reread(self, data, reader):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            src, dst, warnings = pathlib.Path(d) / "a.pdf", pathlib.Path(d) / "b.pdf", []
            src.write_bytes(data)
            note = ru_ocr.reread(src, dst, warnings, reader)
            return note, (dst.read_bytes() if dst.exists() else None), warnings

    def test_damaged_layer_is_replaced(self):
        note, data, _ = self.reread(self.scan(), self.reader)
        self.assertIn("page(s) 1", note)
        text = pymupdf.open("pdf", data)[0].get_text()
        self.assertIn("Арендодатель передает", " ".join(text.split())); self.assertNotIn("feHepa", text)

    def test_good_layers_stay(self):
        fail = lambda png: self.fail("read again")        # noqa: E731
        for text in ("Арендатор обязан своевременно вносить арендную плату за Помещение", "The Tenant shall pay the rent to the Landlord by the first day of the month"):
            self.assertTrue(ru_ocr.usable(text), text)
        self.assertFalse(ru_ocr.usable("feHepa.n:1,:s:oro AHpeKTopa rop1rnHa B~nannsr,r feHHa,nheBH1rn"))
        self.assertEqual(self.reread(page_pdf(self.LINES), fail)[0], "")

    def test_without_the_program_nothing_is_sent(self):
        with mock.patch.object(ru_ocr, "find", lambda: None), self.assertRaisesRegex(ValueError, "Nothing was sent"):
            self.reread(self.scan(), None)

    def test_private_copy_comes_first_and_only_for_russian(self):
        from app.engine import dutch_scan, pl_ocr, tr_ocr
        for module in (pl_ocr, tr_ocr, dutch_scan):
            self.assertNotIn("ocr_ru", pathlib.Path(module.__file__).read_text(encoding="utf-8"))

    def test_clauses_stay_separate_and_lines_are_joined(self):
        doc = pymupdf.open("pdf", self.reread(self.scan(), self.reader)[1])
        model = analyze.analyze(doc)
        ru_layout.refine(doc, model)
        texts = [re.sub(r"</?b>", "", p.source) for p in model.pages[0].paragraphs]
        self.assertEqual(len(texts), 6, texts); self.assertEqual(texts[-1], "Договор № 05-24/51")
        self.assertTrue(texts[1].startswith("1.1.") and texts[1].endswith("695,14 кв. м."), texts[1])
        self.assertTrue(texts[2].startswith("1.2.") and texts[2].endswith("Арендодателя."), texts[2])
        self.assertTrue(model.pages[0].paragraphs[0].bold)

    def test_misread_clause_numbers_are_flagged(self):
        from types import SimpleNamespace as P
        def bad(*numbers):
            ps = [P(source=f"{n} Арендатор обязан", flags=[]) for n in numbers]
            ru_layout.flag_numbers(ps)
            return [n for n, p in zip(numbers, ps) if p.flags]
        self.assertEqual(bad("3.1.7.", "4.", "4.1.", "4.1.1.", "4.1.2.", "4.2.", "5.", "5.1.", "5.1.1."), [])
        self.assertEqual(bad("4.", "4.3.", "4.1.2.", "4.1.3."), ["4.3."])
        self.assertEqual(bad("5.1.17.", "5.118.", "5.1.19.", "5.1.258,", "5.1.20."), ["5.118.", "5.1.258,"])

    def test_no_real_line_is_dropped_for_low_confidence(self):
        for line in ("Помещений,", "«Арендодатель»", "ОГРН 1067746204162:", "ООО «МАРКОЛИН-РУС» 7 вететао", "стр. 5 из Ю"):
            self.assertTrue(ru_ocr.real_text(line.split()), line)
        for line in ("МАКСОЦН-КО5", "нАСбЦЕ- Л-АОб и)", "ч88 | лак =^", "{86т Арев Нее", "тем"):
            self.assertFalse(ru_ocr.real_text(line.split()), line)
        rows = [("Помещений,", 0, 10), ("МАКСОЦН-КО5", 0, 30), ("Арендатор", 95, 50)]
        words = [{"line": n, "text": t, "conf": c, "box": pymupdf.Rect(10, y, 60, y + 8)} for n, (t, c, y) in enumerate(rows)]
        lost = []
        with mock.patch.object(ru_ocr, "_words", lambda e, d, p, langs: [dict(w) for w in words] if langs == "rus" else []):
            lines = ru_ocr.read("", "", b"", lost)
        self.assertEqual([t for ln in lines for _, t in ln], ["Помещений,", "Арендатор"]); self.assertEqual(lost, ["МАКСОЦН-КО5"])

    def test_slips(self):
        for word, first, want in (("е", True, "•"), ("1,", True, "1."), ("©ОО", False, "ООО"), ("Гиз", False, "1 из"), ("с", False, "с")):
            self.assertEqual(ru_ocr.tidy_word(word, first), want)
        r = pymupdf.Rect(0, 0, 9, 9); line = [(r, "счет"), (r, "30101"), (r, "81024525000047"), (r, "6")]
        ru_ocr._account(line)
        self.assertEqual([t for _, t in line], ["счет", "30101810245250000476"])


class WholeRun(unittest.TestCase):
    class Words(translate.EchoProvider):
        WORDS = {}

        def call(self, system, payload):
            out = []
            for s in payload["segments"]:
                t = s["text"]
                for a, b in self.WORDS.items():
                    t = t.replace(a, b)
                out.append({"id": s["id"], "text": t})
            return json.dumps({"translations": out, "newly_established_terms": [], "review_notes": []}), {}

    def test_scan_to_english(self):
        class Ai(self.Words):
            WORDS = {"Предмет договора": "Subject of the Agreement", "Арендодатель передает, а Арендатор принимает во временное владение и пользование нежилые помещения общей площадью": "The Landlord transfers and the Tenant accepts for temporary possession and use non-residential premises with a total area of",
                     "Арендатор не вправе передавать Помещение третьим лицам без письменного согласия Арендодателя": "The Tenant may not transfer the Premises to third parties without the written consent of the Landlord",
                     "ИНН": "INN", "Р/счет": "Settlement account", "Договор": "Agreement"}
        with mock.patch.object(ru_ocr, "find", lambda: ("x", "y")), mock.patch.object(ru_ocr, "read", lambda e, d, png, lost: Reading.reader(png)):
            got, result = run(Reading.scan(), "ru", "en", Ai)
        text = " | ".join(got)
        for want in ("Subject of the Agreement", "a total area of 695.14 sq. m.", "may not transfer", "INN 7701640763", "40701810800000004532"):
            self.assertIn(want, text)
        self.assertNotRegex(text, "[А-Яа-я]"); self.assertEqual(result["stats"]["flagged"], 0, result["warnings"])

    def test_digital_to_russian(self):
        class Ai(self.Words):
            WORDS = {"The Tenant shall pay the rent by": "Арендатор обязан вносить арендную плату до"}
        got, result = run(page_pdf([(60, 100, "The Tenant shall pay the rent by February 1, 2025.")]), "en", "ru", Ai)
        self.assertEqual([t.replace("\xa0", " ") for t in got], ["Арендатор обязан вносить арендную плату до 1 февраля 2025 г."])

    def test_a_stamp_does_not_push_the_text_down_in_the_editor(self):
        """V49: the editor took the stamp at the foot of a page for a letterhead and piled all blocks up below it."""
        from types import SimpleNamespace as P
        from app.engine import edit_unchanged
        from app.engine.model import Paragraph
        from app.engine.rich_editor import validate_edit
        from app.languages.features import editor_page
        head, stamp, plan = (0, 0, 595, 80), (64, 660, 172, 769), (81, 196, 548, 431)
        pm = P(number=0, width=595, height=842, protected=[head, stamp, plan])
        p = Paragraph(id="p0-1", page=0, bbox=(60, 300, 300, 320), avail=(60, 300, 300, 320), source="а", lines=[], size=11, target="Text")
        page = editor_page(P(source_lang="ru", target_lang="en"), pm)
        self.assertEqual(page.protected, [head]); self.assertEqual(len(pm.protected), 3)        # the cleaner still sees all
        self.assertEqual(edit_unchanged.shown(p, page)["box"][1], 300)
        validate_edit({"rich": {"html": "Text", "box": [60, 700, 300, 720]}}, p, page)           # moving over a stamp is allowed
        with self.assertRaises(ValueError):
            validate_edit({"rich": {"html": "Text", "box": [60, 40, 300, 60]}}, p, page)
        for src in ("sv", "fr", "tr", "nl", "pl"):
            self.assertIs(editor_page(P(source_lang=src, target_lang="en"), pm), pm)

    def test_russian_has_the_full_editor(self):
        self.assertIn("ru", ADVANCED)


if __name__ == "__main__":
    unittest.main()
