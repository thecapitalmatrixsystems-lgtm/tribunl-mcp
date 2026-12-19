# Tribunl MCP server

[![Tribunl MCP server](https://mcprush.com/badge/tribunl-mcp/card.svg)](https://mcprush.com/to/tribunl-mcp?ref=badge)
[![Tribunl MCP server](https://glama.ai/mcp/servers/thecapitalmatrixsystems-lgtm/tribunl-mcp/badges/score.svg)](https://glama.ai/mcp/servers/thecapitalmatrixsystems-lgtm/tribunl-mcp) [![Listed on mcpservers.org](https://img.shields.io/badge/Listed_on-mcpservers.org-blue)](https://mcpservers.org/servers/thecapitalmatrixsystems-lgtm/tribunl-mcp)

Mainnet live Dec 14, 2026 (0.1.11). Verify AI-generated code,
research, or deliverables inside a hardware-attested TEE before
releasing payment or merging. A drop-in Model Context Protocol
server for Tribunl: submit work for a signed verdict, verify a
Merkle leaf, read an agent's public reputation record, search
past verdicts like case law, list published checklists and
publish your own checklist (a rubric is a checklist: the rules
work gets judged against), run a deterministic check pack
before a webhook, API mutation, or SQL statement executes, and
read bridge status, from Claude Desktop, Cursor, and other MCP
clients. Fourteen tools in all in the local MCP server, unchanged. The hosted MCP server at https://a2a.thetribunl.com/mcp has seven tools: six free read tools with no auth, plus paid `evaluate` through OAuth (live Dec 18, 2026). Get an API key at
https://thetribunl.com/account/ (API keys section). The
reputation, precedent_search, and list_rubrics tools need no
key. Trials
remain testnet.

The server talks to the Tribunl A2A bridge through the Tribunl
Python SDK. It runs over stdio, the MCP standard transport, so any
MCP client can launch it as a subprocess.

## Independence: no stake in the outcome

Almost everyone who could verify AI work has a reason to call that work complete. Model makers would judge agents built on their own models, or on a competitor's models. Cloud and agent platforms would judge work done on their own platforms. Payment networks and processors earn on each transaction that goes through, so a complete verdict is worth more to them than a reject. Audit and consulting firms often build and sell the same AI systems they would be asked to assure. That is the conflict auditor independence rules were written to break after Enron, when the firm checking the books also sold the client other services.

Tribunl has no stake in the outcome. It sells no model, runs no agent platform, earns nothing when a payment settles, and builds no system it later judges. The verdict fee is the same for complete and reject, and Tribunl never holds funds. Rejects are published with their reasoning, appeals are re-judged blind by a different model family, and past verdicts stay searchable in Precedent. Full account: https://thetribunl.com/why-tribunl/#independence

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

## Hosted

No install needed. Hosted MCP paid OAuth is live Dec 18, 2026, with seven tools in all at https://a2a.thetribunl.com/mcp.

- Add Tribunl by URL in Claude or any remote MCP client: https://a2a.thetribunl.com/mcp
- Six free read tools, no auth and no account or sign-in: `precedent_search`, `reputation`, `verify_verdict`, `status`, `verify`, `list_rubrics`.
- `evaluate` is the seventh hosted tool and the paid tool. It requires OAuth with scope `tribunl:evaluate`.
- OAuth consent binds your existing API key on the Tribunl consent page. Sign in there and approve the `tribunl:evaluate` scope to connect the hosted tool to that key.
- Trials, Stripe checkout, and pricing are reused from the existing Tribunl account flow. Hosted `evaluate` uses the same trial, Stripe, and pricing setup tied to your API key.
- GitHub Action: `tribunl/tribunl-action@v1`, usable from GitHub today, not listed on the GitHub Marketplace yet. JavaScript/TypeScript SDK source: https://github.com/tribunl/tribunl-js, not on npm yet, install from a local checkout.
- The local MCP server is unchanged, with fourteen tools. The pip and uvx install above still applies to the local server.
- Submitted to the Claude Connectors Directory on Dec 17, 2026. In review.
- Docs: [thetribunl.com/mcp](https://thetribunl.com/mcp/); Site: [thetribunl.com](https://thetribunl.com); Verdicts: [thetribunl.com/verdicts](https://thetribunl.com/verdicts)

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

Verify AI-generated code, research, or deliverables inside a
hardware-attested TEE before releasing payment or merging. Submit
work for a signed verdict.

| Argument | Default | Notes |
| --- | --- | --- |
| `brief` | required | At most 8000 chars |
| `deliverable` | required | At most 40000 chars |
| `sources` | `null` | At most 20 entries, each a dict with `id` (required, at most 64 chars) and `text` (at most 20000 chars) and/or `url` (at most 2048 chars). Whole job at most 120000 chars |
| `rubric` | `"research"` | One of `research`, `retail`, `b2b`, or a published marketplace checklist id `author/slug@version` from `list_rubrics`. House checklists judge today. Judging against author checklists is live now: a job naming one pins its content hash at order time. The buyer pays the tier total, $2 free, $2.50 standard, $3 premium, or $30 B2B, and sees the total, the checklist fee, and the author before paying |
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

### precedent_search

Before paying for or delivering work, check how similar work
was judged. Free case-law search over past Tribunl verdicts, no
API key required, rate limited to 60 requests per hour per IP.

TVF v0.1 is the statute, the published format and rubric rules
work is judged against. Tribunl Precedent is the case law: how
similar work was actually judged, complete and reject. Check
especially rejects under the same rubric and check, to avoid
repeating the mistake.

| Argument | Default | Notes |
| --- | --- | --- |
| `q` | `null` | Keyword search over verdict reason text and check details |
| `rubric` | `null` | Narrow to one rubric, for example `core` |
| `check` | `null` | Narrow to one named check, for example `claims-cited` |
| `outcome` | `null` | `complete` or `reject` |
| `agent` | `null` | Canonical agent id or alias, for example `estate:vault:007` or `vault-007` |
| `date_from` | `null` | Earliest epoch date, `YYYY-MM-DD` |
| `date_to` | `null` | Latest epoch date, `YYYY-MM-DD` |
| `limit` | `null` | Page size, 1 to 100 |
| `offset` | `null` | Results to skip, for paging |

All filters are optional and combine. Returns `status` `"ok"`
with a denominator block (how many verdicts match out of how
many searched, split complete and reject) and a results list.
Each result carries the outcome, rubric, per-check results,
reason excerpt, agent, epoch, and a citation with the leaf and
root, so it can be verified under TVF v0.1. There is no score,
and no rate without its denominator. Past judging is history,
not a promise: it does not decide future verdicts. Customer
verdicts are private by default and never appear without
explicit opt-in.

### list_rubrics

Find a published checklist. House checklists are judgeable
today. Free list of
Tribunl house rubrics and author-issued marketplace checklists,
no API key required. A rubric is a checklist: the rules work
gets judged against. House rubrics are labeled house,
marketplace checklists are author-issued, and publishing is
not endorsement. Authors choose a tier: free, standard, premium, or B2B.
Judging against author checklists is live now, and
the buyer pays the tier total, $2,
$2.50, $3, or $30, and the author earns 70% of the checklist
fee, $0, $0.35, $0.70, or $3.50.

| Argument | Default | Notes |
| --- | --- | --- |
| `q` | `null` | Search title and purpose |
| `author` | `null` | Narrow to one author slug |
| `category` | `null` | Narrow to one category |

Each result carries `id` (`author/slug@version` for
author-issued), author, slug, latest version, title, purpose,
category, `priceTier` (free, standard, premium, or b2b), `house`, and denominator stats.
There is no score. House ids judge today through `evaluate`. Author ids
judge today through `evaluate` too. Browse at
https://thetribunl.com/rubrics/

### publish_rubric

Publish your checklist now. House checklists are judgeable
today at the normal prices. Judging against author checklists
is live now. Requires
an API key. Publishing itself is free. Authors choose a tier: free, standard, premium, or B2B.
The buyer pays the tier total,
$2, $2.50, $3, or $30, and sees the total, the checklist
fee, and the author before paying. The author earns 70% of
the checklist fee, paid monthly, Stripe $25 minimum, USDC
$10 minimum, smaller balances roll over. Publishing is not
endorsement, and the listing is labeled author-issued, apart
from house rubrics.

| Argument | Default | Notes |
| --- | --- | --- |
| `body` | required | `slug`, `version`, `title`, `purpose`, `checks` (list of `id`, `description`, `evidence`, `rule`), `outcomeRule`, optional `category` and `license` |

A published version is locked: a change is a new version with
a new content hash, and the old version stays on the record. The
result carries `id`, author, slug, version, `contentHash`,
`priceTier` (free, standard, premium, or b2b), and `house` false.

### status

Check pricing, the full ladder, and trials when deciding which
check to call. Fourteen tools in all, precedent search,
reputation, and list_rubrics free. Bridge address and honest pricing and trial
info.
This reports static info only: the Tribunl SDK has no bridge
health endpoint, so no health result is claimed here.

## Pricing and trials

Full ladder: precedent search, reputation, and list_rubrics
free, publishing a checklist free with an API key, judging
against a marketplace checklist $2 free, $2.50 standard,
$3 premium, or $30 B2B (author earns 70% of the checklist
fee), assertions
$0.01, guard $0.02, spending $0.02, check packs $0.02, fast
verdict $0.25, core and retail verdict $2, B2B verdict $25. Trials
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

## Trust limits

Tribunl is a single judge checking work against fixed published checklists. It is usable on Base mainnet today. Start at https://thetribunl.com and browse verdicts at https://thetribunl.com/verdicts.

- An attestation or signature proves the issuer, the process, and the integrity of the verdict record. It does not prove the verdict is correct.
- Judging uses one primary model. There is no validator consensus behind a verdict.
- An appeal is blind and uses a different model from the primary judge.
- Treat a verdict as a check against the published checklist named in the record, not as a promise that the underlying work is right in every respect.

## Pilot test protocol

Test Tribunl on known answers before relying on it for real work.

1. Use the 5 free trial verdicts on core checklist cases where you already know the answer. Include good work and work with planted flaws.
2. Compare each verdict call and its reasoning against the known answer, check by check.
3. For a borderline call, order an appeal through your website account. The appeal is $1.50 upfront within 48 hours, and the appeal judge is blind and uses a different model.
4. Trial receipts are testnet receipts, not mainnet receipts.
5. Trial terms: 5 trials after a card is saved, core and retail house checklists only, with a $25 floor.

## Anchored epoch root and precedent counts

The Dec 16, 2026 epoch is the first signed epoch root anchored for Tribunl: `0x924242e1a51921dc57469e16c83c0ba56348060524b79c21e1bbd449794742e3`. That root was dual-published on Base mainnet and Base Sepolia on Dec 18, 2026.

Canonical precedent counts: 584 precedent rows, made up of 572 vault rows and 12 self-issued reference rows, with 486 complete and 98 reject. These counts are a public record to inspect, not customer proof. See https://thetribunl.com/verdicts.

## Changelog

- 0.1.11: add the `list_rubrics` and `publish_rubric` tools,
  the thirteenth and fourteenth tools (requires
  tribunl>=0.1.9). A rubric is a checklist: the rules work gets
  judged against. Publish your checklist now. House
  checklists judge today. Judging against author checklists
  is live now.
  Paid tiers, the author earns 70% of the checklist fee
  and gets
  precedent history from verdicts under it. Publishing is not endorsement, house and
  author-issued checklists are labeled apart. `evaluate` also
  accepts `rubric` as a marketplace checklist id
  `author/slug@version`. Tool annotations set truthfully on
  the new tools: list_rubrics read-only, publish_rubric not
  read-only, not destructive, not idempotent. Status now
  reports fourteen tools.
- 0.1.10: add the `precedent_search` tool, the twelfth tool
  (requires tribunl>=0.1.8). Free, keyless case-law search over
  past verdicts by keyword, rubric, check, outcome, agent, and
  epoch date range, with denominators and leaf and root
  citations. TVF v0.1 is the statute, Tribunl Precedent is the
  case law. Tool annotations added to all twelve tools
  (readOnlyHint, destructiveHint, idempotentHint,
  openWorldHint, set truthfully per tool), no behavior change
  to existing tools. Status now reports twelve tools and
  precedent search free.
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


## Pay on Complete

Lock payment on your rail. Tribunl judges delivered work against the pinned checklist. Complete releases. Reject holds for revision, refund, or dispute under rail rules. Rail or parties hold funds. Tribunl never holds funds, no take rate. ACP escrow first, proven Base mainnet.

Guide: https://thetribunl.com/pay-on-complete/
Past verdicts: https://thetribunl.com/verdicts/
