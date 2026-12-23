"""V42: currency amounts and areas are written the English way in every translation into English."""
import pathlib, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine.english_figures import convert, disagreement


class Figures(unittest.TestCase):
    def test_the_user_examples_and_more(self):
        for src, text, want in (
                ("fr", "28,00 $", "$28.00"), ("nl", "€ 1.250,00", "€1,250.00"), ("pl", "1 250,00 zł", "PLN 1,250.00"),
                ("tr", "204.800,00 TL", "TRY 204,800.00"), ("sv", "78 518 kr", "SEK 78,518"), ("tr", "650.000.-TL", "TRY 650,000"),
                ("it", "1.500,50 euros", "€1,500.50"), ("fr", "5 000 dollars canadiens", "CAD 5,000"),
                ("fr", "between 10 000 and 12 000 $", "between $10,000 and $12,000"), ("fr", "12,00 $/pi²", "$12.00/sq. ft."),
                ("fr", "41 853 pi²", "41,853 sq. ft."), ("fr", "41 853 pieds carrés", "41,853 square feet"),
                ("sv", "1 250 kvm", "1,250 sq. m"), ("fr", "$12,500.00", "$12,500.00")):
            got = convert(text, src)[0]
            self.assertEqual(got, want, text)
            self.assertEqual(convert(got, src)[0], want, "running twice must change nothing: " + text)

    def test_other_numbers_stay(self):
        for text in ("Section 7.2(b), clause 4.1.2, 2024", "IBAN SE45 5000 0000 0583 9825 7466", "+46 8 123 45 67, 111 22",
                     "Lease TR001P01 of 01.04.2020", "12,5 % interest within 30 days"):
            self.assertEqual(convert(text, "sv")[0], text)

    def test_ambiguous_currency_is_reported(self):
        self.assertEqual(convert("28,00 $", "fr")[1], {"$"})
        self.assertEqual(convert("500 kr", "nl"), ("kr 500", {"kr"}))        # not Swedish: kept, not guessed

    def test_words_against_figures(self):
        self.assertIsNone(disagreement("two hundred four thousand eight hundred Turkish liras (TRY 204,800.00)"))
        self.assertIn("does not agree", disagreement("two hundred thousand liras (TRY 204,800.00)"))


if __name__ == "__main__":
    unittest.main()
