"""Tribunl MCP server (stdio).

Three tools, all backed by the Tribunl Python SDK (`tribunl` on
PyPI), which wraps the live A2A bridge at
https://a2a.thetribunl.com:

- evaluate: submit work for a signed verdict (complete or reject).
- verify: verify a Merkle leaf against its evidence bundle.
- status: bridge address plus honest static pricing and trial info.

Auth is the TRIBUNL_API_KEY environment variable only. The key
value is never logged or printed. API keys are issued by hand for
now; ask for one at https://thetribunl.com/sdk/.

Testnet preview. Core and retail verdicts cost $2.00, B2B verdicts
cost $25.00. Trials cover core and retail only, never B2B.

Run: `tribunl-mcp` or `python -m tribunl_mcp` (stdio transport).
"""

from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer

import tribunl
from tribunl import (
    AuthenticationError,
    InputRequiredError,
    JudgingFailedError,
    PaymentRequired,
    PollTimeoutError,
    RateLimitError,
    TaskCanceledError,
    TribunlClient,
    TribunlError,
    Verdict,
)
from tribunl_mcp import __version__

DEFAULT_BASE_URL = tribunl.DEFAULT_BASE_URL

RUBRICS = ("research", "retail", "b2b")

MISSING_KEY_MESSAGE = (
    "No Tribunl API key is set. Set the TRIBUNL_API_KEY "
    "environment variable. API keys are issued by hand for now, "
    "ask for one at https://thetribunl.com/sdk/."
)

server = MCPServer(
    name="tribunl",
    version=__version__,
    instructions=(
        "Tribunl, the trust layer for AI. Submit work for a signed "
        "verdict (evaluate), verify a Merkle leaf against its "
        "evidence bundle (verify), or read bridge and pricing info "
        "(status). Testnet preview: core and retail verdicts cost "
        "$2.00, B2B verdicts cost $25.00, new accounts get 5 free "
        "verdicts for core and retail only."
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


@server.tool()
def evaluate(
    brief: str,
    deliverable: str,
    sources: list[dict] | None = None,
    rubric: str = "research",
    task_id: str | None = None,
) -> dict:
    """Submit work to Tribunl for a signed verdict.

    The brief describes the work to judge and the deliverable is
    the delivered work. Sources is an optional list of {id, text
    and/or url} entries. Rubric is research, retail, or b2b
    (default research). A reject verdict is a returned result, not
    an error. Judging takes about 90 seconds.

    When the job needs payment first, the result has status
    payment_required with a checkout URL and the task id; pay, then
    call evaluate again with task_id set to that task id to resume
    polling for the verdict. When task_id is given on its own, this
    resumes polling that task instead of submitting a new job.
    """
    if rubric not in RUBRICS:
        return _error(
            "input_required",
            f"rubric must be one of {', '.join(RUBRICS)}, "
            f"got {rubric!r}",
        )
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
                job_type=rubric,
                sources=sources,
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


@server.tool()
def verify(leaf: str, bundle: dict | None = None) -> dict:
    """Verify a Tribunl Merkle leaf against its evidence bundle.

    Leaf is the leaf hash string from a verdict, and bundle is the
    evidence bundle dict from the evaluate result. The leaf is
    recomputed from the bundle (job id, verdict, evidence hash,
    evaluator, judged time) and compared with the reported leaf,
    and the attestation quote hash is checked for presence. A leaf
    hash alone cannot be verified, so bundle is required: without
    it the result is valid false with an explanation.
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
        result = tribunl.verify(leaf, bundle=bundle)
    except TribunlError as exc:
        return _error("bridge_error", str(exc), valid=False, leaf=leaf)
    return {"status": "verified", **result}


@server.tool()
def status() -> dict:
    """Bridge address and honest pricing and trial info.

    This reports static info only. The Tribunl SDK has no bridge
    health endpoint, so no health result is claimed here.
    """
    return {
        "status": "ok",
        "bridge": DEFAULT_BASE_URL,
        "network": "Base Sepolia testnet",
        "pricing_usd": {"core": 2.00, "retail": 2.00, "b2b": 25.00},
        "trials": (
            "5 free verdicts for new accounts, core and retail "
            "only, never B2B"
        ),
        "api_key_configured": bool(os.environ.get("TRIBUNL_API_KEY")),
        "bridge_health": "unknown (the SDK has no bridge health endpoint)",
        "testnet_preview": True,
        "docs": "https://thetribunl.com/sdk/",
    }


def main() -> None:
    """Run the MCP server over stdio."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
