# Mirror AI V44 - translate offline with a local model

## What is new

A new choice under "Translate with": **Local model**. The app sends the text to a model server on this computer, or on
another computer of your network, and rebuilds the page as for every other AI. No key, no cost, no internet needed once
the model is downloaded. OCR, layout, PDF and Word already ran on this computer.

| Model | Download | How to get it |
|---|---|---|
| Google TranslateGemma 27B | 17 GB | `ollama pull translategemma:27b` |
| Google TranslateGemma 12B | 8.1 GB | `ollama pull translategemma:12b` |
| Google TranslateGemma 4B | 3.3 GB | `ollama pull translategemma:4b` |
| Tencent Hy-MT3 30B-A3B | 19.5 GB | `ollama pull hf.co/tencent/Hy-MT3-30B-A3B-GGUF:Q4_K_M` |
| Tencent HY-MT1.5 7B | 4.6 GB | `ollama pull hf.co/tencent/HY-MT1.5-7B-GGUF:Q4_K_M` |
| Tencent HY-MT1.5 1.8B | 1.1 GB | `ollama pull hf.co/tencent/HY-MT1.5-1.8B-GGUF:Q4_K_M` |
| PLaMo 3 Translate 31B | 19.5 GB | `ollama pull hf.co/pfnet/plamo-3-translate-31b-GGUF:Q4_K_M` |
| Google MADLAD-400 10B MT | 7.8 GB | `llama serve -hf steampunque/madlad400-10b-mt-MP-GGUF:Q6_K_H` (llama.cpp) |

The model must fit in memory (graphics card, or RAM and then slowly).

## Setting it up

1. Install Ollama and run one of the commands above once, while online.
2. In the app choose Local model. It finds Ollama at `http://localhost:11434/v1` and lists the downloaded models.
3. LM Studio, llama.cpp and vLLM: AI keys > Local model > Base URL. The same for a server on another computer.

The app recognises the model by its name and uses that model's own prompt format; keep the name recognisable
(`translategemma`, `hy-mt`, `plamo`, `madlad`). Any other name is treated as a normal chat model with the full rulebook.

## How figures and layout are protected

Each block is sent alone. Every number, date and blank must come back; otherwise the block is tried again in another
form, at last word by word around the figures. A block that still fails is flagged, never printed with a wrong figure.
Bold, italic and raised characters are checked in the same way and flagged if the model dropped them.

## Limits

- Translation models cannot read the rulebook prompt. What the app does itself still applies (figures, English money and
  areas, fonts, superscripts, rule check flags). Wording rules, names to keep and consistent terms are not guaranteed.
- The word list is sent to Hy-MT and PLaMo only. For TranslateGemma and MADLAD a missed term is only flagged.
- Languages: HY-MT1.5 has no Swedish; PLaMo has no Swedish or Turkish. The app refuses these pairs.
- Licences: HY-MT1.5 is not licensed for use in the EU, the UK or South Korea. PLaMo needs registration for commercial
  use. TranslateGemma follows the Gemma terms. MADLAD's makers call it a research model, not meant for special domains.
- See V44_TEST_RESULTS.txt for which models were really run.

New: `engine/local_llm.py`, `tests/test_v44_local_models.py`.
