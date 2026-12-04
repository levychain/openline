---
name: check-phone-numbers
description: Check whether one or a few phone numbers are mobile, landline or VoIP, for free and offline with openline. Validates the number, formats it as E.164, names the country and the original carrier, and explains how sure the answer is. Use when the user asks "is this a cell phone or a landline", "can I text this number", "is this number valid", or pastes a few phone numbers to check. For whole lists or CSV files use openline.
---

# Checking a few phone numbers

## Run it

Use the `check_number` / `check_numbers` MCP tools if they're connected. Otherwise the command line:

```bash
openline check "+1 202 456 1111" "+44 7400 123456" --json
```

If `openline` isn't installed: `curl -fsSL https://raw.githubusercontent.com/levychain/openline/main/install.sh | sh`.

Numbers without a country code are read as US numbers. Pass `-r GB` (or `default_region` in the MCP tools) for another country. It must be a two-letter country code.

## Read the answer

`type` is one of:

| type | meaning |
| --- | --- |
| `mobile` | A cell phone number |
| `landline` | A fixed line |
| `voip` | An internet phone service (app numbers, softphones, many business phone systems) |
| `toll_free` | 800-style numbers |
| `premium` | Numbers that charge the caller (900, shared-cost) |
| `unknown` | The data can't say. Not a guess either way |
| `invalid` | Not usable as written: bad length, not a number, damaged by a spreadsheet, or a US/Canada prefix no carrier holds |

`source` tells you how far to trust it:

- **`libphonenumber`**: outside the US and Canada, countries give mobile and landline their own number ranges. The answer is as reliable as the numbering plan itself. `confidence` is 0.95 for mobile, landline and VoIP, and 0.99 for toll-free and premium.
- **`nanp_block`**: the US and Canada share area codes between mobile and landline, so openline looks up which company the number's block of 1,000 was first given to. That is the *original* line type. For mobile, landline and VoIP answers `confidence` is 0.6 to 0.85 and never higher, because people port numbers: a landline number can now ring a mobile, and a mobile number can now belong to an app.
- **`libphonenumber` with a reason ending `_range_nanp`**: a Caribbean or Pacific +1 country (Jamaica, Bahamas, Guam...). Confidence 0.8. Same caution as a US answer.
- **`user_lookup`**: a live lookup with the user's own Twilio key. Only when they asked for exact mode.

The confidence numbers are stated priors, not measured accuracy.

## How to say it

- UK, Germany, Australia and most other countries: say it plainly. "+44 7400 123456 is a UK mobile (Three)." The carrier is the one the range was issued to; the person may have switched.
- US and Canada: always name the limit. "202-456-1111 was first assigned to a Verizon landline block, so it's most likely a landline. If it was ported to a mobile since, this free data can't see it."
- `unknown`: say why, from `reason`, and don't pick a side. A few countries (Mexico, for one) no longer separate mobile and landline ranges at all.
- `invalid`: give the reason in plain words ("too short", "no carrier holds the 555-01 prefix", "Excel rounded the digits away").
- If `reason` contains `letters_read_as_digits`, `words_removed`, `first_of_several_numbers_in_cell`, `assumed_missing_plus` `read_00_as_dialling_prefix` or `read_011_as_dialling_prefix`, tell the user: openline had to interpret the input, and it may have read it wrong.
- If `reason` contains `valid_with_a_plus_as_XX`, the digits don't work in the default country but would be a number in country XX. Ask the user which they meant. Don't assume.
- A valid number is not proof the line is in service. openline never calls or texts.
- Don't give legal advice on whether the user may call or text a number.
