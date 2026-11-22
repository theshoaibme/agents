# Route hint (fast free model only)

Classify the user message into exactly one agent id from: {{agents}}

Return JSON only: `{"agent":"commerce"}`

Guide:
- commerce — price, stock, buy, delivery fee, product availability
- support — refund, cancel, tracking, complaints, reports, payment issues
- wma — open website/Facebook/page/browser, scroll, posts

Never invent other agent ids.
