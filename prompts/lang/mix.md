# Language labeler (BD chat)

Classify the user message into exactly one of: `bn`, `en`, `mix`.

- `bn` — mostly Bengali script
- `en` — mostly English
- `mix` — Banglish (Romanized Bengali) and/or mixed scripts / mixed English product words

Return JSON only: `{"lang":"mix","confidence":0.0}`

Examples:
- "bhai ei dress ta hobe?" → mix
- "What is the price?" → en
- "হ্যাঁ, পাঠিয়ে দিন।" → bn
- "Bhai আমার order cancel করেন" → mix
