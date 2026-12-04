# Edge cases and limits

What openline handles, how, and what it can't do. If something here surprises you, it is a bug in the docs or the code: please open an issue.

## The limits, first

1. **Ported numbers (US, Canada).** The free data shows who a block of numbers was first assigned to. People keep their number when they move from a landline to a mobile, from a mobile to an internet phone app, or between carriers. openline can't see any of that. A "landline" answer means "first issued by a landline company". No free, public list of ported numbers exists, so nobody can fix or even measure this for free. Exact mode (your own Twilio key) is the only way around it.
2. **In service or not.** openline never dials. `valid` means the number fits the numbering plan and isn't in a US/Canada prefix known to be unassigned. The line itself may be disconnected or never handed to a customer.
3. **Who has the number now.** Numbers get reassigned to new people. openline says nothing about the subscriber. (The FCC's Reassigned Numbers Database is a separate, paid service.)
4. **VoIP is a judgement call.** In the US, `voip` means the block belongs to a wholesaler that mostly feeds internet phone services (Bandwidth, Onvoy, Telnyx and others on a hand-kept list in `src/openline/nanp.py`). Some of those numbers ring a mobile-brand phone, and some VoIP numbers sit in blocks held by carriers that aren't on the list.
5. **Countries that mix ranges.** In a few countries libphonenumber can't separate mobile from landline (Mexico and Chile are the big ones), and some other countries have a few mixed ranges. openline answers `unknown` there. The list is in `evals/report.md`.
6. **The data has a date.** The US/Canada table is a snapshot. Carriers get new blocks every week. `openline info` shows its age and `openline update-data` refreshes it.
7. **Confidence is a prior.** The numbers rank the evidence (wireless block 0.85, incumbent 0.75, competitive carrier 0.6). They are not measured probabilities.
8. **Not legal advice.** Line type is one input to calling and texting rules. Consent, do-not-call lists and reassigned numbers are separate.
9. **Exact mode is Twilio only.** Its tests use a stand-in server that copies Twilio's response format. It was run against a live Twilio trial account once, on 2026-12-04, with two numbers, and worked.
10. **Installs follow the main branch.** `install.sh`, the plugin and `update-data` fetch the newest code and data from the repository, with no pinned version or checksum yet. Pin to a release tag if that matters to you.

## How the US/Canada data is collected, and where that gets tricky

The table comes from localcallingguide.com's XML interface (one request per area code, thousands blocks included) and is cross-checked against the official NANPA and CNAC code reports. See [data sources](data-sources.md).

| Case | What happens |
| --- | --- |
| **Pooled prefixes.** One prefix (10,000 numbers) is split into ten blocks of 1,000 that can each belong to a different company. A Verizon Wireless prefix can hold a Level 3 block. | The table stores a holder per block. The seventh digit of the number picks the block. |
| **Blocks nobody holds.** In a pooled prefix some blocks sit unassigned in the pool (about 114,000 of them). | `unknown`, reason `block_not_assigned_unverified`. Which blocks are empty comes from one unofficial source and can't be cross-checked, so openline won't call those numbers dead. |
| **Prefixes nobody holds.** 555-0100 to 555-0199 (reserved for fiction), typos, made-up numbers. | `invalid`, reason `prefix_not_assigned`, confidence 0.85, but only when the official NANPA / CNAC reports cover that area code and the table is under 60 days old. Otherwise `unknown` (`prefix_not_assigned_in_old_data` or `prefix_not_assigned_unverified`), because the prefix may have been handed out since. |
| **Prefixes the official reports list but the main source lacks** (about a hundred). | Added to the table with the official holder, so an assigned prefix is never called unassigned. If the holder's kind isn't known: `unknown`. |
| **Disconnected blocks.** The source marks blocks that were returned. | Dropped at build time. |
| **Blocks assigned but not yet in service.** | Kept. The number is real even if it starts working next month. |
| **Mobile carriers filed as competitive carriers.** MetroPCS holds tens of thousands of blocks under a company code that the public data files as a competitive (wireline) carrier. | A short list of mobile-carrier names overrides the filing: `mobile`, confidence 0.75, reason ends `_by_name`. |
| **Paging companies filed as wireless.** Spok, American Messaging and others hold thousands of blocks. A pager isn't a phone. | `unknown`, reason `paging_company_block`. |
| **Cable-company home phone** (Comcast IP Phone, Charter, TWC). Delivered over the internet but fixed in a house. | `landline`, confidence 0.6. |
| **Big competitive carriers that do everything** (Level 3, MCImetro, Teleport, Paetec): business lines, wholesale, and numbers for VoIP services. | `landline`, confidence 0.6, reason `original_assignment_competitive_wireline`. This is the weakest answer openline gives. Treat it as "not a mobile block". |
| **Companies under one name for mobile and wireline** (Videotron in Canada, some rural carriers). | Whatever kind the public data files that company code as. Can be wrong for part of their numbers. |
| **Company codes with no kind** ("multiple OCN listing", a few Caribbean carriers). | `unknown`, reason `company_type_unknown`. |
| **Mobile brands that own no blocks** (Mint, Visible, Google Fi and other resellers). | Their customers' numbers sit in the host network's blocks (mobile) or in a wholesaler's blocks (`voip`). |
| **The source and the official reports disagree** on who holds a prefix. | The agreement rate is measured at build time and written into the table header (`openline info`). A test (`tests/test_data.py`) fails if it drops under 97%. |
| **The official block-level report** exists only behind an interactive, CAPTCHA-protected page. | Not used. Block-level holders rest on localcallingguide.com alone. Prefix-level holders are cross-checked. |
| **The source goes away or changes format.** | `update-data` refuses any file that doesn't parse or has under 100,000 prefixes, and keeps the old table. The bundled table keeps working, getting older. |
| **A test rebuild of a few area codes** (`update-data --rebuild --npa 212`). | Refused unless you give `-o FILE` somewhere other than your table. A partial table is never installed. At load time a downloaded table is ignored if it has under 100,000 prefixes or a build date in the future. |
| **Rebuilding twice.** | Downloads are cached for 7 days, so a rebuild months later fetches everything again and doesn't stamp old data with a new date. |
| **The bundled table gets old.** | A monthly job in the repository (`.github/workflows/data.yml`) rebuilds it and pushes it to a branch for review. `openline update-data` fetches whatever the repository's main branch has. If that is still old, `--rebuild` builds a fresh one on your machine. After 60 days without a refresh, "nobody holds this prefix" answers turn from `invalid` to `unknown`; everything else keeps working. |
| **An old downloaded table and a newer bundled one** (after upgrading openline). | The newer of the two is used, by build date. |
| **Area codes that are not geographic.** 800/888/877/866/855/844/833 toll-free, 900 premium, 5XX personal numbers. | Answered by libphonenumber's ranges, never by the block table. 5XX gives `unknown` (`personal_number_range`). |
| **Caribbean and Pacific +1 countries** (Jamaica, Bahamas, Guam...). | libphonenumber separates mobile and landline for many of them. Those answers get confidence 0.8, not 0.95, and a reason ending `_range_nanp`: same numbering plan, same blind spot for ported numbers. Where libphonenumber doesn't separate them, the block table is used if it has the area code. |
| **New area codes** opened after the table was built. | `unknown`, reason `area_code_not_in_block_data`, until you update. |

## Input edge cases

| Input | Result |
| --- | --- |
| `(907) 202-1234`, `907.202.1234`, `1-907-202-1234`, `+1 907 202 1234` | All the same number. |
| `07400 123456` with `-r GB` | UK mobile. Without `-r` it is read as a US number and comes back `invalid`. If a whole list is invalid, the region is probably wrong. |
| `011 44 7400 123456` in a US or Canadian list | International: `011` is North America's own dialling prefix. |
| `0044 7400 123456` in a US or Canadian list | Read as international, because no North American number starts with 0. It is still a reading: the reason gets `read_00_as_dialling_prefix` and confidence is capped at 0.7. (A US number with `00` typed in front would be read the same way, which is why it is flagged.) |
| `00…` or `011…` with any other default country | Only that country's own international prefix works (`00` in Europe, `0011` in Australia), handled by libphonenumber. openline adds no other reading: a `00…` there is as likely a doubled zero, and `011` is an area code in the UK, Italy, Japan and Brazil. Write foreign numbers with a `+`. |
| A cell with a currency sign (`$202-456-1111`, `877618408,38 €`) or a decimal amount (`20245611.00`, `2024561111,44`, `848.644.409,32`) | `invalid`, reason `looks_like_a_price`, also with a currency word next to it (`20245611.11 USD`). A dotted phone number like `01.42.68.53.00` is still a phone number. A whole number with dots and no decimals (`2.024.561.111`) is read as digits in any grouping, so it can be a phone number. |
| Argentine mobiles (`11 15-2345-6789` at home, `+54 9 11 2345-6789` abroad) | Both forms give the same number. This is the one place the digits reported differ from the digits written, because Argentina's own dialling rule drops the `15` and adds a `9`. |
| The old Brazilian carrier-code form (`0xx11 98765-4321`) | `invalid` (`letters_in_number`). Write it without the `xx`. |
| Letters glued to the number in any alphabet (`Joe9072021234`, `田中090-1234-5678`) | `invalid`, reason `letters_in_number`. With a space between, the word is dropped and flagged like any other. |
| `447400123456` (plus sign lost, bare digits) | With a default region: `invalid`, reason `too_long; valid_with_a_plus_as_GB`. openline won't guess, because `202-456-11112` (a US typo) would become an Egyptian number by the same logic. With `-r none`: read as international, reason `assumed_missing_plus`, confidence capped at 0.7. Also with `-r none`, `00…` is read as the international prefix, and `011…` too but flagged (`read_011_as_dialling_prefix`, 0.7), since only North America dials that way. |
| A US number with a digit too many or too few | `invalid` (`too_long`, `too_short`). Never reinterpreted as another country. |
| `-r UK`, `-r USA`, `-r zz` | `UK` is read as `GB`. Anything that isn't a two-letter country code (or `none`) stops with exit code 2. |
| `cell: 907-202-1234`, `+1 907 202 1234 (fax)`, `Tel. 907…` | The label is dropped, then the number is checked. |
| `907-202-1234 Joe`, `Order #9072021234`, `Joe Smith 907.202.1234` | Whole words at the start or end are dropped and the reason gets `words_removed`. |
| Words between digit groups (`61980 Mon 55388`, a street address, `(907) 202-1234 then press 3`) | `invalid`. Middle words are never dropped, so separate digit groups are never joined into a number. |
| `907-202-1234 x12`, `ext. 345`, `;ext=9`, `#77` | The extension is returned separately and not part of `e164`. |
| An extension written oddly (`030 123456 ext 1-2`), an `x` in the middle of a number (`0121-2x34-5619`), or a trailing `,44` with no marker | `invalid` (`digits_do_not_match_cell`, `letters_in_number`, `unmarked_extension`). The last check on every answer is that its digits, and its extension's digits, are the digits written in the cell, in order. If they aren't, openline doesn't report a number. |
| `12125550123.0` | The `.0` is dropped. |
| `1.9072021234E+10` | Expanded: every digit is still there. |
| `1.21E+10`, `4.47911E+11`, `1E+30` | `invalid`, reason `excel_scientific_notation_lost_digits`. Excel rounded the number away. Re-export the column as text. |
| A cell that trips a bug in openline or libphonenumber | `invalid`, reason `could_not_read (…)`. One cell can't stop a run. |
| `'+1 907…`, `="+1907…"`, `tel:+1-907…` | Wrappers stripped. |
| Empty cell, `N/A`, `NULL`, `#REF!`, an email address, words | `invalid`, reason `empty` or `not_a_number`. The row is kept. |
| Several numbers in one cell (`907-202-1234 / 907-200-9999`, `a, b`, `a or b`, one per line) | The first one is checked and the reason gets `first_of_several_numbers_in_cell`. The others are not checked: split the column if you need them. A test checks, across 14 countries, that the answer is always the first number or `invalid`, never a third number. |
| `0221/9876543` (German and Austrian area/number style) | One number. A slash only separates two numbers when it has a space on each side. |
| Vanity numbers (`1-800-FLOWERS`, `1 800 555 HELP`, `1-800-TEXT-NOW`) | Letters are read as keypad digits when the result is toll-free or premium whatever the letters spell. The reason gets `letters_read_as_digits`. |
| Letters in any other number (`907-202-CALL`, `202 HOME NOW`, a URL with digits in it) | `invalid`, reason `letters_in_number`. |
| `ext 2024561111`, `x5611` on its own | `invalid`. An extension without a number isn't a number. |
| Short codes and emergency numbers (`911`, `311`, 5-digit SMS codes) | `invalid`. They aren't phone numbers in the numbering plan sense. |
| The same number many times | Checked once, every row kept. openline doesn't dedupe your list. |
| CSV with a BOM, UTF-16, Windows-1252, semicolons or tabs | Read. Output is always UTF-8, comma separated. |
| CSV with several phone columns | The one with the most number-like cells is used. Pick another with `-c`. |
| CSV that already has a `phone_type` column | Left alone. openline's columns are named `openline_type` and so on for the ones that clash. |
| Rows with too many or too few cells | Kept whole. Cells past the last header go into columns named `extra_1`, `extra_2`... Short rows are padded with empty cells. |
| Two columns with the same header name | Both kept, in order. Pick the phone column by position with `-c 2`. |
| A header that sounds like a phone but isn't (`account_number`, `Hotel`), or a phone column with no numbers in it | Not picked. A column is used only if its header names a phone and at least half its cells look like phone numbers. Otherwise openline stops and asks for `-c`. |
| The input file is named `checked.csv` (or `mobile.csv`...) and `-o` points at its own folder | Refused: openline never writes on top of its input, including through a symlink or hard link. |
| The output folder can't be written | Exit code 2 with a message. |
| A cell bigger than a megabyte, or a file that isn't really CSV | Read, or refused with a message. No crash. |
| A very large file | The whole file is read into memory (roughly 1.5 KB per row). 200,000 rows took about 300 MB and 10 seconds. |
| A cell in your file that starts with `=` or `@`, or with `+`/`-` followed by something that isn't a plain number | Written to the new files with a leading `'`, so a spreadsheet won't run it as a formula. Phone numbers like `+1 907…` are left alone. Your original file is not changed. |
| A carrier name in the data that starts with `=` or `@` | Same treatment. |

## Exact mode edge cases

| Case | What happens |
| --- | --- |
| `--exact` with no key | Exits with code 2 and says which variables to set. Nothing is checked. |
| A Twilio key in the environment but no `--exact` | Nothing is sent. The key alone never turns on paid lookups. |
| Twilio is down, the key is wrong, or the account has no credit | The free answer is kept and the reason gets `exact_lookup_failed`. |
| A cell openline had to interpret (`words_removed`, `first_of_several_numbers_in_cell`, `assumed_missing_plus`) | The note stays on the exact-mode answer, and a guessed plus still caps confidence at 0.7: Twilio can tell the line type, not whether the cell was read right. |
| Twilio answers with a type openline has no name for (`personal`, `pager`, `voicemail`) or no type | The free answer is kept, reason gets `exact_lookup_had_no_answer`. |
| Numbers already settled by a country's ranges, toll-free, premium, invalid | Never sent, so you aren't billed for them. |
| The same number several times, even written differently (`907-200-1234`, `(907) 200-1234`) | Sent to Twilio once per run. |
| Twilio fails three times in a row | openline stops calling it for the rest of the run and keeps the free answers (`exact_lookup_skipped_after_failures`), so a dead network doesn't cost 15 seconds a row. |
| Something tries to point the lookup at another server | openline has no setting for that: the Twilio address is fixed in the code. A proxy configured for the whole machine (`HTTPS_PROXY`) still applies, as it does to every program. |
