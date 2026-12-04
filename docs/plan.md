# Build, test and eval plan

Written before the code, 2026-12-04. The review log and eval report record what actually happened.

## What openline is

A free phone line-type checker that runs on the user's machine: a Python package with a CLI, an MCP server (stdio) and agent skills. For each number it returns `valid`, `e164`, `country`, `type` (mobile, landline, voip, toll_free, premium, unknown, invalid), `carrier`, `source`, `confidence` and `reason`.

## Where answers come from

| Source | Covers | How sure |
| --- | --- | --- |
| `libphonenumber` | Every country. Outside the US and Canada most countries give mobile and landline their own number ranges, so the range decides the type. | High. It is the range's type, and in most countries a number can't move between mobile and landline ranges. |
| `nanp_block` | US, Canada and the Caribbean countries that share +1. Mobile and landline share area codes, so we bundle a table of every prefix and thousands block (NPA-NXX-X), the company it was assigned to, and whether that company is a wireless carrier, an incumbent phone company or a competitive carrier. | Medium. It is the *original* assignment. A number ported later (landline to mobile, mobile to VoIP) still shows its original block. Confidence is always below 1. |
| `user_lookup` | Any number, live, port-aware. Twilio Lookup with the user's own `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN`. Off unless the user passes `--exact`. | High. The only mode where a number leaves the machine. |

Rules: never guess. A prefix nobody holds, a company of unknown type, or a country that mixes ranges gives `unknown` with a reason. Confidence numbers are stated priors, not measurements, and the README says so.

## Data

- `src/openline/build_data.py` downloads the block table from localcallingguide.com's XML query interface (long-standing, public, built for automated lookups) and cross-checks the code holder of every prefix against the official NANPA (US) and CNAC (Canada) public reports. The agreement rates go into the data file header and `docs/data-sources.md`.
- The table ships inside the package as `data/nanp_blocks.txt.gz`. `openline update-data` fetches the newest copy from the repo; `openline update-data --rebuild` rebuilds it from the sources.

## Tests

1. **Unit tests (pytest)**: parsing and normalisation, each classifier branch, the block-table loader, CSV in and out, CLI exit codes, MCP tool schemas and a real stdio session, the Twilio adapter against a fake HTTP server, `update-data` against a local file.
2. **Parametrised tests**: many countries; national and international formats; spaces, dashes, dots, parentheses; extensions; leading `00` and `011`; no country code with a default region; garbage, empty cells, Excel scientific notation and `.0` floats; one case per `type` value.
3. **Data tests**: the bundled table loads, has every US state and Canadian province, and a set of known prefixes resolve to the documented company type.

## Eval

`evals/build_dataset.py` builds a labelled set from public sources only (no private numbers):

- libphonenumber's own example numbers for every country and type (international group). This checks our mapping and plumbing, not libphonenumber itself, and the report says that.
- Published switchboard numbers of public institutions and businesses (landline, toll-free), each with a source URL.
- For US and Canada mobile vs landline: numbers synthesised inside blocks whose assignment is in the official NANPA / CNAC reports, labelled with a company-type list that is curated by hand in the eval and independent of the type column our table uses.
- Reserved and fictional ranges (555-01XX, unassigned area codes) labelled invalid/unknown.

`evals/run_eval.py` writes `evals/report.md`: precision, recall and F1 per class, for NANP and for the rest of the world, coverage (share not `unknown`), a confusion matrix, and a section on what the eval cannot measure. Ported numbers are the main gap: no free ground truth exists, so the eval measures "original assignment" accuracy only.

## Review

An independent critic subagent with no access to this reasoning reviews the code, the README's claims and the eval method, and scores each out of 10. Pass mark: every score 8 or above and no open "must fix". Each round goes in `docs/review-log.md`.

## CI

- `test`: pytest on Ubuntu, macOS and Windows, Python 3.10 to 3.14.
- `sandbox`: runs `install.sh` from the commit on Ubuntu and macOS (venv install on Windows), then `openline selftest`.

## The exact command

On the maintainer's Mac in a clean shell (`env -i`): the README's install line, then `openline selftest`, then a sample `openline csv` run. Only then is it called done.
