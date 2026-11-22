# Route-hint keywords

Editable weighted lexicon for local route hints (`commerce` | `support` | `wma`).
Loaded by `runtime/route_hint.py`. Search/edit here — do not hardcode phrases in Python.

**Phrase line:** `- text | weight` (weight optional; falls back to section `weight_default`)
**Combo line:** `- require: a, b | also: x, y | weight: N`
Matching is case-insensitive substring (text is lowercased; Bengali left as-is after NFC).

---

## support

weight_default: 2

### phrases

#### English
- tracking | 5
- track order | 5
- track | 4
- refund | 6
- refunds | 6
- refound | 5
- re-fund | 5
- cancel | 6
- cancelled | 6
- canceled | 6
- cancellation | 5
- complaint | 5
- complain | 5
- ticket | 4
- never arrived | 5
- not arrived | 5
- didnt arrive | 5
- didn't arrive | 5
- where is my order | 5
- wheres my order | 5
- where's my order | 5
- missing package | 5
- wrong item | 4
- damaged | 4
- return | 4
- exchange | 3
- replace | 3
- help desk | 3
- customer service | 3
- support | 3
- issue | 2
- problem | 2
- payment failed | 5
- payment issue | 4
- double charged | 5
- charged twice | 5
- whatsapp | 3
- lab test | 4
- report ready | 4
- trx | 3
- transaction id | 3
- bkash | 2
- nagad | 2
- rocket | 2

#### Banglish
- ashe nai | 5
- ase nai | 5
- ashenai | 5
- kothay ase | 5
- kothay ache | 5
- order kothay | 5
- tracking id | 5
- tracking ta | 4
- cancel kore | 6
- cancel den | 6
- refund den | 6
- refund chai | 6
- taka ferot | 6
- ferot | 5
- ferot chai | 6
- complain korbo | 5
- complaint korbo | 5
- problem ache | 3
- product ashe nai | 6
- parcel ashe nai | 6
- package ashe nai | 6
- diben tracking | 4

#### Bengali script
- রিপোর্ট | 5
- রিপোর্টের | 5
- ল্যাব | 4
- ল্যাব টেস্ট | 5
- পাঠিয়ে দিন | 4
- পাঠিয়ে দিন | 4
- হোয়াটসঅ্যাপ | 3
- হোয়াটসঅ্যাপ | 3
- হোয়াটসঅ্যাপে | 3
- হোয়াটসঅ্যাপে | 3
- বাতিল | 6
- বাতিল করুন | 6
- রিফান্ড | 6
- ফেরত | 5
- অভিযোগ | 5
- সমস্যা | 3
- ট্র্যাকিং | 5
- অর্ডার কোথায় | 5
- অর্ডার কোথায় | 5
- পৌঁছায়নি | 5
- পৌঁছায়নি | 5
- আসেনি | 5

### combos

- require: order | also: tracking, track, kothay, cancel, refund, ashe nai, ase nai, arrived, missing, where | weight: 6
- require: অর্ডার | also: কোথায়, কোথায়, বাতিল, রিফান্ড, ট্র্যাকিং, আসেনি | weight: 6
- require: payment | also: failed, issue, problem, wrong, double, নাই, nai | weight: 5
- require: package | also: never, missing, damaged, wrong, ashe nai | weight: 5

---

## wma

weight_default: 2

### phrases

#### English
- facebook | 5
- fb page | 5
- instagram | 4
- insta | 3
- browser | 5
- website | 4
- web site | 4
- open page | 5
- open the page | 5
- scroll | 4
- scroll down | 4
- latest post | 5
- recent post | 5
- screenshot | 3
- take screenshot | 4
- click | 2
- navigate | 3
- open url | 4
- open link | 4
- linkedin | 3
- twitter | 3
- tiktok | 3
- youtube | 3

#### Banglish
- page e | 4
- page ta | 4
- page e giye | 6
- giye | 3
- open kore | 4
- dekho | 2
- facebook page | 6
- fb te | 4
- website e | 4
- site e | 3
- post ta | 4
- latest post ta | 5

#### Bengali script
- ফেসবুক | 5
- ওয়েবসাইট | 4
- ওয়েবসাইট | 4
- ব্রাউজার | 5
- পেজ | 3
- স্ক্রল | 4
- স্ক্রিনশট | 3
- পোস্ট | 3

### combos

- require: page | also: facebook, fb, open, giye, post, browser, website, instagram | weight: 6
- require: facebook | also: page, post, open, giye, stock, dekho | weight: 5
- require: post | also: latest, open, facebook, page, recent | weight: 5
- require: পেজ | also: ফেসবুক, ওপেন, পোস্ট | weight: 6

---

## commerce

weight_default: 2

### phrases

#### English
- price | 5
- pricing | 5
- cost | 4
- how much | 4
- stock | 4
- in stock | 5
- available | 3
- availability | 3
- size | 3
- color | 2
- colour | 2
- catalog | 4
- catalogue | 4
- delivery charge | 5
- delivery fee | 5
- shipping fee | 5
- shipping charge | 5
- buy | 4
- purchase | 4
- add to cart | 4
- place order | 4
- jacket | 3
- shirt | 3
- dress | 3
- polo | 3
- leather | 2
- collection | 3
- product | 2

#### Banglish
- dam koto | 6
- dam | 4
- dam ta | 4
- koto | 2
- stock ache | 5
- ache | 2
- nibo | 5
- ami nibo | 6
- pathate | 4
- pathiye den | 4
- pathiye | 3
- delivery koto | 5
- delivery charge koto | 6
- kobe pabo | 4
- kobe asbe | 3
- shop ta kothay | 4
- shop kothay | 4
- chittagong e pathate | 5
- pathate parben | 5
- color e | 3
- size e | 3
- blue color | 3
- eid collection | 4

#### Bengali script
- দাম | 5
- দাম কত | 6
- স্টক | 4
- আছে | 2
- নিব | 5
- কিনব | 5
- ডেলিভারি | 3
- চার্জ | 3
- সাইজ | 3
- কালার | 2
- কালেকশন | 3

### combos

- require: order | also: nibo, place, buy, confirm, pathiye, purchase | weight: 4
- require: delivery | also: address, charge, koto, fee, lagbe, pathate | weight: 5
- require: stock | also: ache, available, size, color, colour, shirt, dress, jacket | weight: 4
