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

## Round 3 (2026-12-04): FAIL

| area | score |
| --- | ---: |
| code quality | 8 |
| correctness and robustness | 6 |
| honesty of claims | 8 |
| eval method | 8 |
| tests | 7 |
| privacy and safety | 8 |

Both must-fix items were in the input-cleaning code added in round 2.

| # | Finding | Fix |
| --- | --- | --- |
| 1 | Words between digit groups were dropped and the digits joined into a number (`61980 Mon 55388` became a mobile) | The cleaning code was rewritten around one rule: whole words are dropped only from the two ends of a cell, never the middle, and a non-label word adds `words_removed`. Letters are read as digits only for vanity numbers that are toll-free or premium whatever the letters spell. Fuzz tests added (word-and-digit mixes, street addresses) |
| 2 | With `-r GB` or `-r JP`, a local `011…` number with a typo was read as "011 + another country" at 0.95 | A foreign dialling prefix is only tried when the default country's own numbers can't start with those digits. Fuzz tests for GB, JP and IT |

Should-fix items addressed: vanity numbers containing label words or spaces; several numbers separated by a newline or tab; `--npa` with no area codes; download cache now expires after 7 days; README wording on what exact mode sends and on why the world misses happen; the "not possible to redirect" claim softened; the CI step renamed to what it does and the eval script now rejects unknown arguments; a downloaded table is checked by prefix count and date, not file size alone; unwritable output folder and hard-linked input; the MCP server no longer echoes huge inputs; extension-only cells; names with apostrophes.

## Round 4 (2026-12-04): FAIL

| area | score |
| --- | ---: |
| code quality | 8 |
| correctness and robustness | 7 |
| honesty of claims | 8 |
| eval method | 8 |
| tests | 8 |
| privacy and safety | 9 |

Both round-3 must-fix items were confirmed fixed. Fuzzing across eight default countries found no input with words in it that came back valid without a flag.

| # | Finding | Fix |
| --- | --- | --- |
| 1 | In countries whose own international prefix isn't `00` (Australia, Nigeria, Taiwan, Thailand), a local number typed with a doubled leading zero was read as "00 + another country" | Another country's dialling prefix is now only accepted where local numbers can't start with that digit at all (North America), or when there is no default country. A test mistypes example numbers for every region libphonenumber knows and checks that openline never lands in a different country than libphonenumber's own plain reading |

Should-fix items addressed: exact mode keeps the notes about how a cell was read, and the guessed-plus cap; the speed claim now says about 15,000 rows a second; `.00` and currency signs are treated as prices; the "valid with a plus" hint is only given for bare digits; wording mismatches (32 carrier groups, what exact mode sends); the miss table shows one example per company; the table loader no longer juggles its lock.

## Round 5 (2026-12-04): FAIL

| area | score |
| --- | ---: |
| code quality | 8 |
| correctness and robustness | 6 |
| honesty of claims | 7 |
| eval method | 8 |
| tests | 7 |
| privacy and safety | 9 |

The round-4 must-fix was confirmed. About 60,000 fuzzed non-phone inputs produced no number in another country and no unflagged valid answer with words in it.

| # | Finding | Fix |
| --- | --- | --- |
| 1 | A German or Austrian cell with two `area/number` entries was cut at the slash and returned the subscriber part as a number in another town (24% of such cells) | A slash separates numbers only with a space on each side, and the piece returned must start where the cell's digits start. A property test over 14 countries checks the answer is always the first number or `invalid` |

Should-fix items addressed: decimal amounts (`20245611.00`, `2024561111,44`) are now refused as prices, as the docs said; another country's dialling prefix is read only for `00` in North America, where it is flagged and capped at 0.7, and nowhere else (it had been allowed in 119 countries, against the docs); letters in any alphabet glued to a number are no longer dropped silently; `csv` no longer leaves an empty file behind when it stops early.

Pattern across rounds 2 to 5: every must-fix was a case of reading a messy cell too generously. The rules now in force are: never join digits across a word, never cut a number at a slash, never read a foreign prefix or missing plus without a flag and a confidence cap, and return `invalid` when in doubt.

## Round 6 (2026-12-04): FAIL

| area | score |
| --- | ---: |
| code quality | 8 |
| correctness and robustness | 6 |
| honesty of claims | 8 |
| eval method | 8 |
| tests | 7 |
| privacy and safety | 9 |

The round-5 must-fix was confirmed. Across about 145,000 fuzzed cells in 22 default countries the critic measured zero answers in the wrong country without a flag, and zero unflagged answers with words in the cell, apart from the extension defect below.

| # | Finding | Fix |
| --- | --- | --- |
| 1 | A scientific-notation cell of 28 digits or more (`1E+30`) raised an error and stopped the whole CSV or MCP batch | Oversized values are refused before the conversion, and `check` now turns any unexpected error on a cell into `invalid` (`could_not_read`) so one cell can't stop a run |
| 2 | An extension that libphonenumber didn't read as one was joined into the number: `030 123456 ext 1-2` became `+493012345639812`, with `ext` turned into 398 | A final guard on every answer: its digits and its extension's digits must be the digits written in the cell, in order, and an extension must have a marker (and a marker must yield an extension). Tested for every region libphonenumber knows; 10,992 correctly written numbers in all formats still pass |

Should-fix items addressed: amounts with thousands separators are prices (dotted French phone numbers are not); `011` with no default country is flagged; malformed pooled rows in a table are ignored; a missing comma in the agent-facing text; timing figure corrected.

## Round 7 (2026-12-04): PASS

| area | score |
| --- | ---: |
| code quality | 8 |
| correctness and robustness | 8 |
| honesty of claims | 8 |
| eval method | 8 |
| tests | 8 |
| privacy and safety | 9 |

No must-fix. Both round-6 items were confirmed fixed. The critic fuzzed about 312,000 cells of 13 kinds across 23 default countries and no default, plus 150,000 random strings, and measured: 0 answers in a different country than libphonenumber's plain reading without a flag; 0 answers whose digits weren't in the cell; 0 unflagged answers with words in the cell; 0 crashes. Of 37,280 correctly written numbers in many formats, the only rejections were documented ones.

Should-fix items it listed, fixed after the pass and so not re-reviewed: prices with a currency word next to them; two common Argentine mobile forms that the digits-match guard rejected; `check` now returns `could_not_read` for any cell that can't even be turned into text; negative scientific notation; `read_011_as_dialling_prefix` added to the flag lists agents read. Documented and left: the old Brazilian `0xx11` form is rejected, and a dotted whole number can be read as a phone number.

Not covered by any round: a live Twilio call, a real `update-data` download, the monthly data workflow, and Windows and Linux for the changes after round 4 (GitHub stopped running CI on the private repository when its free minutes ran out).

## After the reviews (2026-12-04)

- The repository was made public. CI is green on Ubuntu, macOS and Windows, Python 3.10 to 3.14.
- Added for the use cases in docs/use-cases.md, with tests but no critic review: `--exact-estimate`, `--exact-for non-mobile`, `--region-column`, the `phone_duplicate` column, `check -` on stdin.
- The monthly data workflow was run once. It rebuilt the table, passed the tests and eval floors, and pushed a branch. It could not open a pull request (a repository setting), so it now falls back to opening an issue; that step was tested by itself.
- Exact mode was run once against a live Twilio trial account with two public switchboard numbers. Both lookups returned and were mapped correctly. One of them (the White House switchboard) came back as VoIP where the free data says landline: a live case of the ported-number limit this project keeps pointing at.
- `npx skills add levychain/openline` and the plugin's MCP server command were run from the public repository and work.
