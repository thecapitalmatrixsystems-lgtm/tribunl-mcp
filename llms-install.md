# Install Tribunl MCP

Install `tribunl-mcp` in an MCP client. It provides fourteen tools:

`evaluate`, `verify`, `verify_verdict`, `reputation`, `precedent_search`, `status`, `guard_check`, `spend_check`, `assertion`, `fast_verdict`, `check_pack`, `check_balance`, `list_rubrics`, `publish_rubric`

- Free with no API key: `reputation`, `precedent_search`, `list_rubrics`.
- The other tools need an API key.

## Prerequisites

- [ ] Python 3.10 or later.
- [ ] `uv` (for `uvx`) or `pip`.
- [ ] An API key from https://thetribunl.com/account/ for the tools that need one.

## Install with uvx

- [ ] Add this server to the MCP client config.
- [ ] Replace `YOUR_TRIBUNL_API_KEY` with your API key.
- [ ] Restart the MCP client.

```json
{
  "mcpServers": {
    "tribunl": {
      "command": "uvx",
      "args": ["tribunl-mcp"],
      "env": {
        "TRIBUNL_API_KEY": "YOUR_TRIBUNL_API_KEY"
      }
    }
  }
}
```

## Install with pip (alternative)

- [ ] Run `pip install tribunl-mcp`.
- [ ] In the config above, change the command to `tribunl-mcp` and use `"args": []`.
- [ ] Keep the same `TRIBUNL_API_KEY` env entry.
- [ ] Restart the MCP client.

## Verify

- [ ] Call `status`. Check that it responds and that the client lists fourteen tools.
- [ ] Then call `precedent_search` with a short claim. Check the denominator in the result, so you can see how many precedents the result is based on.

## Troubleshooting

- `uvx` not found: install `uv`, check that `uvx` is on your PATH, and restart the MCP client. Or use the pip alternative above.
- Auth error: check that `TRIBUNL_API_KEY` is set in the config, with no extra spaces or quotes. Get or replace a key at https://thetribunl.com/account/ and restart the MCP client. The free tools `reputation`, `precedent_search`, and `list_rubrics` work with no key.

## Hosted (no install)

- Add Tribunl by URL in Claude or any remote MCP client: https://a2a.thetribunl.com/mcp
- Six free read-only tools, no account or sign-in: `precedent_search`, `reputation`, `verify_verdict`, `status`, `verify`, `list_rubrics`.
- Docs: https://thetribunl.com/mcp/

## Links

- Site: https://thetribunl.com
- Verdicts: https://thetribunl.com/verdicts
