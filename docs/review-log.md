# Review log

Each round, an independent critic (a separate Claude Opus agent with no access to the builder's reasoning, told to find what is wrong and not to edit anything) reviewed the code, the README and docs claims, and the eval method, and scored six areas out of 10. Pass mark: every score 8 or higher and no open must-fix.

## Round 1 (2026-12-04): FAIL

| area | score |
| --- | ---: |
| code quality | 7 |
| correctness and robustness | 5 |
| honesty of claims | 6 |
| eval method | 5 |
| tests | 7 |
| privacy and safety | 7 |

Must-fix items and what was done:

| # | Finding | Fix |
| --- | --- | --- |
| 1 | `update-data --rebuild --npa 212` installed a one-area-code table over the user's full table | `--npa` now requires `-o FILE`; a partial table is never installed. Test added |
| 2 | `csv` could overwrite its own input (`openline csv checked.csv -o .`) | Refuses when any output path is the input (symlinks resolved). Tests added |
| 3 | Duplicate header names made one column overwrite another | CSV is read as lists, not dictionaries. Columns can be picked by position. Test added |
| 4 | Cells past the last header were dropped | Kept under `extra_1`, `extra_2`... Test added |
| 5 | Phone column picked from the header alone (`account_number`, `Hotel`) | A column needs a phone-like header and at least half its cells looking like phone numbers. Otherwise openline stops and asks. Tests added |
| 6 | README said US/Canada confidence never exceeds 0.85; `invalid` was 0.9 | Unassigned-prefix confidence is now 0.85, the claim is worded exactly, and a test checks every block-table answer and every +1 region |
| 7 | README said all mobile/landline F1 were 0.97 or higher; one recall was 0.962 | Sentence removed. The README table now quotes the report's figures with what they mean |
| 8 | Caribbean and Pacific +1 numbers got 0.95 "range" confidence | Capped at 0.8 with a `_range_nanp` reason; docs and skills say so |
| 9 | Eval headline read as accuracy; most of the number space was unscored | Headline renamed to "agreement on original assignment"; new table shows the share of assigned blocks behind each answer and how much the eval scores (28%); README no longer says "accuracy" |
| 10 | Empty thousands blocks returned `invalid` at 0.9 on unverified evidence | Now `unknown` (`block_not_assigned_unverified`). `invalid` is kept only for unassigned prefixes in area codes the official reports cover |

Should-fix items addressed: formula injection in passed-through cells; huge cells; labels like "(fax)" read as digits, and a flag when letters are converted; lower confidence when a missing plus was assumed; exact mode now looks each number up once and stops after three failures; the environment variable that could redirect the Twilio key was removed; a newer bundled table now beats an older downloaded one; wording fixes in the docs and report; regulator named for each numbering-plan row.

Left open, and listed in docs/edge-cases.md: installs and data updates follow the main branch with no pinned version or checksum.

## Round 2 (2026-12-04): FAIL

A fresh critic, told not to trust the round-1 fixes. It confirmed all ten.

| area | score |
| --- | ---: |
| code quality | 8 |
| correctness and robustness | 6 |
| honesty of claims | 7 |
| eval method | 8 |
| tests | 7 |
| privacy and safety | 8 |

Must-fix:

| # | Finding | Fix |
| --- | --- | --- |
| 1 | A US number with one digit too many (`202-456-11112`) was read as a foreign number with a missing plus and filed as a landline. About 20% of random US typos did this | With a default country openline no longer guesses: the number is `invalid` and the reason says what it would be with a plus. The guess is only made with `-r none`. Tests include 3,000 random typos |

Should-fix items addressed: unknown region codes are refused (`UK` maps to `GB`); piped `check` output is always JSON; a monthly workflow rebuilds the data to a branch for review; the paging and MetroPCS eval rows are marked circular and the headline shows the score without them; "upper bound" reworded; the definition of `valid` corrected; Caribbean answers described correctly in the skill; confidence claims limited to free mode; a downloaded table far smaller than a full one is ignored, and `--npa` can't write to the table path; names and several numbers in a cell are handled and flagged; `-2+3` is escaped; the README says the file is read into memory.

Left open: no checksum on installs and data downloads (listed in docs/edge-cases.md). The monthly data workflow has not been run yet.
