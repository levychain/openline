# Edge cases and limits

What openline handles, how, and what it can't do. If something here surprises you, it is a bug in the docs or the code: please open an issue.

## The limits, first

1. **Ported numbers (US, Canada).** The free data shows who a block of numbers was first assigned to. People keep their number when they move from a landline to a mobile, from a mobile to an internet phone app, or between carriers. openline can't see any of that. A "landline" answer means "first issued by a landline company". No free, public list of ported numbers exists, so nobody can fix or even measure this for free. Exact mode (your own Twilio key) is the only way around it.
2. **In service or not.** openline never dials. `valid` means the number fits the numbering plan and, in the US and Canada, sits in a block a carrier holds. The line itself may be disconnected or never handed to a customer.
3. **Who has the number now.** Numbers get reassigned to new people. openline says nothing about the subscriber. (The FCC's Reassigned Numbers Database is a separate, paid service.)
4. **VoIP is a judgement call.** In the US, `voip` means the block belongs to a wholesaler that mostly feeds internet phone services (Bandwidth, Onvoy, Telnyx and others on a hand-kept list in `src/openline/nanp.py`). Some of those numbers ring a mobile-brand phone, and some VoIP numbers sit in blocks held by carriers that aren't on the list.
5. **Countries that mix ranges.** In a few dozen countries libphonenumber can't separate mobile from landline (Mexico is the big one). openline answers `unknown` there. The list is in `evals/report.md`.
6. **The data has a date.** The US/Canada table is a snapshot. Carriers get new blocks every week. `openline info` shows its age and `openline update-data` refreshes it.
7. **Confidence is a prior.** The numbers rank the evidence (wireless block 0.85, incumbent 0.75, competitive carrier 0.6). They are not measured probabilities.
8. **Not legal advice.** Line type is one input to calling and texting rules. Consent, do-not-call lists and reassigned numbers are separate.
9. **Exact mode is Twilio only**, and it was tested against a stand-in server that copies Twilio's response format, not against a live paid account.

## How the US/Canada data is collected, and where that gets tricky

The table comes from localcallingguide.com's XML interface (one request per area code, thousands blocks included) and is cross-checked against the official NANPA and CNAC code reports. See [data sources](data-sources.md).

| Case | What happens |
| --- | --- |
| **Pooled prefixes.** One prefix (10,000 numbers) is split into ten blocks of 1,000 that can each belong to a different company. A Verizon Wireless prefix can hold a Level 3 block. | The table stores a holder per block. The seventh digit of the number picks the block. |
| **Blocks nobody holds.** In a pooled prefix some blocks sit unassigned in the pool. | `invalid`, reason `block_not_assigned`, when the table is under 60 days old. Older table: `unknown`, because the block may have been handed out since. |
| **Prefixes nobody holds.** 555-0100 to 555-0199 (reserved for fiction), typos, made-up numbers. | `invalid`, reason `prefix_not_assigned`, with the same 60-day rule. |
| **Disconnected blocks.** The source marks blocks that were returned. | Dropped at build time. |
| **Blocks assigned but not yet in service.** | Kept. The number is real even if it starts working next month. |
| **Mobile carriers filed as competitive carriers.** MetroPCS holds tens of thousands of blocks under a company code that the public data files as a competitive (wireline) carrier. | A short list of mobile-carrier names overrides the filing: `mobile`, confidence 0.75, reason ends `_by_name`. |
| **Paging companies filed as wireless.** Spok, American Messaging and others hold thousands of blocks. A pager isn't a phone. | `unknown`, reason `paging_company_block`. |
| **Cable-company home phone** (Comcast IP Phone, Charter, TWC). Delivered over the internet but fixed in a house. | `landline`, confidence 0.6. |
| **Big competitive carriers that do everything** (Level 3, MCImetro, Teleport, Paetec): business lines, wholesale, and numbers for VoIP services. | `landline`, confidence 0.6, reason `original_assignment_competitive_wireline`. This is the weakest answer openline gives. Treat it as "not a mobile block". |
| **Companies under one name for mobile and wireline** (Videotron in Canada, some rural carriers). | Whatever kind the public data files that company code as. Can be wrong for part of their numbers. |
| **Company codes with no kind** ("multiple OCN listing", a few Caribbean carriers). | `unknown`, reason `company_type_unknown`. |
| **Mobile brands that own no blocks** (Mint, Visible, Google Fi and other resellers). | Their customers' numbers sit in the host network's blocks (mobile) or in a wholesaler's blocks (`voip`). |
| **The source and the official reports disagree** on who holds a prefix. | The agreement rate is measured at build time and written into the table header (`openline info`). The eval floor requires over 97%. |
| **The official block-level report** exists only behind an interactive, CAPTCHA-protected page. | Not used. Block-level holders rest on localcallingguide.com alone. Prefix-level holders are cross-checked. |
| **The source goes away or changes format.** | `update-data` refuses any file that doesn't parse or has under 100,000 prefixes, and keeps the old table. The bundled table keeps working, getting older. |
| **Area codes that are not geographic.** 800/888/877/866/855/844/833 toll-free, 900 premium, 5XX personal numbers. | Answered by libphonenumber's ranges, never by the block table. 5XX gives `unknown` (`personal_number_range`). |
| **Caribbean and Pacific +1 countries** (Jamaica, Bahamas, Guam...). | libphonenumber separates mobile and landline for many of them. Where it doesn't, the block table is used if it has the area code. |
| **New area codes** opened after the table was built. | `unknown`, reason `area_code_not_in_block_data`, until you update. |

## Input edge cases

| Input | Result |
| --- | --- |
| `(907) 202-1234`, `907.202.1234`, `1-907-202-1234`, `+1 907 202 1234` | All the same number. |
| `07911 123456` with `-r GB` | UK mobile. Without `-r` it is read as a US number and comes back `invalid`. If a whole list is invalid, the region is probably wrong. |
| `0044 7911 123456`, `011 44 7911 123456` | Understood from any default region. |
| `447911123456` (plus sign lost) | Accepted when it isn't a valid number in the default region but is a valid international number. The reason gets `assumed_missing_plus`. |
| `907-202-1234 x12`, `ext. 345`, `;ext=9` | The extension is returned separately and not part of `e164`. |
| `12125550123.0` | The `.0` is dropped. |
| `1.9072021234E+10` | Expanded: every digit is still there. |
| `1.21E+10`, `4.47911E+11` | `invalid`, reason `excel_scientific_notation_lost_digits`. Excel rounded the number away. Re-export the column as text. |
| `'+1 907…`, `="+1907…"`, `tel:+1-907…` | Wrappers stripped. |
| Empty cell, `N/A`, `NULL`, `#REF!`, an email address, words | `invalid`, reason `empty` or `not_a_number`. The row is kept. |
| Two numbers in one cell (`555-1234 / 555-5678`) | Not split. Usually `invalid` (`too_long`). |
| Vanity numbers (`1-800-FLOWERS`) | Converted by libphonenumber, then checked. |
| Short codes and emergency numbers (`911`, `311`, 5-digit SMS codes) | `invalid`. They aren't phone numbers in the numbering plan sense. |
| The same number many times | Checked once, every row kept. openline doesn't dedupe your list. |
| CSV with a BOM, UTF-16, Windows-1252, semicolons or tabs | Read. Output is always UTF-8, comma separated. |
| CSV with several phone columns | The one with the most number-like cells is used. Pick another with `-c`. |
| CSV that already has a `phone_type` column | Left alone. openline's columns are named `openline_type` and so on for the ones that clash. |
| Rows with too many or too few cells | Kept. Extra cells are dropped from the output. |
| A carrier name in the data that starts with `=` or `@` | Prefixed with `'` so a spreadsheet can't run it as a formula. |

## Exact mode edge cases

| Case | What happens |
| --- | --- |
| `--exact` with no key | Exits with code 2 and says which variables to set. Nothing is checked. |
| A Twilio key in the environment but no `--exact` | Nothing is sent. The key alone never turns on paid lookups. |
| Twilio is down, the key is wrong, or the account has no credit | The free answer is kept and the reason gets `exact_lookup_failed`. |
| Twilio answers with a type openline has no name for (`personal`, `pager`, `voicemail`) or no type | The free answer is kept, reason gets `exact_lookup_had_no_answer`. |
| Numbers already settled by a country's ranges, toll-free, premium, invalid | Never sent, so you aren't billed for them. |
| Duplicates in a CSV | Looked up once. |
