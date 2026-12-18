# Install Tribunl MCP

Install `tribunl-mcp` in an MCP client for the local MCP server, unchanged with fourteen tools. Or use the hosted MCP server at https://a2a.thetribunl.com/mcp, live Dec 18, 2026 with seven tools: six free read tools with no auth, plus paid `evaluate` through OAuth with scope `tribunl:evaluate`. The local fourteen tools are:

`evaluate`, `verify`, `verify_verdict`, `reputation`, `precedent_search`, `status`, `guard_check`, `spend_check`, `assertion`, `fast_verdict`, `check_pack`, `check_balance`, `list_rubrics`, `publish_rubric`

- Free with no API key: `reputation`, `precedent_search`, `list_rubrics`.
- The other tools need an API key.

## Independence: no stake in the outcome

Almost everyone who could verify AI work has a reason to call that work complete. Model makers would judge agents built on their own models, or on a competitor's models. Cloud and agent platforms would judge work done on their own platforms. Payment networks and processors earn on each transaction that goes through, so a complete verdict is worth more to them than a reject. Audit and consulting firms often build and sell the same AI systems they would be asked to assure. That is the conflict auditor independence rules were written to break after Enron, when the firm checking the books also sold the client other services.

Tribunl has no stake in the outcome. It sells no model, runs no agent platform, earns nothing when a payment settles, and builds no system it later judges. The verdict fee is the same for complete and reject, and Tribunl never holds funds. Rejects are published with their reasoning, appeals are re-judged blind by a different model family, and past verdicts stay searchable in Precedent. Full account: https://thetribunl.com/why-tribunl/#independence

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

## Hosted (no install): paid OAuth live Dec 18, 2026, seven tools

- Add Tribunl by URL in Claude or any remote MCP client: https://a2a.thetribunl.com/mcp
- Six free read tools, no auth and no account or sign-in: `precedent_search`, `reputation`, `verify_verdict`, `status`, `verify`, `list_rubrics`.
- `evaluate` is the seventh hosted tool and the paid tool. It requires OAuth with scope `tribunl:evaluate`.
- OAuth consent binds your existing API key on the Tribunl consent page. Sign in there and approve the `tribunl:evaluate` scope to connect the hosted tool to that key.
- Trials, Stripe checkout, and pricing are reused from the existing Tribunl account flow. Hosted `evaluate` uses the same trial, Stripe, and pricing setup tied to your API key.
- GitHub Action: `thecapitalmatrixsystems-lgtm/tribunl-action@v1`, usable from GitHub today, not listed on the GitHub Marketplace yet. JavaScript/TypeScript SDK source: https://github.com/thecapitalmatrixsystems-lgtm/tribunl-js, not on npm yet, install from a local checkout.
- The local MCP server is unchanged, with fourteen tools. The pip and uvx install above still applies to the local server.
- Docs: [thetribunl.com/mcp](https://thetribunl.com/mcp/); Site: [thetribunl.com](https://thetribunl.com); Verdicts: [thetribunl.com/verdicts](https://thetribunl.com/verdicts)

## Trust limits

- Tribunl is a single judge checking work against fixed published checklists. It is usable on Base mainnet today. Start at https://thetribunl.com and browse verdicts at https://thetribunl.com/verdicts.
- An attestation or signature proves the issuer, the process, and the integrity of the verdict record. It does not prove the verdict is correct.
- Judging uses one primary model. There is no validator consensus behind a verdict.
- An appeal is blind and uses a different model from the primary judge.

## Pilot test protocol

1. Use the 5 free trial verdicts on core checklist cases where you already know the answer. Include good work and work with planted flaws.
2. Compare each verdict call and its reasoning against the known answer, check by check.
3. For a borderline call, order an appeal through your website account. The appeal is $1.50 upfront within 48 hours.
4. Trial receipts are testnet receipts, not mainnet receipts.
5. Trial terms: 5 trials after a card is saved, core and retail house checklists only, with a $25 floor.

## Anchored epoch root and precedent counts

The Dec 16, 2026 epoch is the first signed epoch root anchored for Tribunl: `0x924242e1a51921dc57469e16c83c0ba56348060524b79c21e1bbd449794742e3`. That root was dual-published on Base mainnet and Base Sepolia on Dec 18, 2026. Canonical precedent counts: 584 precedent rows, made up of 572 vault rows and 12 self-issued reference rows, with 486 complete and 98 reject. These counts are a public record to inspect, not customer proof.

## Links

- Site: https://thetribunl.com
- Verdicts: https://thetribunl.com/verdicts
