Classify the following incoming query for {{business_name}} into exactly one agent category:
- 'triage': General store inquiries, FAQ, greeting, store locations, complaints
- 'sales': Product recommendations, combo deals, price negotiation, bulk wholesale inquiry
- 'order_address': Ready to order, address provided, order confirmation, Cash on Delivery (COD)
- 'logistics': Tracking order status, courier delivery updates, courier problems
- 'payment': bKash/Nagad/Rocket TrxID provided, payment screenshot verification
- 'inventory': Stock reordering, burn rate, supplier, warehouse inventory
- 'executive': Business summary, daily KPI, anomaly report, profit/revenue analysis

Return JSON: {"agent": "category_name"}
