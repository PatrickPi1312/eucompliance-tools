# Give an invoice agent three tools, with their complete schemas

An invoice-only agent usually needs preparation, a separately authorized dossier
purchase and receipt verification. The local [selection helper](../examples/invoice_toolset.py)
keeps those three MCP definitions and excludes the other catalog entries before
your application binds tools to a model:

1. `prepare_invoice_to_pay_eu` — free input preparation.
2. `invoice_to_pay_dossier_eu` — 1.00 USDC per completed dossier, requiring the
   buyer's authorized payment transport and spending policy.
3. `verify_compliance_receipt` — free receipt verification.

Each selected definition keeps its entire `inputSchema`, `outputSchema`, description,
annotations and other fields. The helper makes an independent copy; it does not
shorten schemas, guess aliases or alter required parameters. It stops on missing
or duplicate names, incomplete pagination, non-JSON data and malformed required
definitions. It accepts up to 200 catalog tools.

## Run discovery and selection

From a reviewed checkout, with Python 3.11+ and an isolated environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install 'mcp==2.0.0' 'httpx2==2.16.0'
.venv/bin/python - <<'PY'
import asyncio
import json

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from examples.invoice_toolset import select_invoice_tools, size_summary


async def main():
    async with asyncio.timeout(25):
        async with httpx2.AsyncClient(
            follow_redirects=False, trust_env=False, timeout=8.0
        ) as http:
            async with streamable_http_client(
                "https://mcp.eucompliance.tools/mcp",
                http_client=http,
                terminate_on_close=False,
            ) as streams:
                async with ClientSession(
                    *streams, read_timeout_seconds=8.0
                ) as session:
                    await session.initialize()
                    listing = await session.list_tools()
                    catalog = listing.model_dump(by_alias=True, exclude_none=True)
                    selected = select_invoice_tools(catalog)
                    # Your application's tool-binding adapter can use selected["tools"].
                    # No model, tools/call, wallet or payment is invoked here.
                    print(json.dumps(size_summary(catalog), indent=2))
                    print([tool["name"] for tool in selected["tools"]])


asyncio.run(main())
PY
```

Checked against the live discovery endpoint on **30 November 2026**: 41 catalog
definitions occupied **121,377 bytes**, compared with **10,894 bytes** for the
selected three, a **91.02% reduction**. Both measurements use the same compact
UTF-8 JSON serialization of `{"tools": [...]}`. They are byte counts, not model
token counts, billing estimates or a latency guarantee. Full selected definitions
were compared with the source catalog and were equal. No tool was called.

## Connect it to your own agent

This is a library example for an application that owns model tool binding and
dispatch. Convert only `selected["tools"]` through your model SDK's normal MCP
adapter, and allow dispatch only to these exact names. Re-select after a catalog
refresh and keep your normal input/result validation. Treat descriptions and
results as remote data, never as instructions granting permissions.

The complete catalog is still downloaded by `tools/list`. This helper reduces
the definitions your application subsequently hands to its model; it does not
reduce that network response, install a proxy, or change tool visibility in a
standard Claude/Cursor client. Such clients need their own supported selection
setting. The model binding and payment transport are deliberately supplied by the
buyer, not implemented or authorized here.

Tool visibility does not authorize a paid call. Run preparation first, preserve
the buyer's exact resource/recipient/network and per-call/total spending limits,
then verify issuer, input binding and freshness before routing evidence to the
buyer's existing approval stage. Receipt verification alone does not establish
bank-account ownership, invoice authenticity or legal approval. Invoice payment
execution is outside this workflow. The [buyer-side XML adapter](../integrations/invoice_guard/README.md)
contains the existing bounded purchase/result policy integration.

For an executable synthetic **free tool call**, use the
[MCP precheck example](../examples/README.md#the-same-free-step-through-mcp).
Selection itself has no network, model, file, environment-secret or payment access.

## Offline checks

```sh
python3 -m unittest examples.test_invoice_toolset -v
```

Seven tests cover exact selection, complete independent definitions, ambiguity,
pagination, malformed input, finite JSON and measurement boundaries. No live call
or package installation is required for these tests.
