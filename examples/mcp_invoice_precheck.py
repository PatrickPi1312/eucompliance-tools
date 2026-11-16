#!/usr/bin/env python3
"""Run a free, synthetic Invoice Guard preparation over MCP; never pay."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

if __package__:
    from .invoice_precheck import PrecheckError, summarize_precheck, synthetic_request
else:
    from invoice_precheck import PrecheckError, summarize_precheck, synthetic_request

MCP_URL = "https://mcp.eucompliance.tools/mcp"
FREE_TOOL = "prepare_invoice_to_pay_eu"


def request_guard(body):
    """Block redirects, credentials and all but the fixed demo RPCs before I/O."""
    called = False

    async def guard(request):
        nonlocal called
        if request.method != "POST" or str(request.url) != MCP_URL:
            raise PrecheckError("Unexpected MCP destination or method.")
        if {"authorization", "proxy-authorization", "cookie", "x-api-key", "x-payment",
            "payment-signature"}.intersection(request.headers.keys()):
            raise PrecheckError("Credential or payment header refused.")
        try:
            payload = json.loads(request.content)
        except (ValueError, UnicodeError):
            raise PrecheckError("Invalid MCP request.") from None
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
            raise PrecheckError("Unexpected MCP request shape.")
        method = payload.get("method")
        params = payload.get("params", {})
        if method in ("initialize", "notifications/initialized", "tools/list"):
            return
        if (method != "tools/call" or called or not isinstance(params, dict)
                or params.get("name") != FREE_TOOL or params.get("arguments") != body
                or set(params) - {"name", "arguments", "_meta"}
                or ("_meta" in params and params["_meta"] != {})):
            raise PrecheckError("Only one fixed synthetic free tool call is allowed.")
        called = True

    return guard


async def check(*, missing_trusted_payee=False):
    body = synthetic_request(missing_trusted_payee=missing_trusted_payee)
    async with asyncio.timeout(20):
        async with httpx2.AsyncClient(follow_redirects=False, trust_env=False,
                                      timeout=8.0, event_hooks={"request": [request_guard(body)]}) as http:
            async with streamable_http_client(MCP_URL, http_client=http, terminate_on_close=False) as streams:
                async with ClientSession(*streams, read_timeout_seconds=8.0) as session:
                    await session.initialize()
                    # Inspect schemas locally; never pass the 41-tool catalog into a model.
                    listing = await session.list_tools()
                    matches = [tool for tool in listing.tools if tool.name == FREE_TOOL]
                    if len(matches) != 1 or listing.next_cursor is not None:
                        raise PrecheckError("Expected one free-tool definition in the current catalog.")
                    reply = await session.call_tool(FREE_TOOL, arguments=body)
                    if reply.is_error or not isinstance(reply.structured_content, dict):
                        raise PrecheckError("MCP tool error or missing structured content.")
                    if reply.structured_content.get("price") != "free":
                        raise PrecheckError("Free result not confirmed.")
                    return summarize_precheck(reply.structured_content, body)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--missing-trusted-payee", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = asyncio.run(check(missing_trusted_payee=args.missing_trusted_payee))
    except Exception:
        # Do not print untrusted server/tool error bodies or retry.
        print("Free synthetic MCP preparation failed; no paid retry.", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
