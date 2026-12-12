# faulkner-db-config

> Register the Faulkner DB MCP server (`mcp_server/server_fastmcp.py`) in Claude Desktop's
> `claude_desktop_config.json`.

This helper writes the same entry as the manual steps in the main
[README](../README.md), "Connect your MCP client". It needs a faulkner-db checkout with its
Python virtual environment set up and FalkorDB running.

## Usage

```bash
export FALKORDB_PASSWORD=...        # the value from docker/.env
npx faulkner-db-config setup \
  --repo /absolute/path/to/faulkner-db \
  --python /absolute/path/to/faulkner-db/venv/bin/python
```

| Option | Meaning |
|--------|---------|
| `--repo <path>` | Required. Your faulkner-db checkout; must contain `mcp_server/server_fastmcp.py`. |
| `--python <path>` | The Python that runs the server (your venv's). Default: `python3` from `PATH`. |
| `--password-env NAME` | Environment variable that holds the FalkorDB password. Default: `FALKORDB_PASSWORD`. |
| `--force` | Replace an existing `faulkner-db` entry. Without it, an existing entry is left alone. |

The written entry:

```json
{
  "command": "<--python value, or python3>",
  "args": ["<--repo>/mcp_server/server_fastmcp.py"],
  "env": {
    "FALKORDB_HOST": "localhost",
    "FALKORDB_PORT": "6380",
    "FALKORDB_PASSWORD": "<value of the environment variable>"
  }
}
```

The helper refuses to write if `--repo` is missing or wrong, or if the password variable is
unset. The password is stored in plain text in Claude's config file, as with any MCP `env`
entry; `status` prints it as `***`.

## Other commands

```bash
npx faulkner-db-config status   # show the current entry (password hidden)
npx faulkner-db-config remove   # delete the faulkner-db entry
```

## Config file locations

| Platform | Path |
|----------|------|
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |
| Linux | `~/.config/Claude/claude_desktop_config.json` |

Claude Code does not use this file; register it with `claude mcp add` as the main README shows.
Restart Claude Desktop after changing the config.

## Requirements

Node.js 16 or newer. No dependencies.

## License

MIT
