# Who this is for, and who it isn't

A plain look at what people would use openline for, how well it fits each job, and what to run.

## 1. Taking landlines out of an SMS list (best fit)

A text to a landline is wasted money and counts against your delivery rate. You want the mobiles.

```bash
openline csv leads.csv
```

Send to `mobile.csv`. Look at `other.csv` before deciding on the `voip` rows: many internet-phone numbers can receive texts, some can't.

How well it fits: well. For this job the errors are cheap. A landline that slipped into the mobile file costs one undelivered text. A mobile that was filed as a landline (a ported number) is a contact you skipped. Neither is a disaster, so the free answer is usually enough.

## 2. Cutting the bill for a paid lookup (strong fit)

If you need port-aware answers, you are going to pay a lookup service per number. openline can make that list much shorter, because most numbers don't need the paid answer:

- Numbers outside the US and Canada are settled by their number range.
- Invalid numbers, toll-free numbers and duplicates don't need a lookup at all.
- A number in a wireless carrier's block is the case people least often need confirmed: moving a mobile number to a landline is unusual. (We have no free data to put a figure on that.) What the paid lookup is most needed for is the other direction: numbers first issued as landlines that now ring a mobile.

See what it would cost before spending anything (no key needed, nothing is sent):

```bash
openline csv leads.csv --exact-estimate
openline csv leads.csv --exact-estimate --exact-for non-mobile
```

Then run it with your own Twilio key:

```bash
openline csv leads.csv --exact --exact-for non-mobile
```

How well it fits: well, and this is the honest way to use the free data for anything where a wrong answer is expensive. `--exact-for non-mobile` trusts wireless-block answers, so a mobile number that moved to an internet-phone app will still say `mobile`.

## 3. Deciding which numbers a dialer may call (partial fit, read this)

In the US, calling rules treat mobiles more strictly than landlines. The costly mistake is treating a mobile as a landline, and that is exactly the mistake free data makes: a landline number ported to a mobile still looks like a landline here.

So in free mode, use openline only in the safe direction: treat everything in `mobile.csv` as mobile, and do not treat `landline.csv` as cleared. To clear landlines, use exact mode (use case 2) or a compliance vendor. openline doesn't check consent, do-not-call lists or reassigned numbers, and nothing here is legal advice.

How well it fits: as a first pass and a cost cutter, yes. As the only check, no.

## 4. Cleaning a CRM export (good fit)

Every row gets `phone_e164` (one standard format), `phone_valid`, `phone_country` and a `phone_duplicate` mark when the same number appeared in an earlier row, however it was written. `invalid.csv` collects the rows nobody can dial, each with a reason: too short, damaged by Excel, a made-up 555 number.

For a list with contacts in many countries and numbers in local format, point openline at the country column:

```bash
openline csv contacts.csv --region-column Country
```

The column must hold two-letter country codes (`US`, `GB`, `DE`). Rows where it is empty or isn't a code use the default country, and the summary says how many.

How well it fits: well. This part doesn't depend on the ported-number problem at all.

## 5. Flagging risky numbers at signup (limited fit)

Some products treat VoIP numbers as a fraud signal. From Python:

```python
from openline import check
r = check(form_value, region="US")
if not r.valid or r.type == "voip": ...
```

How well it fits: partly. The `voip` label only covers blocks held by the big internet-phone wholesalers on a hand-kept list, and a determined user can get a number that looks like a mobile. Use it as one signal. It is fast (no network), so it can run inline on a form.

## 6. Quick checks by an agent or at the terminal (good fit)

```bash
openline check "(202) 456-1111"
pbpaste | openline check -
```

Or ask your agent with the skills or MCP server installed. The answer comes with a plain reason and a note when the input had to be interpreted.

## What it is not for

- **Finding out if a number is in service.** openline never dials or texts.
- **Finding out who owns a number.** No names, no addresses, no lookup of people.
- **Proof of compliance.** See use case 3.
- **Lists of tens of millions of rows.** It reads the whole file into memory, about 1.5 KB a row. Split the file first.
