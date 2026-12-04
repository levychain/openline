# CLI and Python

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/levychain/openline/main/install.sh | sh
openline selftest
```

The installer needs no pip. It uses `uv` if you have it, otherwise a private virtualenv in `~/.openline`, otherwise it fetches `uv`. It only writes to your home folder.

## Commands

```bash
openline check "+1 202 456 1111" "+44 7400 123456"     # one line per number
openline check --json "020 7946 0958" -r GB            # full result; -r = country for numbers with no country code
openline csv leads.csv                                 # writes leads_openline/checked.csv + mobile/landline/invalid/other.csv
openline csv leads.csv -c "Work Phone" -o out/ --json
openline csv contacts.csv --region-column Country      # each row's own country for numbers with no country code
openline csv leads.csv --exact-estimate                # how many numbers --exact would send; sends nothing
pbpaste | openline check -                             # one number per line on stdin
openline info                                          # data version, sources, limits
openline update-data                                   # newest US/Canada table from the openline repository
openline update-data --rebuild                         # rebuild it from the public sources (about 40 minutes)
openline selftest                                      # end-to-end check, offline
openline mcp                                           # MCP server over stdio
```

`check` exits 0 when every number is valid, 1 when any is invalid, 2 on a usage error. On a terminal it prints one line per number. When the output is piped it prints JSON: an object for one number, a list for several.

`-r` takes a two-letter country (`UK` works for `GB`), or `none` when every number carries its country code. An unknown code is an error, not a silent pile of invalid numbers.

`csv` finds the phone column from the header (`phone`, `mobile`, `cell`, `tel`...) and checks that the cells look like phone numbers. If it can't tell, it stops and asks for `-c NAME` or `-c 2` (position). It reads UTF-8, UTF-16 and Windows-1252, and comma, semicolon or tab separated files. It keeps every row and every cell (cells past the last header go into `extra_1`, `extra_2`...) and adds `phone_e164`, `phone_valid`, `phone_country`, `phone_type`, `phone_carrier`, `phone_source`, `phone_confidence`, `phone_reason`, and `phone_duplicate` (`yes` when the same number, however written, appeared in an earlier row). Every row lands in exactly one of the four split files. `other.csv` holds `voip`, `toll_free`, `premium` and `unknown`. It never writes on top of the input file. Cells that a spreadsheet would run as a formula get a leading `'` in the new files.

## Exact mode

```bash
export TWILIO_ACCOUNT_SID=AC...      # your own account
export TWILIO_AUTH_TOKEN=...
openline csv leads.csv --exact
```

Only US/Canada numbers and `unknown` numbers are sent to Twilio Lookup (Line Type Intelligence). Numbers a country's ranges already answer stay offline. To see the size of the bill first, `--exact-estimate` counts the numbers that would be sent and sends nothing (no key needed). `--exact-for non-mobile` skips numbers in wireless-carrier blocks and only confirms landline, VoIP and unknown answers.

Twilio bills your account per lookup. Each number is looked up once per run, however many times or ways it appears. If a lookup fails, the free answer is kept and the reason says `exact_lookup_failed`; after three failures in a row openline stops calling Twilio for that run.

## Python

```python
from openline import check, Checker

r = check("(202) 456-1111")          # default region US
r.type, r.confidence, r.source       # 'landline', 0.75, 'nanp_block'

uk = Checker("GB")
uk.check("07400 123456").to_dict()
```

## Environment

| variable | meaning |
| --- | --- |
| `OPENLINE_REGION` | default country for numbers with no country code (default `US`; `none` for no default) |
| `OPENLINE_DATA_URL` | where `update-data` downloads from |
| `OPENLINE_EXACT=1` | MCP server only: turn on exact mode (also needs the Twilio variables) |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | your own Twilio key, used only with `--exact` / `OPENLINE_EXACT=1` |
