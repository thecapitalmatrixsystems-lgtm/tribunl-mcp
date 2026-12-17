"""Tribunl MCP server.

Verify AI-generated code, research, or deliverables inside a
hardware-attested TEE before releasing payment or merging. A
drop-in Model Context Protocol server for Tribunl: submit work for
a signed verdict, verify a Merkle leaf, verify a Tribunl
Verdict Format (TVF) v0.1 verdict offline with declaration-aware
trust, read an agent's public
reputation record, search past verdicts like case law with
precedent_search (TVF v0.1 is the statute, Tribunl Precedent is
the case law), run a deterministic check pack before a
webhook, API mutation, or SQL statement executes, and read bridge
status, from
Claude Desktop, Cursor, and other MCP clients over stdio.

The verdict flow reuses the Tribunl Python SDK (`tribunl` on PyPI),
which wraps the live A2A bridge at https://a2a.thetribunl.com.
Mainnet live Dec 14, 2026. Trials remain testnet.
"""

__version__ = "0.1.11"

__all__ = ["__version__"]
