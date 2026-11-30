"""Keep the three invoice-workflow MCP definitions before model handoff.

Pure local selection: no network, model, wallet, payment or tool execution.
Preserve complete selected tool definitions, including all schemas/annotations.
The full catalog still has to be obtained by the caller's MCP client.
"""
from __future__ import annotations

import copy
import json

INVOICE_TOOLS = (
    "prepare_invoice_to_pay_eu",
    "invoice_to_pay_dossier_eu",
    "verify_compliance_receipt",
)
MAX_TOOLS = 200


class ToolsetError(ValueError):
    """Catalog cannot supply an unambiguous, complete invoice toolset."""


def select_invoice_tools(catalog: dict) -> dict:
    """Accept one complete tools/list result and return only its three definitions.

    Paid-tool visibility never grants spending authority. This function does not
    validate a merchant, a live payment requirement or a business decision.
    """
    if not isinstance(catalog, dict) or not isinstance(catalog.get("tools"), list):
        raise ToolsetError("Expected a tools/list result object.")
    if "nextCursor" in catalog and catalog["nextCursor"] is not None:
        raise ToolsetError("Complete all catalog pages before selecting tools.")
    tools = catalog["tools"]
    if not tools or len(tools) > MAX_TOOLS:
        raise ToolsetError("Catalog tool count is outside this example's bounds.")
    try:
        # Reject non-JSON/non-finite inputs rather than passing them to a model.
        json.dumps(catalog, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ToolsetError("Catalog must contain finite JSON data.") from None
    by_name = {}
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"]:
            raise ToolsetError("Every catalog tool needs a non-empty name.")
        if tool["name"] in by_name:
            raise ToolsetError("Duplicate tool names are ambiguous.")
        by_name[tool["name"]] = tool
    selected = []
    for name in INVOICE_TOOLS:
        if name not in by_name:
            raise ToolsetError("A required invoice tool is missing.")
        tool = by_name[name]
        schema = tool.get("inputSchema")
        if (not isinstance(tool.get("description"), str) or not tool["description"].strip()
                or not isinstance(schema, dict) or schema.get("type") != "object"):
            raise ToolsetError("Invoice tool description or input schema is missing.")
        selected.append(copy.deepcopy(tool))
    # Do not include unrelated server prose or transport metadata in this view.
    return {"tools": selected}


def size_summary(catalog: dict) -> dict:
    """Exact compact UTF-8 byte counts, not tokenizer or billing estimates."""
    selected = select_invoice_tools(catalog)
    def encode(obj):
        return json.dumps(obj, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8")

    full_bytes = len(encode({"tools": catalog["tools"]}))
    selected_bytes = len(encode(selected))
    return {"catalog_tools": len(catalog["tools"]), "selected_tools": len(selected["tools"]),
            "catalog_compact_utf8_bytes": full_bytes,
            "selected_compact_utf8_bytes": selected_bytes,
            "reduction_percent": round(100 * (full_bytes - selected_bytes) / full_bytes, 2),
            "measurement": "compact UTF-8 JSON; not model tokens or cost",
            "catalog_network_download_reduced": False,
            "payment_authorized": False}
