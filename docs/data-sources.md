# Data sources

Everything openline knows comes from public data that ships inside the package. Nothing is fetched while checking numbers.

## Rest of the world: libphonenumber

Google's [libphonenumber](https://github.com/google/libphonenumber), through the Python port [`phonenumbers`](https://github.com/daviddrysdale/python-phonenumbers) (Apache 2.0). It carries each country's number ranges by type and, for mobile ranges, the network the range was issued to. It is a normal dependency, so upgrading the `phonenumbers` package refreshes it.

## US, Canada and +1 Caribbean: the block table

File: `src/openline/data/nanp_blocks.txt.gz` (about 1.8 MB). Built 2026-12-04 by `src/openline/build_data.py`, on a GitHub runner, by the monthly workflow. The figures below are for that build; `openline info` prints them for whatever table you have.

| | |
| --- | --- |
| Prefixes (NPA-NXX) | 232,525 across 446 area codes |
| Of those, pooled (a holder per thousands block) | 127,555 |
| Companies | 3,226 |
| Blocks in pooled prefixes with no holder | 113,709 |

### Where it comes from

1. **[localcallingguide.com](https://localcallingguide.com/xmlquery.php)**, XML query interface, `xmlprefix.php?npa=<area code>&blocks=1`, one request per area code. A long-running public reference for North American numbering, offered for automated lookups. It gives, for every prefix and thousands block: the holder's company code (OCN), the company name, and the company's kind: `I` incumbent local phone company, `C` competitive carrier, `W` wireless. This is the main source and the only free one found with block-level holders and company kinds.
2. **[NANPA](https://www.nanpa.com/reports/co-code-reports)**, the North American Numbering Plan Administrator: "Central Office Code Assignments, utilized, all states" (`CoCodeAssignment_Utilized_AllStates_Public.zip`, file updated 12/04/2026). Official. One holder per US prefix.
3. **[CNAC](https://www.cnac.ca/co_codes/co_code_status.htm)**, the Canadian Numbering Administrator: "CO Code Status" (`COCodeStatus_ALL.zip`, file dated 2026-12-03). Official. One holder per Canadian prefix.

Sources 2 and 3 are used two ways. They cross-check source 1, and any officially assigned prefix that source 1 lacks is added with the official holder, so an assigned prefix is never called "not assigned".

### How well the sources agree

Measured at build time and written into the file header (`openline info` prints it):

| Check | Result |
| --- | --- |
| US prefixes marked assigned by NANPA: is the official holder one of our holders for that prefix? | 198,974 compared, **99.95%** yes |
| Canadian prefixes in service per CNAC: same question | 28,636 compared, **99.92%** yes |
| Officially assigned prefixes missing from the main source, added from the official files | 121 (98 US, 23 Canada) |
| NANPA's pooled / not-pooled flag against ours | Identical: all 55,992 prefixes NANPA marks "not pooled" have a single holder in our table, and blocks with no holder appear only in prefixes NANPA marks "pooled" |

### What is not official

- **Block-level holders in pooled prefixes.** NANPA publishes these only through an interactive, CAPTCHA-protected page, so they rest on localcallingguide.com alone. The prefix-level cross-check above is the evidence that the source is careful, but it is not a block-level check. This is why a block with no holder gives `unknown` and never `invalid`.
- **Area codes outside the official reports.** The header lists the area codes the NANPA and CNAC reports cover (`official_npas`). Only there does an unassigned prefix give `invalid`.
- **Company kinds (I / C / W).** These come from localcallingguide.com. The official reports name the company and nothing more. `evals/report.md` checks the kinds for the large, well-known companies.
- **The VoIP, mobile-by-name and pager lists** in `src/openline/nanp.py` are kept by hand.

### Refreshing it

```bash
openline update-data             # the newest table from the openline repository
openline update-data --rebuild   # rebuild from the three sources above
```

A rebuild makes about 460 requests, one at a time with a pause, and takes around 40 minutes. Downloads are cached in `~/.cache/openline/nanp`. Please don't run it more than you need to: the main source is run by volunteers. Any new file is checked (format, at least 100,000 prefixes) before it replaces the old one. The updated table is saved in `~/.config/openline/`. At load time openline uses whichever of the two is newer, the saved one or the bundled one.

The repository rebuilds the bundled table once a month (`.github/workflows/data.yml`) and pushes it to a branch for a person to review and merge.

## What openline does not use

Paid carrier databases (LERG, NPAC, HLR lookups) and scraped lookup sites. If it isn't free and public, it isn't in the free mode.
