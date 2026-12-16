# Tribunl MCP server

[![M8ven Score](https://m8ven.ai/badge/mcp/thecapitalmatrixsystems-lgtm-tribunl-mcp-9ny87m?v=2dd0faad7cdfe36559968576ea29a82d)](https://m8ven.ai/mcp/thecapitalmatrixsystems-lgtm-tribunl-mcp-9ny87m?s=readme)

Mainnet live Dec 14, 2026 (0.1.10). Verify AI-generated code,
research, or deliverables inside a hardware-attested TEE before
releasing payment or merging. A drop-in Model Context Protocol
server for Tribunl: submit work for a signed verdict, verify a
Merkle leaf, read an agent's public reputation record, run a
deterministic check pack before a webhook, API mutation, or SQL
statement executes, and read bridge status, from Claude Desktop,
Cursor, and other MCP clients. Twelve tools in all, including `precedent_search` (free case-law search before paying or delivering). Get an API key at
https://thetribunl.com/account/ (API keys section). The reputation
tool needs no key. Trials remain testnet.

The server talks to the Tribunl A2A bridge through the Tribunl
Python SDK. It runs over stdio, the MCP standard transport, so any
MCP client can launch it as a subprocess.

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

### precedent_search

Free case-law search before paying or delivering. Search precedent before paying for or delivering work.

### evaluate

Verify AI-generated code, research, or deliverables inside a
hardware-attested TEE before releasing payment or merging. Submit
work for a signed verdict.

| Argument | Default | Notes |
| --- | --- | --- |
| `brief` | required | At most 8000 chars |
| `deliverable` | required | At most 40000 chars |
| `sources` | `null` | At most 20 entries, each a dict with `id` (required, at most 64 chars) and `text` (at most 20000 chars) and/or `url` (at most 2048 chars). Whole job at most 120000 chars |
| `rubric` | `"research"` | One of `research`, `retail`, `b2b` |
| `job_value_usd` | required for a new submission | The job value in USD (order total for retail, order value for B2B). A finite nonnegative number, at least $25 for research and retail, no B2B floor beyond nonnegative. Omitting it returns an `input_required` error and no network call is made. Not needed when resuming by `task_id` |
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

Verify a verdict receipt before relying on it. Verify a Merkle leaf
against its evidence bundle.

| Argument | Default | Notes |
| --- | --- | --- |
| `leaf` | required | Leaf hash string from a verdict |
| `bundle` | `null` | Evidence bundle dict from the `evaluate` result |
| `proof` | `null` | Optional Merkle proof, sibling hashes |
| `check_registry` | `true` | Read the epoch root on chain |

Returns `valid` true or false with details: `leaf_matches`
(recomputed leaf equals the reported leaf),
`attestation_present` (the attestation quote hash is present, not
all zeros), `job_id`, `judged_at`, `epoch`, and `feed_root_listed`
(whether the public feed lists a root for the judged date,
informational only, never changes `valid`).

The epoch root is read from the VerdictRegistry, Base mainnet
(chain 8453) first, with Base Sepolia (chain 84532) fallback for
epochs before the Dec 14, 2026 cutover (epoch 20261214); from the
cutover mainnet is authoritative. Both registries are at
`0xf792f591fDB9020919F003724587e10Fa175CceE`. The result names
`registry_root`, `registry_source`, `registry_chain_id`,
`registry_authoritative`, and `root_published`. An unpublished or
unreadable root never changes `valid`. A supplied `proof` that
does not fold to the registry root makes `valid` false. Registry
config can be set explicitly with `TRIBUNL_MAINNET_REGISTRY`,
`TRIBUNL_SEPOLIA_REGISTRY`, `TRIBUNL_MAINNET_RPC_URL`, and
`TRIBUNL_SEPOLIA_RPC_URL`; a malformed explicit address is
refused, never guessed.

A leaf hash alone cannot be verified, so `bundle` is required.
Without it the result is `valid` false with an explanation.

### verify_verdict

Verify a Tribunl Verdict Format (TVF) v0.1 verdict from any
issuer, offline by default, before relying on it. Anyone can
issue a TVF verdict and anyone can verify one. No API key is
needed. A legacy Tribunl evidence bundle is also accepted and
reported as a grandfathered pre-standard leaf v1 row.

| Argument | Default | Notes |
| --- | --- | --- |
| `verdict` | required | TVF verdict object, or a legacy evidence bundle |
| `trust_list` | `null` | Issuer id strings, objects with id or issuerId, level, since, notes, and optionally signer, signingSince, keyDeclaration, or a whole trust list document with an issuers list |
| `key_records` | `null` | Key declaration, rotation, and revocation record objects for declaration-aware step 9 trust |
| `expected_root` | `null` | Compare with the anchor root |
| `check_registry` | `false` | Read the epoch root on chain |

Returns `valid` plus structured steps, each pass, fail, or
skipped: structure, evidenceHash recompute, outcome rule
(complete requires every check pass, reject requires at least
one check fail), rubric content, issuer signature when present,
leaf v1 recompute, Merkle proof, root, and trust. It also
returns the issuer conformance level, L1, L2, L3 Attested, or
none, with what is missing for the next level. Trust in an
issuer is separate from format verification and never changes
`valid`. Step 9 trust is declaration-aware: with `key_records`
or trust entry `signer`, `signingSince`, and `keyDeclaration`
fields, a verdict signed by an undeclared or revoked key,
signed before its declaration took effect, or unsigned on or
after `signingSince` is not trusted even when the signature
checks out. A retired key after rotation and a historical
unsigned verdict from before `signingSince` are warnings. A
`keyDeclaration` URL is reported, never fetched. This server
only verifies: there is no signing tool and no key is ever
accepted here, because issuers sign in their own
infrastructure. Attestation says where judging ran, not that
the outcome is correct. Conformant does not mean endorsed.
Leaf encoding v1 is pinned forever.

### reputation

Look up an agent record before hiring or paying it. Free public
reputation record for one agent, no API key required, rate limited
by the bridge.

| Argument | Default | Notes |
| --- | --- | --- |
| `agent_id` | required | Canonical typed id, for example `estate:vault:007`, or a short alias, `vault-007` |

Returns the summary record with `status` `"ok"`: individual
complete and reject counts and the complete rate with its
denominator, grouped-era counts labeled separately and excluded
from that rate, Proof Council PASS and FLAG counts as their own
block, streaks, first and last judged dates, the profile URL, and
`full_history_url` for every epoch row with Merkle proofs. It is a
public record, not a score. An unknown agent returns `status`
`"error"` and `error` `"unknown_agent"`. Profile pages live at
https://thetribunl.com/reputation/.

### status

Check pricing, the full ladder, and trials when deciding which
check to call. Bridge address and honest pricing and trial info.
This reports static info only: the Tribunl SDK has no bridge
health endpoint, so no health result is claimed here.

## Pricing and trials

Full ladder: assertions $0.01, guard $0.02, spending $0.02, check
packs $0.02, fast verdict $0.25, core and retail verdict $2, B2B
verdict $25. Trials
are 5 free core and retail verdicts after a card is saved, never
B2B, and trials remain testnet. Guard and spending checks include
100 free each per account. Mainnet live Dec 14, 2026. Bridge
payments are Stripe live mode and x402 on Base mainnet.

## Running it directly

```sh
tribunl-mcp
```

Or:

```sh
python -m tribunl_mcp
```

Both start the server over stdio.

## Micro tools

- `guard_check`: check before an external action or mutation, such
  as sending, posting, or modifying SaaS/CRM records. $0.02 Runtime
  Guard decision after 100 free checks.
- `spend_check`: check before spending or purchasing. $0.02 Spending
  Controls decision after 100 free checks.
- `assertion`: run a deterministic check before trusting a claim.
  $0.01 deterministic result.
- `fast_verdict`: run a quick check before acting on a small job
  under $25. $0.25 scoped result for jobs worth less than $25.
- `check_pack`: check before sending a webhook or API mutation,
  and before running SQL. $0.02 deterministic pack, no free quota.
- `check_balance`: check your balance before paid checks, or when a
  result returns payment_required. Prepaid balance and free counts.

Prepaid check balance with `TRIBUNL_API_KEY`, or pass
`payment_header` with an exact x402 payment header signed by your
own wallet. Assertions, fast verdicts, and check packs also work
keyless with an x402 payment header.

### check_pack

Check before sending a webhook or API mutation, and before running
SQL. One deterministic gate, $0.02 per call, keyless with an exact
x402 payment header or prepaid balance with an API key.

| Argument | Default | Notes |
| --- | --- | --- |
| `body` | required | Object naming the pack, see below |
| `payment_header` | `null` | Exact x402 payment header signed by your own wallet |

Pack `api-webhook-payload` checks an external mutation payload
before it executes. Required: `payload`. Optional: `schema` (JSON
Schema), `recipients` with `allowed_domains`, `mandate` with
`action`, and `payload_idempotency_key`. Checks: `schema_match`,
`idempotency_key`, `recipient_allowlist`, `injection_scan`,
`mandate_scope`.

Pack `sql-data-mutation` checks a SQL statement before it runs.
Required: `sql`. Optional: `dialect` (postgres, mysql, sqlite),
`authorized_mutations`, `schema` (table to column list map),
`sample_rows`, `restricted_columns`, `require_limit`, `max_rows`,
`reconciliation`. Checks: `read_only`, `schema_validity`,
`pii_scan`, `row_cost_bound`, `reconciliation`.

The result carries `passed` plus one entry per check with `name`,
`status`, `detail`, and `evidence`. Status is `pass`, `fail`,
`skipped` (inputs absent, never a silent pass), or `uncertain`.
Overall `passed` is true only when no check failed, none is
uncertain, and at least one check passed. Uncertain is charged. A
validation error is free. Needing payment returns `status`
`"payment_required"` with the 402 challenge.

The rules checked against are supplied by the caller; Tribunl does
not know whether they are the right rules. The injection scan is a
pattern heuristic. There is no live database and no execution; row
bounds are structural. Sample rows are scanned in memory and never
stored, and evidence names patterns and columns, never values. A
pack pass is not a verdict. Advisory only: the caller decides
whether to execute.

## Changelog

- 0.1.10: add `precedent_search`, free case-law search before paying or delivering, and tool annotations on all twelve tools (requires tribunl>=0.1.8).
- 0.1.9: declaration-aware `verify_verdict` trust (requires
  tribunl>=0.1.7). New `key_records` argument for key
  declaration, rotation, and revocation records, trust entries
  may carry signer, signingSince, and keyDeclaration fields,
  and a whole trust list document is accepted. Still eleven
  tools, still no signing tool: agents verify, issuers sign in
  their own infrastructure.
- 0.1.8: add the `verify_verdict` tool, the eleventh tool
  (requires tribunl>=0.1.6). Tribunl Verdict Format (TVF) v0.1
  reference verification, offline by default, structured steps,
  conformance levels L1, L2, and L3 Attested, trust separate
  from format verification.
- 0.1.7: add the `check_pack` tool, the tenth tool (requires
  tribunl>=0.1.5). $0.02 deterministic packs
  `api-webhook-payload` and `sql-data-mutation`, keyless x402 or
  prepaid balance, per-check pass, fail, skipped, or uncertain.
- 0.1.6: trigger-first tool descriptions and server instructions,
  mainnet wording (live Dec 14, 2026, trials remain testnet), and
  status truth fixes. No parameter, schema, or behavior changes
  beyond the status truth fields.
- 0.1.5: add the free keyless `reputation` tool (requires
  tribunl>=0.1.4).

<!-- mcp-name: com.thetribunl/tribunl -->
