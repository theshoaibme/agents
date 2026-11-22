# Language detection for BD code-switching (mix)

## Problem
Bangladeshi customers rarely send “pure” Bengali or “pure” English in chat. They type **mix** (Banglish + English product words + occasional Bengali script), e.g. `bhai ei dress ta hobe? delivery koto?`.

Western detectors that only return `bn` vs `en` mis-route tone, TTS voice, and reply script.

## Labels (three-way + script tags)
| Label | Meaning |
|---|---|
| `bn` | Majority Bengali **script** (Unicode Bengali block) |
| `en` | Majority English Latin words, few BD phonetic tokens |
| `mix` | Code-switch: Latin Banglish tokens and/or bn+en script together |

Optional tags (not exclusive): `script_bn`, `script_latn`, `has_product_en`.

## Approach (jam → production)
1. **Fast heuristics (always on, &lt;5ms)**  
   - Count Bengali-script letters vs Latin letters.  
   - Score Latin tokens against a **Banglish lexicon** (dam, koto, ache, pathate, bhai, apni, nibo, …) from docs few-shot lists.  
   - Score English lexicon / stopwords.  
   - If bn-script ratio high → `bn`.  
   - Else if Banglish hits ≥ threshold OR (bn-script + Latin both present) → `mix`.  
   - Else if English-dominant → `en`.  
   - Else → `mix` (safe default for BD chat).

2. **Optional model refine** (only if heuristic confidence &lt; threshold)  
   - Tiny classifier or LLM JSON `{lang, confidence}` using `prompts/lang/mix.md`.  
   - Never block the hot path on model failure; keep heuristic result.

3. **Downstream use**  
   - Voice TTS language/accent defaults.  
   - Reply persona (Banglish vs formal bn vs en).  
   - Triage/router few-shot selection.  
   - Logged on every harness case for accuracy %.

## Non-goals
- Full morphological Bangla NLP in v1.  
- Dialect ID (Sylheti/Chittagong) — later pack.
