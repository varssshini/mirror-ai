"""V44: translate with a model on this computer (or your own network), without the internet.

Works with Ollama, LM Studio, llama.cpp (llama-server) and vLLM. Translation models are not chat assistants: they take
one text and return its translation. They cannot follow the rulebook prompt or answer in JSON, and each family has its
own prompt. So each block is sent alone, in the model's own format, and this module - not the model - guarantees that
numbers, dates, blanks and bold/italic/superscript marks come back:

  1. the text is sent with its real figures, and every figure must be found again in the answer;
  2. else it is sent with the ⟦1⟧ tokens;
  3. else the text between the figures is translated piece by piece (flagged, the wording needs a look).

Layout is not touched here: the pipeline puts each block back in its place, as for every other AI.
A model that is not one of the known translation models gets the normal rulebook prompt (translate.OpenAIProvider)."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections import Counter

from .glossary import find as find_terms
from .protect import TAG, TOKEN, check, needs_translation

DEFAULT_URL = "http://localhost:11434/v1"            # Ollama
TIMEOUT = 900                                        # a large model without a graphics card is slow

# name: what Ollama calls the model. missing: app languages the model's card does not list.
PRESETS = [
    {"name": "translategemma:27b", "label": "Google TranslateGemma 27B", "size": "17 GB"},
    {"name": "translategemma:12b", "label": "Google TranslateGemma 12B", "size": "8.1 GB"},
    {"name": "translategemma:4b", "label": "Google TranslateGemma 4B", "size": "3.3 GB"},
    {"name": "hf.co/tencent/Hy-MT3-30B-A3B-GGUF:Q4_K_M", "label": "Tencent Hy-MT3 30B-A3B", "size": "19.5 GB"},
    {"name": "hf.co/tencent/HY-MT1.5-7B-GGUF:Q4_K_M", "label": "Tencent HY-MT1.5 7B", "size": "4.6 GB"},
    {"name": "hf.co/tencent/HY-MT1.5-1.8B-GGUF:Q4_K_M", "label": "Tencent HY-MT1.5 1.8B", "size": "1.1 GB"},
    {"name": "hf.co/pfnet/plamo-3-translate-31b-GGUF:Q4_K_M", "label": "PLaMo 3 Translate 31B", "size": "19.5 GB"},
    {"name": "madlad400-10b-mt", "label": "Google MADLAD-400 10B MT (llama.cpp only)", "size": "7.8 GB"},
]
MISSING = {"hymt": {"sv": "Swedish"}, "plamo": {"sv": "Swedish", "tr": "Turkish"}}
# text and answer must both fit the context: Ollama gives 4096 tokens by default, TranslateGemma reads 2K, MADLAD 512
MAX_CHARS = {"gemma": 3000, "hymt": 3000, "hymt3": 3000, "plamo": 3000, "madlad": 700}

_ZH = {"en": "英语", "fr": "法语", "de": "德语", "es": "西班牙语", "it": "意大利语", "pt": "葡萄牙语", "nl": "荷兰语",
       "pl": "波兰语", "tr": "土耳其语", "ru": "俄语", "uk": "乌克兰语", "ar": "阿拉伯语", "he": "希伯来语", "hi": "印地语",
       "ta": "泰米尔语", "te": "泰卢固语", "bn": "孟加拉语", "ur": "乌尔都语", "zh": "中文", "ja": "日语", "ko": "韩语",
       "vi": "越南语", "th": "泰语", "id": "印尼语", "ms": "马来语", "cs": "捷克语"}
_SUPER, _SUB = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"), str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def family(model: str) -> str:
    """gemma | hymt | hymt3 | plamo | madlad | generic, from the model's name."""
    name = re.sub(r"[_\s]", "-", model.lower())
    if "translategemma" in name:
        return "gemma"
    if re.search(r"hy-?mt|hunyuan-mt", name):
        return "hymt3" if re.search(r"mt-?3", name) else "hymt"
    return "plamo" if "plamo" in name else "madlad" if "madlad" in name else "generic"


def unsupported(model: str, src: str, tgt: str) -> str:
    """Why this model cannot do this language pair ('' = fine)."""
    fam = family(model)
    for code in (src, tgt):
        if code in MISSING.get(fam, {}):
            return f"{model} does not support {MISSING[fam][code]}. Choose TranslateGemma or Hy-MT3 for this language."
    if fam == "gemma" and src == "auto":
        return "TranslateGemma needs to know the source language. Choose it instead of Auto-detect."
    return ""


class LocalServerError(RuntimeError):
    pass


def root_of(url: str) -> str:
    return re.sub(r"/v1$", "", (url or DEFAULT_URL).strip().rstrip("/"))


def _http(url: str, body: dict | None = None, key: str = "", timeout: float = TIMEOUT) -> dict:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # never through an internet proxy
    try:
        with opener.open(urllib.request.Request(url, data, headers), timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        if e.code == 404 and "model" in detail.lower():
            raise LocalServerError(f"The local server does not have this model. Download it there first. ({detail})") from None
        raise LocalServerError(f"The local model server answered with error {e.code}: {detail}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise LocalServerError(f"Could not reach the local model server at {root_of(url.split('/v1/')[0].split('/api/')[0])}. "
                               f"Start it (for example Ollama) and try again. ({getattr(e, 'reason', e)})") from None


def is_ollama(root: str, key: str = "") -> bool:
    try:
        return "models" in _http(root + "/api/tags", key=key, timeout=5)
    except (LocalServerError, ValueError):
        return False


def list_local_models(url: str, key: str = "") -> list[str]:
    return sorted(m["id"] for m in _http(root_of(url) + "/v1/models", key=key, timeout=8).get("data") or [])


def prompt(fam: str, model: str, text: str, src: tuple[str, str], tgt: tuple[str, str], terms: dict[str, str]):
    """-> (prompt text, raw?, stop strings). src and tgt are (code, English name). raw = sent without a chat template."""
    (sc, sn), (tc, tn) = src, tgt
    if fam == "gemma":
        if "vllm-translategemma" in model.lower():
            return f"<<<source>>>{sc}<<<target>>>{tc}<<<text>>>{text}", False, []
        return (f"You are a professional {sn} ({sc}) to {tn} ({tc}) translator. Your goal is to accurately convey the "
                f"meaning and nuances of the original {sn} text while adhering to {tn} grammar, vocabulary, and cultural "
                f"sensitivities.\nProduce only the {tn} translation, without any additional explanations or commentary. "
                f"Please translate the following {sn} text into {tn}:\n\n\n{text}"), False, []
    if fam == "hymt3":
        ref = "".join(f"{a} translates to {b}\n" for a, b in terms.items())
        return ((f"Reference the following translations:\n{ref}\n" if ref else "") + f"Translate the following text into {tn}.\n"
                f"Note that you should only output the translated result without any additional explanation:\n\n{text}"), False, []
    if fam == "hymt":
        if terms and tc in _ZH:
            ref = "".join(f"{a} 翻译成 {b}\n" for a, b in terms.items())
            return f"参考下面的翻译：\n{ref}将以下文本翻译为{_ZH[tc]}，注意只需要输出翻译后的结果，不要额外解释：\n{text}", False, []
        return f"Translate the following segment into {tn}, without additional explanation.\n\n{text}", False, []
    if fam == "plamo":
        ref = "".join(f"<|plamo:index|>{a}<|plamo:item|>{b}" for a, b in terms.items())
        return ("<|plamo:tag|>dataset<|plamo:msg|>translation" + (f"<|plamo:tag|>glossary{ref}" if ref else "")
                + f"<|plamo:tag|>input<|plamo:msg|>{text}<|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>{tc}<|plamo:msg|>",
                True, ["<|plamo:tag|>", "<|plamo:bos|>"])
    return f"<2{tc}> {text}", True, []                                        # madlad


def sampling(fam: str) -> dict:
    """Settings recommended on the model cards."""
    if fam == "hymt":
        return {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repetition_penalty": 1.05}
    if fam == "hymt3":
        return {"temperature": 0.7, "top_p": 1.0}
    return {"temperature": 0}


def split_text(text: str, limit: int) -> list[str]:
    """Pieces of at most about `limit` characters, cut after a sentence (or at a space)."""
    out, cur = [], ""
    for part in re.split(r"(?<=[.;:!?])(?=\s)", text):
        if cur and len(cur) + len(part) > limit:
            out.append(cur)
            cur = ""
        while len(part) > limit:
            cut = part.rfind(" ", 1, limit)
            cut = cut if cut > 0 else limit
            out.append(part[:cut])
            part = part[cut:]
        cur += part
    return [*out, cur] if cur else out


def scripts_to_unicode(text: str) -> tuple[str, set[str]]:
    """m<sup>2</sup> -> m², which every model copies. Returns also the characters made, to turn them back."""
    made: set[str] = set()

    def swap(m):
        s = m.group(2).translate(_SUPER if m.group(1) == "sup" else _SUB)
        made.update(s)
        return s
    return re.sub(r"<(sup|sub)>(\d+)</\1>", swap, text), made


def scripts_to_tags(text: str, made: set[str]) -> str:
    for table, tag in ((_SUPER, "sup"), (_SUB, "sub")):
        chars = {chr(v): chr(k) for k, v in table.items() if chr(v) in made}
        if chars:
            text = re.sub(f"[{''.join(chars)}]+", lambda m: f"<{tag}>{''.join(chars[c] for c in m.group(0))}</{tag}>", text)
    return text


def put_tokens_back(answer: str, sent_tokens: list[str], values: list[str]) -> str | None:
    """Find every protected figure in the answer and swap it for its token. None if one is missing or a new number
    appeared. A figure the model re-formatted (1.150,00 -> 1,150.00) counts: the token restores the exact original."""
    found: dict[str, str] = {}
    for n in sorted(sent_tokens, key=lambda t: -len(values[int(t) - 1])):      # long figures first
        value = values[int(n) - 1]
        edge = lambda c, side: (r"(?<!\d)" if side == 0 else r"(?!\d)") if c.isdigit() else ""  # noqa: E731
        m = re.search(edge(value[0], 0) + re.escape(value) + edge(value[-1], 1), answer)
        if not m:
            digits = re.sub(r"\D", "", value)
            m = next((x for x in re.finditer(r"\d(?:[\d.,'/:\u00a0\u202f -]*\d)?", answer)
                      if digits and re.sub(r"\D", "", x.group(0)) == digits), None)
        if not m:
            return None
        mark = chr(0xF0000 + len(found))
        found[mark] = f"⟦{n}⟧"
        answer = answer[:m.start()] + mark + answer[m.end():]
    return "".join(found.get(c, c) for c in answer)


_ASIAN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def wrong_script(answer: str, source: str, tgt: str) -> bool:
    """Chinese, Japanese or Korean letters in a translation into another language (HY-MT does this with short titles)."""
    return tgt not in ("zh", "ja", "ko") and bool(_ASIAN.search(answer)) and not _ASIAN.search(source)


_NAMES = {"TRY": "(?:Turkish liras?|TL)", "PLN": "(?:(?:Polish )?zloty(?:s|ch)?|zł)", "SEK": "(?:Swedish kron(?:a|or)|kr)",
          "€": "(?:euros?|EUR)"}


def one_currency(text: str) -> str:
    """TRY 11,776.00 Turkish Liras -> TRY 11,776.00 (small models name the currency twice)."""
    for code, name in _NAMES.items():
        text = re.sub(rf"({code} ?\d[\d.,]*\d|{code} ?\d) {name}\b", r"\1", text, flags=re.I)
    return text


def tidy(answer: str, source: str) -> str:
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S)
    answer = re.sub(r"<(?:end_of_turn|eos|/s|\|im_end\|)>|</s>", "", answer).strip()
    if len(answer) > 1 and answer[0] in "\"“«" and answer[-1] in "\"”»" and source.strip()[:1] not in "\"“«":
        answer = answer[1:-1].strip()
    return re.sub(r"\s*\n\s*", " ", answer) if "\n" not in source.strip() else answer


def upper(text: str, lang: str) -> str:
    """Capitals, leaving tokens and tags alone."""
    parts = re.split(r"(</?(?:b|i|sup|sub)>)", text)
    return "".join(p if TAG.fullmatch(p) else (p.replace("i", "İ") if lang == "tr" else p).upper() for p in parts)


class LocalProvider:
    """Same interface as the other providers in translate.py."""

    def __init__(self, s, names: dict[str, str]):
        self.s, self.names = s, names
        self.fam = family(s.model)
        self.root = root_of(s.base_url)
        self.ollama = is_ollama(self.root, s.api_key)
        self.values = s.token_values or {}

    # ---------------------------------------------------------------- one request
    def ask(self, text: str, terms: dict[str, str], usage: Counter) -> str:
        src = (self.s.source_lang, self.names.get(self.s.source_lang, self.s.source_lang))
        tgt = (self.s.target_lang, self.names.get(self.s.target_lang, self.s.target_lang))
        body, raw, stop = prompt(self.fam, self.s.model, text, src, tgt, terms)
        if self.fam == "gemma" and not self.ollama and not body.startswith("<<<"):
            # outside Ollama the model's own chat template refuses a plain message, so the turn is written here
            body, raw, stop = f"<start_of_turn>user\n{body}<end_of_turn>\n<start_of_turn>model\n", True, ["<end_of_turn>"]
        limit = min(2048, 64 + 2 * len(text)) if self.fam != "madlad" else 512
        options = sampling(self.fam)
        if raw and self.ollama:                       # Ollama adds its template everywhere except here
            got = _http(self.root + "/api/generate", {
                "model": self.s.model, "prompt": body, "raw": True, "stream": False,
                "options": {"num_predict": limit, "stop": stop, "temperature": options["temperature"]}}, self.s.api_key)
            answer, cut = got.get("response", ""), got.get("done_reason") == "length"
            usage.update({"in": got.get("prompt_eval_count") or 0, "out": got.get("eval_count") or 0})
        else:
            common = {"model": self.s.model, "max_tokens": limit, "stream": False, **options, **({"stop": stop} if stop else {})}
            if raw:
                got = _http(self.root + "/v1/completions", {**common, "prompt": body}, self.s.api_key)
                answer = got["choices"][0].get("text", "")
            else:
                got = _http(self.root + "/v1/chat/completions",
                            {**common, "messages": [{"role": "user", "content": body}]}, self.s.api_key)
                answer = got["choices"][0]["message"].get("content") or ""
            cut = got["choices"][0].get("finish_reason") == "length"
            used = got.get("usage") or {}
            usage.update({"in": used.get("prompt_tokens") or 0, "out": used.get("completion_tokens") or 0})
        for s in stop:
            answer = answer.split(s)[0]
        answer = tidy(answer, text)
        grows = 9 if self.s.source_lang in ("zh", "ja", "ko", "auto") else 4
        too_long = len(answer) > grows * len(text) + 80                            # repeating itself or explaining
        return "" if cut or too_long else answer

    def ask_long(self, text: str, terms: dict[str, str], usage: Counter) -> str:
        out = []
        for part in split_text(text, MAX_CHARS[self.fam]):
            if not re.search(r"[^\W\d_]", TOKEN.sub("", part)):
                out.append(part)
                continue
            got = self.ask(part.strip(), terms, usage)
            if terms and (not got or wrong_script(got, part, self.s.target_lang)):
                got = self.ask(part.strip(), {}, usage)              # the word list confused it: once more without
            if not got or wrong_script(got, part, self.s.target_lang):
                return ""
            out.append(re.match(r"\s*", part).group(0) + got)
        return "".join(out)

    # ---------------------------------------------------------------- one block
    def translate(self, text: str, values: list[str], terms: dict[str, str], usage: Counter) -> tuple[str, str]:
        """text holds ⟦n⟧ tokens and tags. -> (translation with the same tokens and tags, note for the reviewer)."""
        whole = re.fullmatch(r"\s*<(b|i)>((?:(?!</?\1>).)*)</\1>\s*", text, re.S)
        if whole:                                                              # one style for the whole block
            got, note = self.translate(whole.group(2), values, terms, usage)
            return (f"<{whole.group(1)}>{got}</{whole.group(1)}>" if got else ""), note
        note = ""
        for keep_tags in ((True, False) if TAG.search(text) else (True,)):
            base = text if keep_tags else TAG.sub("", text)
            tokens = TOKEN.findall(base)
            wanted = Counter(TAG.findall(base))
            for real in ((True, False) if tokens and values else (False,)):
                sent = TOKEN.sub(lambda m: values[int(m.group(1)) - 1], base) if real else base
                sent, made = scripts_to_unicode(sent)
                got = self.ask_long(sent, terms, usage)
                if not got:
                    continue
                if real:
                    # superscript digits made from a token (m<sup>⟦1⟧</sup>) become ordinary digits again to be found
                    got = put_tokens_back(scripts_to_tags(got, made), tokens, values)
                    if got is None:
                        continue
                    left, known = TOKEN.sub("", got), TOKEN.sub("", base)
                    if Counter(re.findall(r"\d+", left)) - Counter(re.findall(r"\d+", known)):
                        continue                                               # a number that is not in the source
                else:
                    got = scripts_to_tags(got, made)
                if not check(base, got) and Counter(TAG.findall(got)) == wanted:
                    return self.finish(base, got), note
            if keep_tags and TAG.search(text):
                note = "Local model: bold, italic or raised characters inside this block were not kept, please check"
        # last resort: the words between the figures, one piece at a time - the figures cannot be lost
        plain = TAG.sub("", text)
        out = []
        for piece in re.split(r"(⟦\d+⟧)", plain):
            if TOKEN.fullmatch(piece) or not needs_translation(piece):
                out.append(piece)
                continue
            got = self.ask_long(piece.strip(), terms, usage)
            if not got or TOKEN.search(got) or re.search(r"\d", got) and not re.search(r"\d", piece):
                return "", ""
            out.append(re.match(r"\s*", piece).group(0) + got + re.search(r"\s*$", piece).group(0))
        return self.finish(plain, "".join(out)), "Local model: translated in pieces around the figures, please check the wording"

    def finish(self, source: str, answer: str) -> str:
        letters = [c for c in TOKEN.sub("", TAG.sub("", source)) if c.isalpha()]
        if len(letters) > 3 and all(c.isupper() for c in letters):
            return upper(answer, self.s.target_lang)
        return answer

    def call(self, system: str, payload: dict) -> tuple[str, dict]:
        usage: Counter = Counter()
        locked = payload.get("locked_glossary") or {}
        rows, notes = [], []
        for seg in payload["segments"]:
            terms = find_terms(locked, TAG.sub("", seg["text"]))
            got, note = self.translate(seg["text"], self.values.get(seg["id"], []), terms, usage)
            if got:
                rows.append({"id": seg["id"], "text": got})
            if note:
                notes.append({"id": seg["id"], "issue": note})
        raw = json.dumps({"translations": rows, "newly_established_terms": [], "review_notes": notes}, ensure_ascii=False)
        return raw, {"model used": self.s.model, "prompt": f"{self.fam} format, one block at a time (the system prompt is not sent)",
                     "tokens in": usage["in"], "tokens out": usage["out"]}
