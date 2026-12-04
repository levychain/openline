# MCP server

openline speaks MCP over stdio, so any agent that supports MCP can check numbers.

## Claude Code

```
/plugin marketplace add levychain/openline
/plugin install openline@levychain
```

## Cursor, Codex, Windsurf, Claude Desktop

Install the CLI (`curl -fsSL https://raw.githubusercontent.com/levychain/openline/main/install.sh | sh`), then add:

```json
{
  "mcpServers": {
    "openline": { "command": "openline", "args": ["mcp"] }
  }
}
```

If `openline` isn't on the PATH, use the full path the installer printed (usually `~/.local/bin/openline`). With `uv` and no install step:

```json
{
  "mcpServers": {
    "openline": {
      "command": "uvx",
      "args": ["--from", "openline[mcp] @ git+https://github.com/levychain/openline", "openline", "mcp"]
    }
  }
}
```

## Tools

| tool | input | output |
| --- | --- | --- |
| `check_number` | `number`, optional `default_region` (default `US`) | one result: `valid`, `e164`, `country`, `type`, `carrier`, `source`, `confidence`, `reason`, `extension` |
| `check_numbers` | `numbers` (up to 1000), optional `default_region` | `summary` (count per type) and `results` |
| `data_info` | none | age and sources of the US/Canada table, and whether exact mode is on |

The server's instructions tell the agent that US and Canada answers are original assignments, that `unknown` must not be counted as either type, and that none of it is legal advice.

## Exact mode

Off unless you add this to the server's `env` yourself:

```json
"env": { "OPENLINE_EXACT": "1", "TWILIO_ACCOUNT_SID": "AC...", "TWILIO_AUTH_TOKEN": "..." }
```

A Twilio key alone does not turn it on. With it on, US/Canada and `unknown` numbers are sent to Twilio and billed to that account.
