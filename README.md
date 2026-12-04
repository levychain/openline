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
| **Free and reliable: most of the world** | Google's libphonenumber. Outside the US and Canada, most countries give mobiles and landlines their own number ranges | As good as the country's numbering plan. `+44 7911…` is a UK mobile, full stop |
| **Free and approximate: US, Canada, +1 Caribbean** | A bundled table of every block of 1,000 numbers, the company it was first assigned to, and whether that company is a mobile carrier, a phone company or an internet-phone wholesaler | The **original** line type. A number that was ported later (a landline moved to a mobile, a mobile moved to an app) still shows its old type. openline can't see that, and says so on every answer |
| **Exact, with your own key** | Twilio Lookup, called with your `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`, only when you pass `--exact` | Live and port-aware. Twilio bills you per lookup. This is the only mode that sends numbers anywhere |

Every result is one of seven:

| | |
| --- | --- |
| `mobile` | A cell phone number |
| `landline` | A fixed line, including cable-company home phone |
| `voip` | An internet phone service: app numbers, softphones, many business systems |
| `toll_free` | 800-style numbers |
| `premium` | Numbers that charge the caller |
| `unknown` | The data can't say. Never a guess |
| `invalid` | Can't exist: wrong length, not a number, or a prefix no carrier holds |

Each one comes with `e164`, `country`, `carrier` (the original one, where known), `source`, a `confidence` between 0 and 1, and a `reason`. US and Canada answers never get a confidence above 0.85. The confidence numbers are stated priors, not measurements.

```
$ openline check "+44 7911 123456" "(202) 456-1111" "212-555-0123"
+447911123456: mobile 0.95 [libphonenumber: mobile_range]  JT
+12024561111: landline 0.75 [nanp_block: original_assignment_incumbent_wireline]  VERIZON WASHINGTON DC, INC.
+12125550123: invalid [nanp_block: prefix_not_assigned]
```

For a list:

```bash
openline csv leads.csv
```

That writes `checked.csv` (your rows plus the new columns) and `mobile.csv`, `landline.csv`, `invalid.csv` and `other.csv` into a new folder. Your file isn't touched.

## Why use it?

In the US, the rules for calling and texting treat mobiles and landlines differently, and a text sent to a landline goes nowhere. So before a campaign you sort the list. Lookup services charge for every number, and most of what they tell you is public: which carrier a block of numbers was handed to is published by the numbering administrators.

openline bundles that public data and does the sorting offline, in seconds, for any size of list. What it can't do for free is see ported numbers, so it tells you which answers are firm and which are "originally a landline, probably still is". If you need certainty for the US part of a list, exact mode sends only those numbers to Twilio with your own key, so you pay for the uncertain part and nothing else.

The skills teach your agent to keep that line clear: `unknown` is never folded into mobile or landline, and US answers are never reported as confirmed.

openline is not legal advice and it doesn't check consent or do-not-call lists.

## How accurate is it?

Measured, with the method and every miss listed, in [evals/report.md](https://github.com/levychain/openline/blob/main/evals/report.md). The short version:

| Group | Numbers tested | Accuracy | What it was tested against |
| --- | ---: | ---: | --- |
| US / Canada | 13,552 | 99.6% | Official NANPA and CNAC assignments. Measures the **original** line type only |
| Rest of the world | 1,924 | 95.7% | National numbering plans. Every miss was a random test number that fell in an unallocated range and came back `invalid` |

Per-class precision, recall and F1 are all 0.97 or higher for mobile and landline in both groups.

Read "What this eval cannot measure" in the report before quoting those numbers. Ported numbers are the gap, and no free dataset can measure it.

## Reference

- **[openline](https://github.com/levychain/openline/blob/main/skills/openline/SKILL.md)** (`/openline leads.csv`) sorts a CSV into mobile, landline, invalid and other, and reports what it found without overclaiming.
- **[check-phone-numbers](https://github.com/levychain/openline/blob/main/skills/check-phone-numbers/SKILL.md)** checks one number or a few and explains each answer in plain words.
- **[ask-openline](https://github.com/levychain/openline/blob/main/skills/ask-openline/SKILL.md)** handles setup, questions about accuracy, refreshing the data and exact mode.

## Docs

[How it works](https://github.com/levychain/openline/blob/main/docs/how-it-works.md) · [Edge cases and limits](https://github.com/levychain/openline/blob/main/docs/edge-cases.md) · [Data sources](https://github.com/levychain/openline/blob/main/docs/data-sources.md) · [CLI and Python](https://github.com/levychain/openline/blob/main/docs/cli.md) · [MCP server](https://github.com/levychain/openline/blob/main/docs/mcp.md) · [Eval report](https://github.com/levychain/openline/blob/main/evals/report.md) · [Contributing](https://github.com/levychain/openline/blob/main/CONTRIBUTING.md)

MIT licensed. Use it, fork it, ship it.
