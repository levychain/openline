---
name: openline
description: Split a phone list (CSV from a CRM, HubSpot, GoHighLevel, Salesforce, a dialer, an SMS tool or a spreadsheet) into mobile numbers, landlines and invalid numbers, for free and on the user's own machine, with openline. Finds the phone column, normalises every number to E.164, adds line type, carrier, confidence and reason columns, and writes mobile.csv, landline.csv, invalid.csv and other.csv. Use when the user wants to know which numbers are cell phones before texting or calling a list, scrub landlines out of an SMS list, clean or validate phone numbers, or avoid paying a lookup service per number. For a handful of numbers use check-phone-numbers.
---

# Sorting a phone list by line type

## Initial Response

When this skill is first invoked without a file, respond only with:

> Point me at your list (a CSV or a folder of them) and tell me the country the numbers are from if they don't start with a plus. I'll hand back the mobiles, the landlines and the bad numbers as separate files. Nothing is called or texted, and the numbers stay on your machine.

Do not provide any other information until the user gives you files.

## Hard rules

1. **Never modify or delete the user's original files.** openline writes new files into a new folder.
2. **Never drop a row silently.** Every input row ends up in exactly one of `mobile.csv`, `landline.csv`, `invalid.csv` or `other.csv`.
3. **`unknown` is not landline and not mobile.** It lands in `other.csv`. Never fold it into either list and never delete it. Tell the user how many there are and why (`phone_reason`).
4. **US and Canada answers are the original assignment, not a live lookup.** Say so in the report, every time, in one sentence. Never call a US or Canadian number "confirmed mobile" or "definitely a landline".
5. **Don't print the list in chat.** Report counts and at most 5 sample rows.
6. **No legal advice.** If the user asks whether they may text or call the list (TCPA, consent, do-not-call), say that openline only sorts numbers by type and that consent and do-not-call rules are separate and theirs to check.

## Workflow

### 1. Inspect

For each file: row count and the phone column (`phone`, `mobile`, `cell`, `tel`, `Phone Number`...). If there are several phone columns, ask which one, or run once per column with `-c`.

Look at 20 values. If most have no `+` and no country code, ask which country the list is from. US is the default.

### 2. Run

If `openline` isn't installed, run `curl -fsSL https://raw.githubusercontent.com/levychain/openline/main/install.sh | sh` first.

```bash
openline csv leads.csv --json
```

Add `-r GB` (or another two-letter country) for a list of national-format numbers from outside the US. If every number carries its country code but the plus signs are missing (`447400123456`), use `-r none`. Add `-c "Column Name"` if the phone column wasn't found. If the list has a column of two-letter country codes and numbers in local format, add `--region-column "Country"` so each row is read in its own country. The output folder is `<file name>_openline/` next to the input.

It is fast (about 15,000 rows a second) and offline, so there's no need to sample first or run in the background.

### 3. Read the result

The output folder has:

- **`checked.csv`**: every row, every original column, plus `phone_e164`, `phone_valid`, `phone_country`, `phone_type`, `phone_carrier`, `phone_source`, `phone_confidence`, `phone_reason`
- **`mobile.csv`**, **`landline.csv`**, **`invalid.csv`**: the same rows, split by `phone_type`
- **`other.csv`**: `voip`, `toll_free`, `premium` and `unknown`

How to read `phone_source`:

| source | meaning |
| --- | --- |
| `libphonenumber` | The country gives mobile and landline separate ranges. The type is as good as the country's numbering plan. Exception: a reason ending `_range_nanp` is a Caribbean or Pacific +1 country (Jamaica, Bahamas, Guam...), confidence 0.8, and needs the same caution as a US answer. |
| `nanp_block` | US or Canada. The type is who the number's block of 1,000 was first assigned to. A number ported since then keeps its old type here. |
| `user_lookup` | A live answer from Twilio, paid for with the user's own key (only with `--exact`). |

`invalid` means the number isn't usable as written: wrong length, not a number, damaged by a spreadsheet, or a US/Canada prefix no carrier holds. openline never dials, so a valid number may still be disconnected. Tell the user to look through `invalid.csv` before deleting anything: a wrong `-r` country makes good numbers look invalid.

If openline stops with "Couldn't tell which column holds the phone numbers", show the user the headers and ask, then pass `-c "Name"` (or `-c 2` for the second column).

### 4. Report

> **Checked 12,480 rows from `Phone`**
> 📱 8,112 mobile · ☎️ 2,904 landline · 🚫 611 invalid · 853 other (402 VoIP, 77 toll-free, 374 unknown)
>
> 11,020 of these are US or Canadian numbers. For those, the type is who the number was first assigned to. People move landline numbers to mobiles and mobile numbers to internet phone apps, and this free data can't see that.
>
> Files are in `leads_openline/`.

Then offer one next step, whichever fits:

- If the user needs certainty for US or Canada (for example before calling with a dialer): exact mode uses their own Twilio key and costs them Twilio's per-lookup price. Run `openline csv <file> --exact-estimate` first: it sends nothing, needs no key, and says how many numbers would be looked up. Tell the user that count before anything is spent. See the `ask-openline` skill. Never turn exact mode on without the user asking for it.
- If the user plans to call (not text) US numbers under rules that treat mobiles differently: say plainly that `landline.csv` is not a cleared list, because a landline number ported to a mobile still looks like a landline in free data. `mobile.csv` can be trusted as mobile; landlines need exact mode.
- If `duplicate_rows` in the summary isn't zero: mention it. The `phone_duplicate` column marks them; don't remove rows unless asked.
- If many rows are `invalid` with reason `too_short`, `too_long` or `not_in_numbering_plan`: the list probably needs a different `-r` country. A reason like `valid_with_a_plus_as_GB` says which.
- If reasons include `first_of_several_numbers_in_cell`, `words_removed`, `letters_read_as_digits`, `assumed_missing_plus` `read_00_as_dialling_prefix` or `read_011_as_dialling_prefix`: tell the user how many, because openline had to interpret those cells. `letters_in_number` in `invalid.csv` means a cell had text mixed into the digits: worth a look by hand.
