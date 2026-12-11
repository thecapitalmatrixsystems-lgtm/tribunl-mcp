# Tribunl MCP server

Testnet preview (0.1.0). A drop-in Model Context Protocol server for
Tribunl: submit work for a signed verdict, verify a Merkle leaf, and
read bridge status, from Claude Desktop, Cursor, and other MCP
clients. API keys are issued by hand for now. Ask for a key at
https://thetribunl.com/sdk/.

The server talks to the Tribunl A2A bridge on testnet through the
Tribunl Python SDK. It runs over stdio, the MCP standard transport,
so any MCP client can launch it as a subprocess.

## Install

```sh
pip install tribunl-mcp
```

Or run it without installing, with uvx:

```sh
uvx tribunl-mcp
```

Python 3.10 or newer. The server needs an API key in the
environment:

```sh
export TRIBUNL_API_KEY="your key here"
```

The key value is never logged or printed. Optional override for the
bridge address (default https://a2a.thetribunl.com):

```sh
export TRIBUNL_API_URL="https://a2a.thetribunl.com"
```

## Claude Desktop

Add this to your Claude Desktop config file (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "tribunl": {
      "command": "uvx",
      "args": ["tribunl-mcp"],
      "env": {
        "TRIBUNL_API_KEY": "your key here"
      }
    }
  }
}
```

## Cursor and VS Code

Add this to your MCP config (Cursor: `.cursor/mcp.json`, VS Code:
`.vscode/mcp.json`):

```json
{
  "servers": {
    "tribunl": {
      "command": "uvx",
      "args": ["tribunl-mcp"],
      "env": {
        "TRIBUNL_API_KEY": "your key here"
      }
    }
  }
}
```

## Tools

### evaluate

Submit work for a signed verdict.

| Argument | Default | Notes |
| --- | --- | --- |
| `brief` | required | At most 8000 chars |
| `deliverable` | required | At most 40000 chars |
| `sources` | `null` | At most 20 entries, each a dict with `id` (required, at most 64 chars) and `text` (at most 20000 chars) and/or `url` (at most 2048 chars). Whole job at most 120000 chars |
| `rubric` | `"research"` | One of `research`, `retail`, `b2b` |
| `task_id` | `null` | When set, resumes polling that task instead of submitting a new job |

Returns a verdict object with `status` `"verdict"`, `verdict`
(`"complete"` or `"reject"`), `task_id`, `job_id`, `leaf` (the
Merkle leaf hash), `summary`, `rubric_version`, `receipt_url`, a
`checks` list with one entry per rubric check (`id`, `result`,
`detail`), and the full `evidence_bundle` so you can pass it to
`verify` later.

A `"reject"` verdict is a returned result, not an error: the
deliverable did not pass the rubric checks. Judging takes about 90
seconds.

When the job needs payment first, the result has `status`
`"payment_required"` with a checkout URL, the price, and the task
id. Pay at the checkout URL, then call `evaluate` again with
`task_id` set to that task id to resume polling for the verdict.

When the input is over a cap, the result has `status` `"error"`
and `error` `"input_required"`, and no network call is made. A
rate limit surfaces as `error` `"rate_limited"` and is not
retried. A failed judging run surfaces as `error`
`"judging_failed"`; a paid verdict is refunded and a consumed
trial is restored by the bridge.

### verify

Verify a Merkle leaf against its evidence bundle.

| Argument | Default | Notes |
| --- | --- | --- |
| `leaf` | required | Leaf hash string from a verdict |
| `bundle` | `null` | Evidence bundle dict from the `evaluate` result |

Returns `valid` true or false with details: `leaf_matches`
(recomputed leaf equals the reported leaf),
`attestation_present` (the attestation quote hash is present, not
all zeros), `job_id`, `judged_at`, and `feed_root_listed`
(whether the public feed lists a root for the judged date,
informational only, never changes `valid`).

A leaf hash alone cannot be verified, so `bundle` is required.
Without it the result is `valid` false with an explanation.

### status

Bridge address and honest pricing and trial info. This reports
static info only: the Tribunl SDK has no bridge health endpoint,
so no health result is claimed here.

## Pricing and trials

Core and retail verdicts cost $2.00. B2B verdicts cost $25.00.
Trials cover core and retail only, never B2B. New accounts get 5
free verdicts. Bridge payments are Stripe test mode. The bridge
runs on Base Sepolia testnet.

## Running it directly

```sh
tribunl-mcp
```

Or:

```sh
python -m tribunl_mcp
```

Both start the server over stdio.
