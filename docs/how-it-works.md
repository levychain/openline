# How it works

openline answers one question: what kind of line is this number? It never calls, texts or pings anything. It reads the digits and looks them up in data that ships with it.

## 1. Clean and parse

The input is cleaned first, because spreadsheets damage phone numbers:

- `12125550123.0` (a number column read as a decimal) loses the `.0`.
- A cell with a currency sign or a decimal amount (`20245611.00`, `2024561111,44`) is refused as `looks_like_a_price`.
- `1.2125550123E+10` is expanded back when every digit is still there.
- `1.21E+10` is refused with `excel_scientific_notation_lost_digits`. Eight digits are gone and filling them with zeros would invent a number.
- Quotes, `tel:` and `="..."` wrappers are stripped.

Then Google's libphonenumber parses it. A number with no country code is read in the default region (US unless you pass `-r`). A country's own international dialling prefix always works (`011` from the US, `00` from Europe, `0011` from Australia). Another country's prefix is accepted in exactly one case: `00…` with a North American default country, where no local number starts with 0. Even then it is marked as a reading (`read_00_as_dialling_prefix`, confidence capped at 0.7). Everywhere else it is left alone: with `-r GB`, `0114…` is Sheffield, and with `-r AU`, `00498…` is more likely a doubled zero than Germany. A full international number with the plus missing (`447400123456`) is a hard case: in a US list it is far more likely a US number with a digit too many. So with a default region openline does not guess. The number is `invalid`, and the reason says what it would be with a plus (`too_long; valid_with_a_plus_as_GB`). If every number in a list carries its country code but no plus, pass `-r none`: then the digits are read as international, the reason gets `assumed_missing_plus`, and confidence is capped at 0.7.

The region must be a two-letter country code (`UK` is accepted for `GB`). Anything else stops with an error instead of quietly marking every number invalid.

Whole words at the start or end of a cell (`cell:`, `(fax)`, `Call`, a name) are dropped. Label words go quietly; any other word adds `words_removed` to the reason. Words in the middle are never dropped, so digits on either side of a word are never joined into a number: `61980 Mon 55388` is `invalid`.

Letters are read as keypad digits only for vanity numbers (`1-800-FLOWERS`, `1 800 555 HELP`): the result must be toll-free or premium whatever the letters spell, and the reason gets `letters_read_as_digits`. Letters anywhere else make the cell `invalid` (`letters_in_number`).

If a cell holds several numbers (`a / b`, `a, b`, one per line), the first is checked and the reason gets `first_of_several_numbers_in_cell`. `0221/9876543` is one number: a slash only separates numbers when it has a space on each side.

Last, one check guards all of the above: the digits of the number openline is about to report (and of its extension) must be the digits written in the cell, in order. If reading the cell changed, added or dropped a digit, the answer is `invalid`. Vanity numbers are the only exception. And if a cell trips an error, that one cell is `invalid` (`could_not_read`); the run goes on.

Anything that doesn't fit a numbering plan is `invalid` with a reason: `too_short`, `too_long`, `invalid_country_code`, `not_in_numbering_plan`, `not_a_number`, `empty`.

## 2. Most of the world: the range decides

Most countries put mobiles and landlines in different number ranges. In the UK `07…` is mobile and `01…`/`02…` are landlines. libphonenumber carries those ranges for every country, kept up to date by Google from regulators' numbering plans. openline maps its answer:

| libphonenumber | openline |
| --- | --- |
| mobile | `mobile` |
| fixed line | `landline` |
| VoIP | `voip` |
| toll free | `toll_free` |
| premium rate, shared cost | `premium` |
| personal number, pager, company number (UAN), voicemail | `unknown`, with the range named in `reason` |
| fixed line or mobile (the country mixes them) | `unknown`, reason `country_mixes_mobile_and_landline_ranges` |

`source` is `libphonenumber` and `confidence` is 0.95. In these countries a number generally can't be moved between a mobile range and a landline range, so the range is a sound basis. `carrier` is the mobile network the range was issued to, where libphonenumber knows it. People do switch networks and keep their number, so read it as "original carrier".

## 3. US, Canada and the +1 Caribbean: the block decides

In the North American Numbering Plan, mobiles and landlines share area codes. `212-555…` could be either. libphonenumber says "fixed line or mobile" for all of them.

What is public is who each piece of number space was handed to. Numbers are assigned to phone companies by prefix (the first six digits, 10,000 numbers) and, in most places, by thousands block (the first seven digits, 1,000 numbers). The administrators publish who holds what. openline bundles a table of every prefix and block, the company that holds it, and that company's kind:

| the block's holder is | openline says | confidence |
| --- | --- | --- |
| a wireless carrier | `mobile` | 0.85 |
| a mobile carrier filed under a competitive-carrier code (MetroPCS, for one) | `mobile`, reason ends `_by_name` | 0.75 |
| the incumbent local phone company | `landline` | 0.75 |
| a competitive carrier that mostly serves internet phone services (Bandwidth, Onvoy, Telnyx…) | `voip` | 0.7 |
| any other competitive carrier (cable phone, business lines) | `landline` | 0.6 |
| a paging company | `unknown` | 0 |
| a company with no known kind | `unknown` | 0 |
| nobody holds the prefix, the official NANPA / CNAC reports cover that area code, and the table is under 60 days old | `invalid` | 0.85 |
| nobody holds the prefix, but the table is older or the area code isn't in the official reports | `unknown` | 0 |
| the prefix is pooled and this block of 1,000 has no holder in the table | `unknown` | 0 |

The last row is `unknown` and not `invalid` on purpose. Which blocks are empty comes from one unofficial source with no block-level cross-check, and that is too thin to tell someone a number is dead.

`source` is `nanp_block`. Every mobile, landline and VoIP reason starts with `original_assignment_` because that is all it is. No answer from the block table has a confidence above 0.85. Toll-free (800, 888…) and 900 numbers are answered by libphonenumber's ranges, as elsewhere.

### The other +1 countries

Jamaica, the Bahamas, Guam and about twenty other countries and territories share +1. For most of them libphonenumber does separate mobile from landline ranges, so openline uses that, but they are still part of the North American plan and nothing here can see ported numbers there either. Those answers get confidence 0.8 and a reason ending `_range_nanp`. Where libphonenumber can't separate them, the block table is used if it has the area code.

### What "original assignment" misses

Since 2003 people in the US can keep their number when they change provider, including from a landline to a mobile and back. The table can't see that. A number in a block first given to Verizon's landline company may ring an iPhone today. Canada has the same rule.

A real example, from the one live test of exact mode (2026-12-04). The White House switchboard, 202-456-1111, sits in a block first assigned to Verizon's Washington landline company, so the free answer is `landline`, confidence 0.75. Twilio's live lookup says it is now an internet-phone line with a different carrier. Both answers are correct for what they measure. The free one tells you where the number started; only the live one tells you where it is today.

The confidence values are how we rank the evidence, not measured accuracy. Nobody publishes a free list of ported numbers, so nobody can measure this for free, and openline doesn't pretend to. If the difference matters for a particular list, use exact mode.

## 4. Exact mode (optional, your key)

With `--exact` and your own Twilio credentials in the environment, openline asks Twilio Lookup's Line Type Intelligence about the numbers the free data can't settle: US/Canada numbers and `unknown` ones. That lookup follows ported numbers. The result replaces the free answer, with `source` = `user_lookup`. Numbers a country's ranges already answer are not sent. If Twilio fails or has no answer, the free answer stays.

Nothing in openline has a key built in, and there is no openline server. Either the answer comes from your machine, or from your Twilio account.

## What `valid` means

`valid` is true when the number fits its country's numbering plan. It is false for US/Canada numbers in a prefix that the official reports show no carrier holds (`prefix_not_assigned`). Where openline can't tell whether a block is in use, the number stays `valid` with type `unknown`. Valid does not mean the line is connected. Finding that out takes a call, a text or a paid lookup.
