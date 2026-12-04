<img width="100%" alt="openline: mobile or landline? Let your agent check" src="https://raw.githubusercontent.com/levychain/openline/main/assets/hero.png" />

# openline

A free, open-source phone checker your agent can run. Find out which numbers on a list are mobiles, which are landlines and which can't exist, before you text or call, without paying per number. Think Twilio Lookup or a line-type API, minus the bill for most of the work.

I'm building more free tools for agents in public. Follow along:

[Follow @levychain on X](https://x.com/levychain) · [Subscribe to the newsletter](https://substack.com/@levychain)

## Install

```bash
npx skills@latest add levychain/openline
```

Or, in Claude Code, install it as a plugin. That also adds the MCP server:

```
/plugin marketplace add levychain/openline
/plugin install openline@levychain
```

Then just ask: *"Split leads.csv into mobiles and landlines."*

Using Cursor, Codex, Windsurf or Claude Desktop? Add the [MCP server](https://github.com/levychain/openline/blob/main/docs/mcp.md) with one config block. Prefer the terminal? `curl -fsSL https://raw.githubusercontent.com/levychain/openline/main/install.sh | sh`, then `openline check "+1 202 456 1111"` ([CLI docs](https://github.com/levychain/openline/blob/main/docs/cli.md)).

## What you get, and how far to trust it

openline runs on your machine. In free mode no number ever leaves it.

| | What it uses | How good the answer is |
| --- | --- | --- |
| **Free and reliable: most of the world** | Google's libphonenumber. Outside the US and Canada, most countries give mobiles and landlines their own number ranges | As good as the country's numbering plan. `+44 7400…` is a UK mobile, full stop |
| **Free and approximate: US, Canada and the other +1 countries** | A bundled table of every block of 1,000 numbers, the company it was first assigned to, and whether that company is a mobile carrier, a phone company or an internet-phone wholesaler. (For Caribbean and Pacific +1 countries, libphonenumber's ranges, treated with the same caution) | The **original** line type. A number that was ported later (a landline moved to a mobile, a mobile moved to an app) still shows its old type. openline can't see that, and says so on every answer |
| **Exact, with your own key** | Twilio Lookup, called with your `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`, only when you pass `--exact` | Live and port-aware. Twilio bills you per lookup. This is the only mode that sends numbers anywhere. Run against a live Twilio account once, on 2026-12-04, with two public switchboard numbers; otherwise tested against a stand-in |

Every result is one of seven:

| | |
| --- | --- |
| `mobile` | A cell phone number |
| `landline` | A fixed line, including cable-company home phone |
| `voip` | An internet phone service: app numbers, softphones, many business systems |
| `toll_free` | 800-style numbers |
| `premium` | Numbers that charge the caller |
| `unknown` | The data can't say. Never a guess |
| `invalid` | Not usable as written: wrong length, not a number, damaged by a spreadsheet, or a US/Canada prefix no carrier holds |

Each one comes with `e164`, `country`, `carrier` (the original one, where known), `source`, a `confidence` between 0 and 1, and a `reason`. In free mode, a mobile, landline or VoIP answer for a +1 number never gets a confidence above 0.85. The confidence numbers are stated priors, not measurements.

```
$ openline check "+44 7400 123456" "(202) 456-1111" "907-201-1234" "212-555-0123"
+447400123456: mobile 0.95 [libphonenumber: mobile_range]  Three
+12024561111: landline 0.75 [nanp_block: original_assignment_incumbent_wireline]  VERIZON WASHINGTON DC, INC.
+19072011234: mobile 0.85 [nanp_block: original_assignment_wireless_carrier]  CELLCO PARTNERSHIP DBA VERIZON WIRELESS
+12125550123: invalid [nanp_block: prefix_not_assigned]
```

(That is the terminal view. When the output is piped, as it is for an agent, `check` prints JSON with every field. The last line depends on the bundled data being under 60 days old; on older data it reads `unknown`.)

For a list:

```bash
openline csv leads.csv
```

That writes `checked.csv` (your rows plus the new columns) and `mobile.csv`, `landline.csv`, `invalid.csv` and `other.csv` into a new folder. Your file isn't touched: openline refuses to run if an output would land on top of it.

## What people use it for

| Job | Fit | Run |
| --- | --- | --- |
| Take landlines out of an SMS list | Best fit: errors are cheap here | `openline csv leads.csv`, send to `mobile.csv` |
| Shrink the bill for a paid, port-aware lookup | Strong: only the uncertain numbers get sent | `openline csv leads.csv --exact-estimate`, then `--exact --exact-for non-mobile` |
| Decide which numbers a dialer may call | Partial: trust `mobile`, don't treat `landline` as cleared without exact mode | See the guide |
| Clean a CRM export: one format, bad numbers out, duplicates marked | Good | `openline csv contacts.csv --region-column Country` |
| Flag VoIP numbers at signup | Limited: one signal among several | `from openline import check` |

The reasoning behind each row, and what openline is not for, is in [use cases](https://github.com/levychain/openline/blob/main/docs/use-cases.md).

## Why use it?

In the US, the rules for calling and texting treat mobiles and landlines differently, and a text sent to a landline goes nowhere. So before a campaign you sort the list. Lookup services charge for every number, and most of what they tell you is public: which carrier a block of numbers was handed to is published by the numbering administrators.

openline bundles that public data and does the sorting offline, at about 15,000 rows a second on a laptop. It reads the whole file into memory, so a list of a few million rows wants a few gigabytes of RAM. What it can't do for free is see ported numbers, so it tells you which answers are firm and which are "originally a landline, probably still is". If you need certainty for the US part of a list, exact mode sends only the numbers the free data can't settle (US and Canada numbers, plus any `unknown`) to Twilio with your own key, so you pay for the uncertain part and nothing else.

The skills teach your agent to keep that line clear: `unknown` is never folded into mobile or landline, and US answers are never reported as confirmed.

openline is not legal advice and it doesn't check consent or do-not-call lists.

## How accurate is it?

Nobody can say for US and Canadian numbers without paying, because nobody publishes which numbers were ported. What can be measured for free is in [evals/report.md](https://github.com/levychain/openline/blob/main/evals/report.md), with the method and every miss listed:

| What was checked | Numbers | Agreement | What that tells you |
| --- | ---: | ---: | --- |
| US / Canada, against the official NANPA and CNAC reports plus a hand-made list of what the large carriers are (32 groups) | 13,071 | 99.5% | The table finds the right **original** holder and kind for big, unambiguous carriers. It covers about 28% of assigned blocks. It says nothing about ported numbers or about smaller competitive carriers |
| Rest of the world, against 21 national numbering plans coded by hand | 1,920 | 95.7% | No number got a wrong type. The 83 misses were random test numbers in sub-ranges that libphonenumber's validity patterns reject, which openline calls `invalid` |

These are agreement rates on original assignment, not real-world accuracy. The report's section "What this eval cannot measure" is the important part.

## Reference

- **[openline](https://github.com/levychain/openline/blob/main/skills/openline/SKILL.md)** (`/openline leads.csv`) sorts a CSV into mobile, landline, invalid and other, and reports what it found without overclaiming.
- **[check-phone-numbers](https://github.com/levychain/openline/blob/main/skills/check-phone-numbers/SKILL.md)** checks one number or a few and explains each answer in plain words.
- **[ask-openline](https://github.com/levychain/openline/blob/main/skills/ask-openline/SKILL.md)** handles setup, questions about accuracy, refreshing the data and exact mode.

## Docs

[Use cases](https://github.com/levychain/openline/blob/main/docs/use-cases.md) · [How it works](https://github.com/levychain/openline/blob/main/docs/how-it-works.md) · [Edge cases and limits](https://github.com/levychain/openline/blob/main/docs/edge-cases.md) · [Data sources](https://github.com/levychain/openline/blob/main/docs/data-sources.md) · [CLI and Python](https://github.com/levychain/openline/blob/main/docs/cli.md) · [MCP server](https://github.com/levychain/openline/blob/main/docs/mcp.md) · [Eval report](https://github.com/levychain/openline/blob/main/evals/report.md) · [Contributing](https://github.com/levychain/openline/blob/main/CONTRIBUTING.md)

MIT licensed. Use it, fork it, ship it.
