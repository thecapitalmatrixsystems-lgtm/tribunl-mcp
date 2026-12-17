"""Tribunl MCP server (stdio).

Tools backed by the Tribunl Python SDK (`tribunl` on
PyPI), which wraps the live A2A bridge at
https://a2a.thetribunl.com:

- evaluate: submit work for a signed verdict (complete or reject).
- guard_check and spend_check: $0.02 decisions after free checks.
- assertion: $0.01 deterministic result.
- fast_verdict: $0.25 scoped result for jobs worth less than $25.
- check_pack: $0.02 deterministic pack before a webhook or API
  mutation, or before running SQL.
- check_balance: prepaid balance and free counts.
- reputation: free public reputation record for one agent, no
  API key required. Counts, rates with denominators, and
  streaks, never a composite score.
- precedent_search: free case-law search over past verdicts, no
  API key required. TVF v0.1 is the statute, Tribunl Precedent
  is the case law. Before paying for or delivering work, check
  how similar work was judged, especially rejects under the
  same rubric and check.
- list_rubrics: free list of published checklists, no API key
  required. A rubric is a checklist: the rules work gets judged
  against. House rubrics are labeled house, marketplace
  checklists are author-issued. Publishing is not endorsement.
- publish_rubric: publish your checklist now with an API key
  and a priceTier (free, standard, premium, or b2b). House
  checklists are judgeable today. Judging against author
  checklists is live now, and the buyer
  pays the tier total and sees the total, the
  checklist fee, and the author before paying. The author
  earns 70% of the checklist fee, paid monthly by Stripe at
  $25 or more or USDC at $10 or more, smaller balances roll
  over.
- verify: verify a Merkle leaf against its evidence bundle and
  the epoch root in the VerdictRegistry, Base mainnet first with
  Base Sepolia fallback for epochs before the Dec 14, 2026
  cutover.
- verify_verdict: Tribunl Verdict Format (TVF) v0.1 reference
  verification, offline by default. Anyone can issue a TVF
  verdict and anyone can verify one; trust in an issuer is a
  separate optional list and never changes the format result.
  Step 9 trust is declaration-aware: key declaration, rotation,
  and revocation records check the verdict signer against the
  declared key timeline. There is no signing tool here by
  design: agents verify, issuers sign in their own
  infrastructure with their own keys. Fourteen tools in all.
- status: bridge address plus honest static pricing and trial info.

Auth is the TRIBUNL_API_KEY environment variable only. The key
value is never logged or printed. Get an API key at
https://thetribunl.com/account/ (API keys section).

Every new submission states job_value_usd, the value of the job in
USD (order total for retail, order value for B2B): a finite
nonnegative number, at least $25 for core and retail, no B2B floor
beyond nonnegative. Resuming a task by task_id never needs it.

Mainnet live Dec 14, 2026. Assertions cost $0.01, guard,
spending, and check pack calls $0.02, fast verdicts $0.25, core
and retail
verdicts $2, B2B verdicts $25. Trials are 5 free core and retail
verdicts after a card is saved, never B2B, and trials remain
testnet. Guard and spending checks include 100 free each per
account.

Run: `tribunl-mcp` or `python -m tribunl_mcp` (stdio transport).
"""

from __future__ import annotations

import math
import os
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

import tribunl
from tribunl import (
    AuthenticationError,
    InputRequiredError,
    JudgingFailedError,
    MicroPaymentRequiredError,
    PaymentRequired,
    PollTimeoutError,
    RateLimitError,
    RegistryConfigError,
    TaskCanceledError,
    TribunlClient,
    TribunlError,
    Verdict,
)
from tribunl_mcp import __version__

DEFAULT_BASE_URL = tribunl.DEFAULT_BASE_URL

RUBRICS = ("research", "retail", "b2b")

# Tool annotations, set truthfully per tool (Dec 16, 2026, for the
# next release; M8ven and other directories check for these).
# Read-only lookups change nothing and repeat safely. Paid tools
# are not read-only and never destructive: they create a check or
# a verdict and debit a balance, they do not delete or overwrite
# anything. Idempotent is claimed only where the bridge truly
# replays: guard_check and spend_check require an
# idempotency_key in the body and a retry with the same key and
# request returns the original decision with no second debit.
# assertion, fast_verdict, and check_pack replay only when the
# caller supplies an idempotency_key with an API key, and a
# keyless x402 repeat settles again, so they are not claimed
# idempotent. evaluate creates a new job on each fresh
# submission, so it is not idempotent either (resuming by
# task_id only polls). Open world is true wherever a tool calls
# the Tribunl bridge or reads the chain; status is static local
# info, so it is the one closed-world tool. precedent_search is
# a free read-only lookup like reputation, so it carries the
# read-only set. list_rubrics is the same free read-only shape.
# publish_rubric creates a locked published version and is not
# read-only; it is not destructive (nothing is deleted or
# overwritten, a change is a new version) and not idempotent
# (publishing the same version twice is refused, not replayed),
# so it carries the paid set without any payment claim in copy:
# publishing itself is free, judging against the checklist is
# what buyers pay for.
READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
STATUS_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
PAID_IDEMPOTENT_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
PAID_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)
# Same hints as PAID_ANNOTATIONS, named apart so publish copy
# never implies a charge for publishing.
PUBLISH_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

MISSING_KEY_MESSAGE = (
    "No Tribunl API key is set. Set the TRIBUNL_API_KEY "
    "environment variable. Get an API key at "
    "https://thetribunl.com/account/ (API keys section)."
)

server = MCPServer(
    name="tribunl",
    version=__version__,
    instructions=(
        "Tribunl, the trust layer for AI. Verify AI-generated "
        "code, research, or deliverables inside a "
        "hardware-attested TEE before releasing payment or "
        "merging (evaluate). Check before an external action or "
        "mutation such as sending, posting, or modifying "
        "SaaS/CRM records (guard_check). Check before spending "
        "or purchasing (spend_check). Run a deterministic check "
        "before trusting a claim (assertion). Run a quick check "
        "before acting on a small job under $25 (fast_verdict). "
        "Check before sending a webhook or API mutation, and "
        "before running SQL (check_pack, $0.02, packs "
        "api-webhook-payload and sql-data-mutation). "
        "Check your balance before paid checks, or when a result "
        "returns payment_required (check_balance). Look up an "
        "agent record before hiring or paying it (reputation, "
        "free, no API key required). Before paying for or "
        "delivering work, check how similar work was judged, "
        "especially rejects under the same rubric and check "
        "(precedent_search, free, no API key required; TVF "
        "v0.1 is the statute, Tribunl Precedent is the case "
        "law). Find a published checklist to judge against "
        "(list_rubrics, free, no API key required; a rubric is "
        "a checklist, the rules work gets judged against; "
        "house rubrics are labeled house and marketplace "
        "checklists are author-issued, publishing is not "
        "endorsement). Publish your own checklist now "
        "(publish_rubric, API key required, priceTier free, "
        "standard, premium, or b2b; the author earns 70% of "
        "the checklist fee, paid monthly, Stripe $25 minimum, "
        "USDC $10 minimum, smaller balances roll over). "
        "House checklists are judgeable today at the normal "
        "prices. Judging against author checklists is "
        "live now, and the buyer pays "
        "the tier total and sees the total, the checklist "
        "fee, and the author before paying. A job naming "
        "rubric author/slug@version "
        "pins the content hash at order time. Verify a verdict receipt "
        "before relying on it (verify, Base mainnet first with "
        "Base Sepolia fallback for pre-cutover epochs). Verify "
        "a Tribunl Verdict Format (TVF) v0.1 verdict from any "
        "issuer, offline, with structured steps and a "
        "conformance level; trust in an issuer is separate from "
        "format verification and declaration-aware when key "
        "declaration, rotation, or revocation records are "
        "supplied (verify_verdict). There is no signing tool: "
        "agents verify, issuers sign in their own "
        "infrastructure. Check "
        "pricing, the full ladder, and trials when deciding "
        "which check to call (status). Mainnet live Dec 14, "
        "2026. Full ladder: precedent search and reputation "
        "free, assertions $0.01, guard $0.02, "
        "spending $0.02, check packs $0.02, fast verdict $0.25, "
        "core and retail "
        "verdict $2, B2B verdict $25. Trials are 5 free core "
        "and retail verdicts after a card is saved, never B2B, "
        "and trials remain testnet. Guard and spending checks "
        "include 100 free each per account. Every new "
        "submission requires job_value_usd, the job value in "
        "USD, at least $25 for core and retail."
    ),
)


def _make_client() -> TribunlClient:
    """Build a client from the environment. Raises
    AuthenticationError with the missing-key message when no key
    is set, so the caller never has to guess."""
    api_key = os.environ.get("TRIBUNL_API_KEY")
    if not api_key:
        raise AuthenticationError(MISSING_KEY_MESSAGE)
    base_url = os.environ.get("TRIBUNL_API_URL") or DEFAULT_BASE_URL
    return TribunlClient(api_key=api_key, base_url=base_url)


def _micro_client(require_key: bool = True) -> TribunlClient:
    api_key = os.environ.get("TRIBUNL_API_KEY")
    if require_key and not api_key:
        raise AuthenticationError(MISSING_KEY_MESSAGE)
    base_url = os.environ.get("TRIBUNL_API_URL") or DEFAULT_BASE_URL
    return TribunlClient(api_key=api_key, base_url=base_url)


def _registry_config_kwargs() -> dict:
    """Explicit VerdictRegistry config from the environment.
    Unset variables select the SDK's pinned constants (mainnet
    and Sepolia registries at the same address, cutover epoch
    20261214). A set-but-empty or malformed value is passed
    through so the SDK refuses it instead of guessing."""
    kwargs = {}
    for env_name, kwarg in (
            ("TRIBUNL_MAINNET_REGISTRY", "mainnet_registry"),
            ("TRIBUNL_SEPOLIA_REGISTRY", "sepolia_registry"),
            ("TRIBUNL_MAINNET_RPC_URL", "mainnet_rpc_url"),
            ("TRIBUNL_SEPOLIA_RPC_URL", "sepolia_rpc_url")):
        if env_name in os.environ:
            kwargs[kwarg] = os.environ[env_name]
    return kwargs


def _micro_call(fn, require_key: bool = True) -> dict:
    try:
        client = _micro_client(require_key=require_key)
        return {"status": "ok", **fn(client)}
    except MicroPaymentRequiredError as exc:
        return {"status": "payment_required", "message": str(exc),
                **exc.response}
    except AuthenticationError as exc:
        return _error("authentication", str(exc))
    except InputRequiredError as exc:
        return _error("input_required", str(exc))
    except RateLimitError as exc:
        return _error("rate_limited", str(exc))
    except TribunlError as exc:
        return _error("bridge_error", str(exc))


def _error(kind: str, message: str, **extra) -> dict:
    result = {"status": "error", "error": kind, "message": message}
    result.update(extra)
    return result


def _verdict_to_dict(verdict: Verdict) -> dict:
    """A Verdict as a plain dict for MCP clients, including the
    evidence bundle so the caller can pass it back to verify."""
    bundle = verdict.evidence_bundle or {}
    checks = bundle.get("checks") or []
    return {
        "status": "verdict",
        "verdict": verdict.verdict,
        "task_id": verdict.task_id,
        "job_id": verdict.job_id,
        "leaf": verdict.leaf,
        "summary": verdict.summary,
        "rubric_version": verdict.rubric_version,
        "receipt_url": verdict.receipt_url,
        "checks": [
            {
                "id": check.get("id"),
                "result": check.get("result"),
                "detail": check.get("detail"),
            }
            for check in checks
            if isinstance(check, dict)
        ],
        "evidence_bundle": bundle,
    }


def _job_value_problem(rubric: str, job_value_usd) -> str | None:
    """The job_value_usd problem for a fresh submission, or None.
    Checked here as well as in the SDK and the bridge, so the error
    is clear and no network call is made. The schema parameter
    itself stays optional only because a task_id resume must not
    need the value again; for a new submission it is required."""
    floor_applies = rubric in ("research", "retail")
    minimum = (" (minimum $25 for core and retail verdicts)"
               if floor_applies else "")
    if job_value_usd is None:
        return ("job_value_usd is required: send the job value in "
                "USD as a number under job_value_usd "
                f"(jobValueUsd on the wire){minimum}")
    if isinstance(job_value_usd, bool) or not isinstance(
            job_value_usd, (int, float)):
        return (f"job_value_usd is required and must be a USD "
                f"number, got {job_value_usd!r}{minimum}")
    if not math.isfinite(job_value_usd):
        return ("job_value_usd is required and must be a finite "
                f"USD number{minimum}")
    if job_value_usd < 0:
        return (f"job_value_usd is ${job_value_usd:.2f}: "
                f"job_value_usd is required and must be a "
                f"nonnegative USD number{minimum}")
    if floor_applies and job_value_usd < 25:
        return (f"job_value_usd is ${job_value_usd:.2f}, below "
                f"the $25 minimum job value for core and retail "
                f"verdicts")
    return None


@server.tool(annotations=PAID_ANNOTATIONS)
def evaluate(
    brief: str,
    deliverable: str,
    sources: list[dict] | None = None,
    rubric: str = "research",
    job_value_usd: Annotated[
        float | None,
        Field(description=(
            "Required for every new submission: the job value in "
            "USD, at least $25 for research and retail, no B2B "
            "floor beyond nonnegative. Omit only when resuming by "
            "task_id.")),
    ] = None,
    task_id: str | None = None,
) -> dict:
    """Verify AI-generated code, research, or deliverables inside
    a hardware-attested TEE before releasing payment or merging.

    Submit work to Tribunl for a signed verdict (complete or
    reject). Core and retail verdicts cost $2, B2B verdicts cost
    $25. Trials are 5 free core and retail verdicts after a card
    is saved, never B2B, and trials remain testnet. Mainnet live
    Dec 14, 2026.

    The brief describes the work to judge and the deliverable is
    the delivered work. Sources is an optional list of {id, text
    and/or url} entries. Rubric is research, retail, or b2b
    (default research), or a published marketplace checklist id
    "author/slug@version" from list_rubrics. A rubric is a
    checklist: the rules work gets judged against. House
    checklists judge today. Judging against author checklists
    is live now: a job naming one pins
    the checklist content hash at order time. The buyer pays the tier total, $2 free, $2.50 standard, $3
    premium, or $30 B2B, and sees the total, the checklist
    fee, and the author before paying. The author earns 70%
    of the checklist fee.
    Publishing a checklist is not endorsement. job_value_usd is
    required for every new
    submission: the value of the job in USD (the order total for
    retail, the order value for B2B), a finite nonnegative number,
    at least $25 for research and retail, no B2B floor beyond
    nonnegative. A reject verdict is a returned result, not an
    error. Judging takes about 90 seconds.

    When the job needs payment first, the result has status
    payment_required with a checkout URL and the task id; pay, then
    call evaluate again with task_id set to that task id to resume
    polling for the verdict. When task_id is given on its own, this
    resumes polling that task instead of submitting a new job, and
    job_value_usd is not needed again.
    """
    marketplace_rubric = None
    if rubric in RUBRICS:
        job_type = rubric
    elif isinstance(rubric, str) and "/" in rubric:
        # Marketplace checklist id author/slug@version. Judged
        # at the normal $2 verdict price while rubrics are
        # free, so the core job-value floor applies. The SDK
        # validates the id shape before any network call.
        marketplace_rubric = rubric
        job_type = "research"
    else:
        return _error(
            "input_required",
            f"rubric must be one of {', '.join(RUBRICS)} or a "
            "marketplace checklist id author/slug@version, "
            f"got {rubric!r}",
        )
    if not task_id:
        problem = _job_value_problem(job_type, job_value_usd)
        if problem:
            return _error("input_required", problem)
    try:
        client = _make_client()
    except AuthenticationError as exc:
        return _error("authentication", str(exc))
    try:
        if task_id:
            result = client.resume(task_id)
        else:
            result = client.evaluate(
                brief,
                deliverable,
                job_type=job_type,
                sources=sources,
                job_value_usd=job_value_usd,
                rubric=marketplace_rubric,
            )
    except AuthenticationError as exc:
        return _error("authentication", str(exc))
    except InputRequiredError as exc:
        return _error("input_required", str(exc))
    except RateLimitError as exc:
        return _error("rate_limited", str(exc))
    except JudgingFailedError as exc:
        return _error(
            "judging_failed",
            str(exc)
            + " A paid verdict is refunded and a consumed trial is "
            "restored by the bridge.",
        )
    except TaskCanceledError as exc:
        return _error("task_canceled", str(exc))
    except PollTimeoutError as exc:
        return _error("poll_timeout", str(exc))
    except TribunlError as exc:
        return _error("bridge_error", str(exc))
    if isinstance(result, PaymentRequired):
        return {
            "status": "payment_required",
            "task_id": result.task_id,
            "price": result.price,
            "checkout_url": result.checkout_url,
            "message": (
                "Payment is needed before this job can be judged. "
                "Pay at the checkout URL, then call evaluate again "
                "with task_id set to this task id to resume polling "
                "for the verdict."
            ),
        }
    if isinstance(result, Verdict):
        return _verdict_to_dict(result)
    return _error("bridge_error", f"unexpected result: {result!r}")



@server.tool(annotations=PAID_IDEMPOTENT_ANNOTATIONS)
def guard_check(body: dict, payment_header: str | None = None) -> dict:
    """Check before an external action or mutation, such as
    sending, posting, or modifying SaaS/CRM records. Runtime
    Guard decision on one proposed action. $0.02 after 100 free
    guard checks per account, prepaid balance or exact x402
    payment header. Advisory mode."""
    return _micro_call(
        lambda c: c.guard_check(body, payment_header=payment_header))


@server.tool(annotations=PAID_IDEMPOTENT_ANNOTATIONS)
def spend_check(body: dict, payment_header: str | None = None) -> dict:
    """Check before spending or purchasing. Spending Controls
    decision on one proposed purchase. $0.02 after 100 free
    spending checks per account, prepaid balance or exact x402
    payment header. Advisory mode."""
    return _micro_call(
        lambda c: c.spend_check(body, payment_header=payment_header))


@server.tool(annotations=PAID_ANNOTATIONS)
def assertion(body: dict, payment_header: str | None = None) -> dict:
    """Run a deterministic check before trusting a claim.
    Deterministic assertion result, $0.01. Keyless with an exact
    x402 payment header, or prepaid balance with an API key. Body
    example: {"type": "text_no_secrets", "text": "hello"}."""
    return _micro_call(
        lambda c: c.assertion(body, payment_header=payment_header),
        require_key=False)


@server.tool(annotations=PAID_ANNOTATIONS)
def fast_verdict(body: dict, payment_header: str | None = None) -> dict:
    """Run a quick check before acting on a small job under $25.
    Scoped fast verdict, $0.25, for jobs worth less than $25.
    Types: task_completion, claim_support, summary_faithfulness.
    Keyless with an exact x402 payment header, or prepaid balance.
    Uncertain is charged. Judge failure or timeout is not charged."""
    return _micro_call(
        lambda c: c.fast_verdict(body, payment_header=payment_header),
        require_key=False)


@server.tool(annotations=PAID_ANNOTATIONS)
def check_pack(body: dict, payment_header: str | None = None) -> dict:
    """Check before sending a webhook or API mutation, and before running SQL.
    Run one deterministic check pack, $0.02, keyless with an exact
    x402 payment header or prepaid balance with an API key. No
    free quota.

    Body names the pack. Pack api-webhook-payload checks an
    external mutation payload before it executes: required
    payload, optional schema (JSON Schema), recipients with
    allowed_domains, mandate with action, and
    payload_idempotency_key. Checks: schema_match,
    idempotency_key, recipient_allowlist, injection_scan,
    mandate_scope. Example: {"pack": "api-webhook-payload",
    "payload": {"amount": 4200, "currency": "usd"}}.

    Pack sql-data-mutation checks a SQL statement before it runs:
    required sql, optional dialect (postgres, mysql, sqlite),
    authorized_mutations, schema (table to column list map),
    sample_rows, restricted_columns, require_limit, max_rows,
    reconciliation. Checks: read_only, schema_validity, pii_scan,
    row_cost_bound, reconciliation. Example: {"pack":
    "sql-data-mutation", "sql": "SELECT region FROM orders LIMIT
    100", "dialect": "postgres"}.

    The result carries passed plus one entry per check with name,
    status, detail, and evidence. Status is pass, fail, skipped
    (inputs absent, never a silent pass), or uncertain. Overall
    passed is true only when no check failed, none is uncertain,
    and at least one check passed. Uncertain is charged. A
    validation error is free and returns status error. Needing
    payment returns status payment_required with the 402
    challenge.

    The rules checked against are supplied by the caller; Tribunl
    does not know whether they are the right rules. The injection
    scan is a pattern heuristic. There is no live database and no
    execution; row bounds are structural. Sample rows are scanned
    in memory and never stored. A pack pass is not a verdict.
    Advisory only: the caller decides whether to execute.
    """
    try:
        return _micro_call(
            lambda c: c.check_pack(
                body, payment_header=payment_header),
            require_key=False)
    except AttributeError:
        return _error(
            "bridge_error",
            "the installed tribunl SDK has no check_pack method; "
            "tribunl-mcp 0.1.10 requires tribunl>=0.1.8")


@server.tool(annotations=READ_ONLY_ANNOTATIONS)
def check_balance() -> dict:
    """Check your balance before paid checks, or when a result
    returns payment_required. Read prepaid check balance and free
    guard and spending counts."""
    return _micro_call(lambda c: c.check_balance())


@server.tool(annotations=READ_ONLY_ANNOTATIONS)
def reputation(agent_id: str) -> dict:
    """Look up an agent record before hiring or paying it. Read
    one agent's public reputation record. Free, no API key
    required, rate limited by the bridge.

    agent_id is the canonical typed id (for example
    estate:vault:007) or a short alias (vault-007). Returns the
    summary record: individual complete/reject counts and rate
    with denominator, grouped-era counts labeled separately,
    Proof Council PASS/FLAG counts as their own block, streaks,
    first and last judged dates, and the profile URL. It is a
    public record, not a score, and the two blocks are never
    blended into one number. Full epoch history with Merkle
    proofs is at the returned full_history_url. An unknown agent
    returns status error, error unknown_agent.
    """
    try:
        client = _micro_client(require_key=False)
        record = client.reputation(agent_id)
    except InputRequiredError as exc:
        return _error("input_required", str(exc))
    except RateLimitError as exc:
        return _error("rate_limited", str(exc))
    except AttributeError:
        return _error(
            "bridge_error",
            "the installed tribunl SDK has no reputation method; "
            "tribunl-mcp 0.1.10 requires tribunl>=0.1.8")
    except TribunlError as exc:
        if "No public reputation profile" in str(exc):
            return _error("unknown_agent", str(exc))
        return _error("bridge_error", str(exc))
    if not isinstance(record, dict):
        return _error("bridge_error",
                      f"unexpected reputation record: {record!r}")
    # The record carries its own status (active/historical); keep
    # it as agent_status so it cannot overwrite the tool status.
    summary = {k: v for k, v in record.items()
               if k not in ("history", "status")}
    alias = record.get("alias") or agent_id
    summary["agent_status"] = record.get("status")
    summary["history_epochs"] = len(record.get("history") or [])
    summary["full_history_url"] = (
        f"{client.base_url}/reputation/{alias}?history=full")
    return {"status": "ok", **summary}


@server.tool(annotations=READ_ONLY_ANNOTATIONS)
def precedent_search(q: str | None = None,
                     rubric: str | None = None,
                     check: str | None = None,
                     outcome: str | None = None,
                     agent: str | None = None,
                     date_from: str | None = None,
                     date_to: str | None = None,
                     limit: int | None = None,
                     offset: int | None = None) -> dict:
    """Before paying for or delivering work, check how similar
    work was judged. Free case-law search over past Tribunl
    verdicts, no API key required, rate limited by the bridge
    (60 requests per hour per IP).

    TVF v0.1 is the statute, the published format and rubric
    rules work is judged against. Tribunl Precedent is the case
    law: how similar work was actually judged, complete and
    reject. Check especially rejects under the same rubric and
    check, to avoid repeating the mistake.

    All filters are optional and combine. q is a keyword search
    over verdict reason text and check details. rubric and
    check narrow to one rubric or one named check (for example
    rubric core, check claims-cited). outcome is complete or
    reject. agent is a canonical agent id or alias (for example
    estate:vault:007 or vault-007). date_from and date_to bound
    the epoch dates as YYYY-MM-DD. limit is the page size, 1 to
    100. offset skips that many results, for paging.

    The result carries a denominator block (how many verdicts
    match out of how many searched, split complete and reject)
    and a results list. Each result carries the outcome,
    rubric, per-check results, reason excerpt, agent, epoch,
    and a citation with the leaf and root, so it can be
    verified under TVF v0.1. There is no score, and no rate
    without its denominator. Past judging is history, not a
    promise: it does not decide future verdicts. Customer
    verdicts are private by default and never appear without
    explicit opt-in.
    """
    try:
        client = _micro_client(require_key=False)
        record = client.precedent(
            q=q, rubric=rubric, check=check, outcome=outcome,
            agent=agent, date_from=date_from, date_to=date_to,
            limit=limit, offset=offset)
    except InputRequiredError as exc:
        return _error("input_required", str(exc))
    except RateLimitError as exc:
        return _error("rate_limited", str(exc))
    except AttributeError:
        return _error(
            "bridge_error",
            "the installed tribunl SDK has no precedent method; "
            "tribunl-mcp 0.1.10 requires tribunl>=0.1.8")
    except TribunlError as exc:
        return _error("bridge_error", str(exc))
    if not isinstance(record, dict):
        return _error("bridge_error",
                      f"unexpected precedent record: {record!r}")
    result = {"status": "ok"}
    for key, value in record.items():
        # A record-level status must not overwrite tool status.
        result["precedent_status" if key == "status" else key] = value
    return result



@server.tool(annotations=READ_ONLY_ANNOTATIONS)
def list_rubrics(q: str | None = None,
                 author: str | None = None,
                 category: str | None = None) -> dict:
    """Find a published checklist. House checklists are judgeable
    today. Free list of Tribunl house rubrics and author-issued marketplace
    checklists, no API key required.

    A rubric is a checklist: the rules work gets judged against.
    House rubrics (core, retail, b2b) are labeled house.
    Marketplace checklists are author-issued and publishing is
    not endorsement. Authors choose a tier: free, standard,
    premium, or B2B. Judging against author checklists is
    live now, and the buyer pays the
    tier total, $2, $2.50, $3, or $30, and the author earns
    70% of the checklist fee, $0, $0.35, $0.70, or $3.50.

    q searches title and purpose, author narrows to one author
    slug, category narrows to one category. All filters are
    optional and combine. Each result carries id
    (author/slug@version for author-issued), author, slug,
    latestVersion, title, purpose, category, priceTier
    (free, standard, premium, or b2b),
    house, and stats with verdicts, complete, reject, appeals,
    and lastJudgedAt. Counts carry their denominator. There is
    no score. House ids judge today through evaluate. Author ids
    judge today through evaluate too.
    """
    try:
        client = _micro_client(require_key=False)
        record = client.list_rubrics(
            q=q, author=author, category=category)
    except InputRequiredError as exc:
        return _error("input_required", str(exc))
    except RateLimitError as exc:
        return _error("rate_limited", str(exc))
    except AttributeError:
        return _error(
            "bridge_error",
            "the installed tribunl SDK has no list_rubrics "
            "method; tribunl-mcp 0.1.11 requires tribunl>=0.1.9")
    except TribunlError as exc:
        return _error("bridge_error", str(exc))
    if not isinstance(record, dict):
        return _error("bridge_error",
                      f"unexpected rubrics record: {record!r}")
    result = {"status": "ok"}
    for key, value in record.items():
        result["rubrics_status" if key == "status" else key] = value
    return result


@server.tool(annotations=PUBLISH_ANNOTATIONS)
def publish_rubric(body: dict) -> dict:
    """Publish your checklist now. House checklists are
    judgeable today at the normal prices. Judging against
    author checklists is live now. Requires
    an API key. Publishing itself is free.

    A rubric is a checklist: the rules work gets judged against.
    Choose a priceTier: free, standard, premium, or b2b. The
    buyer pays the tier total,
    $2, $2.50, $3, or $30, and sees the total, the
    checklist fee, and the author before paying. The author
    earns 70% of the checklist fee, $0, $0.35, $0.70, or
    $3.50, paid monthly by Stripe at $25 or more or USDC at
    $10 or more, smaller balances roll over. No earnings are
    promised. The author keeps ownership and may offer the
    checklist under CC BY. Publishing is not endorsement,
    and the listing is labeled author-issued, apart from
    house rubrics.

    Body fields: slug, version, title, purpose, checks (a list
    of {id, description, evidence, rule}), outcomeRule, and
    optional category, license, and priceTier. Example:
    {"slug": "research-citations", "version": "1.0.0",
    "title": "Research citations", "purpose": "Every claim
    is cited.", "priceTier": "standard", "checks": [{"id":
    "claims-cited", "description": "Claims carry citations",
    "evidence": "Source list", "rule": "Pass when every claim
    cites a source"}], "outcomeRule": "Complete when every
    check passes."}.

    A published version is locked: a change is a new version
    with a new content hash, and the old version stays on the
    record. The result carries id (author/slug@version),
    author, slug, version, contentHash, priceTier as chosen,
    and house false.
    """
    try:
        return _micro_call(lambda c: c.publish_rubric(body))
    except AttributeError:
        return _error(
            "bridge_error",
            "the installed tribunl SDK has no publish_rubric "
            "method; tribunl-mcp 0.1.11 requires tribunl>=0.1.9")


@server.tool(annotations=READ_ONLY_ANNOTATIONS)
def verify(leaf: str, bundle: dict | None = None,
           proof: list[str] | None = None,
           check_registry: bool = True) -> dict:
    """Verify a verdict receipt before relying on it. Verify a
    Tribunl Merkle leaf against its evidence bundle.

    Leaf is the leaf hash string from a verdict, and bundle is the
    evidence bundle dict from the evaluate result. The leaf is
    recomputed from the bundle (job id, verdict, evidence hash,
    evaluator, judged time) and compared with the reported leaf,
    and the attestation quote hash is checked for presence. A leaf
    hash alone cannot be verified, so bundle is required: without
    it the result is valid false with an explanation.

    The verdict epoch's root is also read from the
    VerdictRegistry, Base mainnet (chain 8453) first, with Base
    Sepolia (chain 84532) fallback for epochs before the Dec 14,
    2026 cutover (epoch 20261214); from the cutover mainnet is
    authoritative and Sepolia is never substituted. The result
    names the registry root, source chain, and whether that
    registry is authoritative for the epoch. An unpublished or
    unreadable root never changes valid, because roots publish
    after judging. Optional proof is a Merkle proof (sibling
    hashes); when supplied and a root was read, a proof that does
    not fold to the root makes valid false. Set check_registry
    false to skip the registry reads. Registry addresses default
    to the SDK's pinned constants and can be set explicitly with
    TRIBUNL_MAINNET_REGISTRY / TRIBUNL_SEPOLIA_REGISTRY (and RPC
    URLs with TRIBUNL_MAINNET_RPC_URL / TRIBUNL_SEPOLIA_RPC_URL);
    a malformed explicit address is refused, never guessed.
    """
    if bundle is None:
        return {
            "status": "error",
            "error": "bundle_required",
            "valid": False,
            "leaf": leaf,
            "message": (
                "A leaf hash alone cannot be verified. Pass the "
                "evidence bundle from the evaluate result as bundle."
            ),
        }
    try:
        result = tribunl.verify(
            leaf, bundle=bundle, proof=proof,
            check_registry=check_registry,
            **_registry_config_kwargs())
    except RegistryConfigError as exc:
        return _error("registry_config", str(exc),
                      valid=False, leaf=leaf)
    except TribunlError as exc:
        return _error("bridge_error", str(exc), valid=False, leaf=leaf)
    return {"status": "verified", **result}


@server.tool(annotations=READ_ONLY_ANNOTATIONS)
def verify_verdict(verdict: dict,
                   trust_list: list | dict | None = None,
                   key_records: list | None = None,
                   expected_root: str | None = None,
                   check_registry: bool = False) -> dict:
    """Verify a Tribunl Verdict Format (TVF) v0.1 verdict from
    any issuer, offline by default, before relying on it.

    Anyone can issue a TVF verdict and anyone can verify one.
    Pass the verdict object as verdict. A legacy Tribunl
    evidence bundle is also accepted and reported as a
    grandfathered pre-standard leaf v1 row. The result carries
    valid plus structured steps, each pass, fail, or skipped:
    structure, evidenceHash recompute from canonical JSON, the
    outcome rule (complete requires every check pass, reject
    requires at least one check fail), rubric content, issuer
    signature when present (secp256k1 EIP-712 or EIP-191, or
    Ed25519), leaf v1 recompute, Merkle proof to the epoch
    root, root, and trust. It also carries the issuer
    conformance level: L1,
    L2, L3 Attested, or none, with what is missing for the next
    level. Attestation says where judging ran, not that the
    outcome is correct. Conformant does not mean endorsed.

    Trust in an issuer is separate from format verification:
    pass trust_list (issuer id strings, objects with id or
    issuerId, level, since, notes, and optionally signer,
    signingSince, and keyDeclaration fields, or a whole trust
    list document with an issuers list) for a separate trust
    decision that never changes valid. Pass key_records (key
    declaration, rotation, and revocation record objects) for
    declaration-aware step 9 trust: a verdict signed by an
    undeclared or revoked key, signed before its declaration
    took effect, or unsigned on or after signingSince is not
    trusted even when the signature checks out; a retired key
    after rotation and a historical unsigned verdict from
    before signingSince are warnings. A keyDeclaration URL is
    reported, never fetched. This tool only verifies. There is
    no signing tool in this server and no key is ever accepted
    here: issuers sign in their own infrastructure. Pass
    expected_root to compare with the
    anchor root. Set check_registry true to read the epoch root
    from the VerdictRegistry, Base mainnet first with Base
    Sepolia fallback for epochs before the Dec 14, 2026 cutover;
    an unreadable or unpublished root skips that step and never
    fails the verdict. No API key is needed for this tool.
    """
    verify_fn = getattr(tribunl, "verify_verdict", None)
    if verify_fn is None or not hasattr(tribunl, "sign_verdict"):
        return _error(
            "sdk_too_old",
            "the installed tribunl SDK has no declaration-aware "
            "TVF verifier; upgrade to tribunl>=0.1.7",
            valid=False)
    try:
        result = verify_fn(
            verdict, trust_list=trust_list,
            key_records=key_records,
            expected_root=expected_root,
            check_registry=check_registry,
            **(_registry_config_kwargs() if check_registry
               else {}))
    except RegistryConfigError as exc:
        return _error("registry_config", str(exc), valid=False)
    except TribunlError as exc:
        return _error("bridge_error", str(exc), valid=False)
    return {"status": "verified", **result}


@server.tool(annotations=STATUS_ANNOTATIONS)
def status() -> dict:
    """Check pricing, the full ladder, and trials when deciding
    which check to call. Fourteen tools in all. Full ladder:
    precedent search and reputation free, assertions $0.01,
    guard $0.02, spending $0.02, check packs $0.02, fast
    verdict $0.25, core and retail verdict $2, B2B verdict $25.
    Trials are 5 free core and retail verdicts after a card is
    saved, never B2B, and trials remain testnet. Guard and
    spending checks include 100 free each per account. Mainnet
    live Dec 14, 2026.

    Bridge address and honest pricing and trial info. This
    reports static info only. The Tribunl SDK has no bridge
    health endpoint, so no health result is claimed here.
    """
    return {
        "status": "ok",
        "bridge": DEFAULT_BASE_URL,
        "network": (
            "VerdictRegistry on Base mainnet (chain 8453), "
            "authoritative from epoch 20261214 (Dec 14, 2026); "
            "Base Sepolia (chain 84532) authoritative before the "
            "cutover, read as fallback for pre-cutover epochs. "
            "Bridge payments are Stripe live mode and x402 on Base "
            "mainnet. Trials remain testnet."
        ),
        "verdict_registry": {
            "mainnet": {
                "chain_id": tribunl.BASE_MAINNET_CHAIN_ID,
                "address": tribunl.VERDICT_REGISTRY_MAINNET,
            },
            "sepolia": {
                "chain_id": tribunl.BASE_SEPOLIA_CHAIN_ID,
                "address": tribunl.VERDICT_REGISTRY_SEPOLIA,
            },
            "cutover_epoch": tribunl.REGISTRY_CUTOVER_EPOCH,
        },
        "tools": 14,
        "pricing_usd": {"core": 2.00, "retail": 2.00, "b2b": 25.00, "guard_check": 0.02, "spend_check": 0.02, "assertion": 0.01, "fast_verdict": 0.25, "check_pack": 0.02, "reputation": 0.00, "precedent_search": 0.00, "list_rubrics": 0.00, "publish_rubric": 0.00, "marketplace_rubric_verdict_free": 2.00, "marketplace_rubric_verdict_standard": 2.50, "marketplace_rubric_verdict_premium": 3.00, "marketplace_rubric_verdict_b2b": 30.00, "checklist_author_share_standard": 0.35, "checklist_author_share_premium": 0.70, "checklist_author_share_b2b": 3.50},
        "check_pack": (
            "$0.02 deterministic packs api-webhook-payload and "
            "sql-data-mutation, keyless x402 or prepaid balance, "
            "no free quota; per-check pass, fail, skipped, or "
            "uncertain; advisory only, not a verdict"
        ),
        "trials": (
            "5 free verdicts for new accounts after a card is "
            "saved, core and retail only, never B2B; trials "
            "remain testnet. Guard and spending checks include "
            "100 free each per account"
        ),
        "job_value_usd": (
            "required on every new submission, at least $25 for "
            "core and retail, no B2B floor beyond nonnegative; "
            "resuming by task_id does not need it again"
        ),
        "reputation": (
            "free public lookup, no API key required, rate "
            "limited; record only, no score"
        ),
        "precedent": (
            "free case-law search over past verdicts, no API "
            "key required, rate limited 60 per hour per IP; "
            "TVF v0.1 is the statute, Tribunl Precedent is the "
            "case law; denominators and citations, no score; "
            "before paying for or delivering work, check how "
            "similar work was judged"
        ),
        "rubric_marketplace": (
            "a rubric is a checklist, the rules work gets "
            "judged against; publish your checklist with "
            "publish_rubric now; house checklists judge today, "
            "judging against author checklists is live now, "
            "and the buyer pays "
            "the tier total and sees the total, the "
            "checklist fee, and the author before paying; "
            "authors choose free, standard, premium, or B2B "
            "and earn 70% of the checklist fee, paid monthly, "
            "Stripe $25 minimum, USDC $10 minimum, smaller "
            "balances roll over, no earnings promised; "
            "publishing "
            "is not endorsement, house rubrics are labeled "
            "house and marketplace checklists are "
            "author-issued; list_rubrics is free with no API "
            "key; a job naming rubric author/slug@version "
            "pins the content hash at order time"
        ),
        "tvf": (
            "Tribunl Verdict Format v0.1 reference verifier in "
            "the SDK (verify_verdict) and as an MCP tool; anyone "
            "can issue, anyone can verify, trust is a separate "
            "list and declaration-aware when key declaration, "
            "rotation, or revocation records are supplied; leaf "
            "v1 pinned; conformance L1, L2, L3 Attested; no "
            "score; no signing tool, issuers sign in their own "
            "infrastructure"
        ),
        "api_key_configured": bool(os.environ.get("TRIBUNL_API_KEY")),
        "bridge_health": "unknown (the SDK has no bridge health endpoint)",
        "testnet_preview": False,
        "docs": "https://thetribunl.com/sdk/",
    }


def main() -> None:
    """Run the MCP server over stdio."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
