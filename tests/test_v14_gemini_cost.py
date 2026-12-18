"""Gemini cost cap: thinking is limited for unlocked languages, untouched for Dutch/Italian, and falls back safely."""
import json, os, pathlib, sys, types, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import translate  # noqa: E402
from app.engine.translate import Settings  # noqa: E402


class FakeClient:
    def __init__(self, reject=False):
        self.calls, self.reject = [], reject
        self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        if self.reject and "reasoning_effort" in kw:
            raise RuntimeError("Error code: 400 - reasoning_effort is not supported for this model")
        msg = types.SimpleNamespace(content=json.dumps({"translations": [], "newly_established_terms": []}), refusal=None)
        usage = types.SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15, prompt_tokens_details=None)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg, finish_reason="stop")], usage=usage, model="m")


def provider(src, tgt, reject=False, prov="gemini"):
    p = translate.OpenAIProvider.__new__(translate.OpenAIProvider)
    p.s = Settings(provider=prov, model="gemini-flash-latest", source_lang=src, target_lang=tgt)
    p.strict = True; p.client = FakeClient(reject)
    return p


class GeminiCost(unittest.TestCase):
    def setUp(self):
        os.environ.pop("GEMINI_REASONING_EFFORT", None)
        self.addCleanup(os.environ.pop, "GEMINI_REASONING_EFFORT", None)

    def sent(self, p):
        p.call("sys", {"segments": []}); return p.client.calls[-1]

    def test_polish_is_capped(self):
        self.assertEqual(self.sent(provider("pl", "en")).get("reasoning_effort"), "low")
        self.assertEqual(self.sent(provider("en", "pl")).get("reasoning_effort"), "low")

    def test_dutch_and_italian_unchanged(self):
        for pair in (("nl", "en"), ("en", "nl"), ("it", "en")):
            self.assertNotIn("reasoning_effort", self.sent(provider(*pair)), pair)

    def test_override_and_off(self):
        os.environ["GEMINI_REASONING_EFFORT"] = "minimal"
        self.assertEqual(self.sent(provider("pl", "en"))["reasoning_effort"], "minimal")
        self.assertEqual(self.sent(provider("nl", "en"))["reasoning_effort"], "minimal")   # explicit choice applies to all
        os.environ["GEMINI_REASONING_EFFORT"] = "off"
        self.assertNotIn("reasoning_effort", self.sent(provider("pl", "en")))

    def test_other_providers_untouched(self):
        self.assertNotIn("reasoning_effort", self.sent(provider("pl", "en", prov="openai")))

    def test_falls_back_when_the_model_rejects_it(self):
        p = provider("pl", "en", reject=True)
        p.call("sys", {"segments": []})
        self.assertEqual(len(p.client.calls), 2); self.assertNotIn("reasoning_effort", p.client.calls[-1])
        p.call("sys", {"segments": []})                                   # remembered: no second wasted request
        self.assertEqual(len(p.client.calls), 3)


if __name__ == "__main__":
    unittest.main()
