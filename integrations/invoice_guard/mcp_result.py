"""Translate a resolved MCP tool result for the existing invoice evidence guard.

No calls, text-JSON fallback, payment implementation, retry or receipt approval.
The caller supplies decoded result data, not a JSON-RPC response envelope.
"""
from __future__ import annotations

import json

from .adapter import Reply

MAX_PAYLOAD_BYTES = 1_000_000


class MCPResultRejected(ValueError):
    """Fixed local reason; never includes remote prose or document contents."""


def reply_from_mcp_result(result: dict, *, http_status: int = 200) -> Reply:
    """Preserve transport/tool errors; copy structured data for guard validation.

    MCP permits absent isError, meaning no declared tool error. That default is
    not evidence of delivery: the InvoiceGuard must still verify the complete
    signed dossier, issuer, request binding, policy and freshness.
    """
    if type(http_status) is not int or not 100 <= http_status <= 599:
        raise MCPResultRejected("INVALID_HTTP_STATUS")
    if http_status != 200:
        return Reply({}, status_code=http_status, is_error=True)
    if not isinstance(result, dict) or any(key in result for key in ("jsonrpc", "result", "error")):
        raise MCPResultRejected("MCP_TOOL_RESULT_REQUIRED")
    is_error = result.get("isError", False)
    if type(is_error) is not bool:
        raise MCPResultRejected("INVALID_MCP_ERROR_FLAG")
    if is_error:
        # Never pass error prose, payment instructions or a conflicting dossier.
        return Reply({}, status_code=http_status, is_error=True)
    payload = result.get("structuredContent")
    if not isinstance(payload, dict) or not payload:
        raise MCPResultRejected("STRUCTURED_CONTENT_REQUIRED")
    try:
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_PAYLOAD_BYTES:
            raise MCPResultRejected("STRUCTURED_CONTENT_TOO_LARGE")
        copied = json.loads(encoded)
        if copied != payload:
            # Do not silently coerce non-JSON dictionary keys/tuples from a caller.
            raise MCPResultRejected("INVALID_STRUCTURED_JSON")
    except (TypeError, ValueError, RecursionError, UnicodeError) as error:
        if isinstance(error, MCPResultRejected):
            raise
        raise MCPResultRejected("INVALID_STRUCTURED_JSON") from None
    return Reply(copied, status_code=http_status, is_error=False)
