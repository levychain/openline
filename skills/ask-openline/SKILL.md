---
name: ask-openline
description: Answer questions about openline, the free phone line-type checker - installing it, connecting the MCP server to Claude Code, Cursor, Codex or Claude Desktop, what the results and confidence numbers mean, why US and Canadian numbers are approximate, how ported numbers are handled, refreshing the bundled data, and turning on exact mode with the user's own Twilio key. Use when the user asks how openline works, how accurate it is, why a number came back unknown, or how to set it up.
---

# openline: setup and questions

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/levychain/openline/main/install.sh | sh
```

Needs no pip. It installs into the user's home folder only. Then run `openline selftest`: it checks number parsing, the bundled data, CSV handling and the MCP server, offline, in a few seconds.

On Windows: `py -m venv %USERPROFILE%\.openline` then `%USERPROFILE%\.openline\Scripts\pip install "openline[mcp] @ git+https://github.com/levychain/openline"`.

## Connect the MCP server

Claude Code plugin (adds the skills and the server):

```
/plugin marketplace add levychain/openline
/plugin install openline@levychain
```

Any other agent, one config block:

```json
{"mcpServers": {"openline": {"command": "openline", "args": ["mcp"]}}}
```

If `openline` isn't on the PATH, use the full path the installer printed (usually `~/.local/bin/openline`).

## What is free and exact, what is approximate, what needs a key

| | How | Trust |
| --- | --- | --- |
| Most countries outside the US and Canada | Number ranges from Google's libphonenumber | The range's type. Free, offline |
| US, Canada, +1 Caribbean | Bundled table of who each block of 1,000 numbers was first assigned to | The **original** type. Misses ported numbers. Free, offline |
| US/Canada and `unknown` numbers, live | Twilio Lookup with the user's own key (`--exact`). Numbers a country's ranges already settle are not sent | Port-aware. The user pays Twilio |

Nobody can tell from the digits alone whether a US number was ported. A live lookup is the only way, and those cost money. openline will not pretend otherwise.

## Common questions

**Why did a US number come back `unknown`?** Read `reason`. `company_type_unknown`: the block's holder isn't classified in the public data. `paging_company_block`: the block belongs to a pager company. `block_not_assigned_unverified`: the table shows no holder for that block of 1,000, but that part of the data can't be cross-checked, so openline won't call the number dead. `prefix_not_assigned_in_old_data`: no carrier holds the prefix but the table is over 60 days old. Run `openline update-data`.

**Why `invalid` with `prefix_not_assigned`?** No carrier has that prefix (555-01XX film numbers, typos). The number can't ring.

**Why is a Mexican (or other) number `unknown`?** Some countries stopped separating mobile and landline ranges. libphonenumber reports "fixed line or mobile" and openline passes that on as `unknown` instead of guessing.

**How old is the data?** `openline info`. Refresh with `openline update-data` (downloads the table from the openline repository, which is rebuilt monthly). If `openline info` still shows an old date after that, `openline update-data --rebuild` rebuilds it from the public sources on the user's machine (about 40 minutes; be polite and don't run it often).

**How accurate is it?** Point to `evals/report.md` in the repository. It measures agreement with public ground truth for original assignments. It cannot measure ported numbers, and says so.

**Is this TCPA compliance?** No. It sorts numbers by type. Consent, do-not-call lists and reassigned-number rules are separate. Don't give legal advice.

## Exact mode (the user's own Twilio key)

Only when the user asks for certainty and accepts the cost. Never turn it on by yourself, and never ask the user to paste a key into chat.

1. The user creates a Twilio account and sets two environment variables in their own shell: `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`.
2. Run with `--exact`:

```bash
openline csv leads.csv --exact
```

Before spending anything, show the user the count: `openline csv leads.csv --exact-estimate` sends nothing and needs no key. To spend less, `--exact-for non-mobile` skips numbers in wireless-carrier blocks (moving a mobile number to a landline is unusual, though openline has no data to put a figure on it) and confirms only the landline, VoIP and unknown answers.

Only US/Canada numbers and `unknown` numbers are sent to Twilio, because those are the ones the free data can't settle. Numbers already answered by a country's number ranges stay offline. Twilio bills the user's account per lookup; tell them to check Twilio's current Lookup pricing and the row count before a big run. Results from Twilio have `source` = `user_lookup`.

For the MCP server, exact mode is on only if the user adds `OPENLINE_EXACT=1` and the two Twilio variables to the server's `env` in their config.
