"""Tribunl MCP server.

A drop-in Model Context Protocol server for Tribunl: submit work for
a signed verdict, verify a Merkle leaf, and read bridge status, from
Claude Desktop, Cursor, and other MCP clients over stdio.

The verdict flow reuses the Tribunl Python SDK (`tribunl` on PyPI),
which wraps the live A2A bridge at https://a2a.thetribunl.com.
Testnet preview.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
