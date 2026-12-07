# Connect MCP results to the invoice evidence guard

The optional [invoice adapter](../integrations/invoice_guard/README.md) expects
`Reply(payload, status_code, is_error)`. The buyer's MCP transport must preserve
tool errors and structured data when constructing that reply. A completed HTTP
exchange, a payment requirement or text saying "success" is insufficient.

The [pure conversion helper](../integrations/invoice_guard/mcp_result.py) handles
that small boundary. It makes no MCP call, payment, model request or retry.
It does not replace the buyer's authorized transport or the adapter's issuer,
signature, input-binding, freshness and decision checks.

## Use a resolved SDK result

Inside your existing authorized transport's `precheck` or `purchase` implementation:

```python
from integrations.invoice_guard.mcp_result import reply_from_mcp_result

# sdk_result is the resolved CallToolResult from your existing MCP client.
# No call is made by this conversion; the buyer supplies the transport separately.
reply = reply_from_mcp_result(
    sdk_result.model_dump(by_alias=True, exclude_none=True, mode="json")
)
# Return reply to InvoiceGuard; do not infer approval or a settlement from it.
```

The documented serialization was checked locally with `mcp==2.0.0` and a synthetic
SDK result on 7 December 2026, without making a network or paid call. Other SDKs
can pass the equivalent decoded `tools/call` **result object**, with the MCP field
names `structuredContent` and `isError`. Do not pass an entire JSON-RPC envelope,
a task handle, an HTTP response or a text block to this helper. Protocol errors,
timeouts and incomplete task results must remain errors in your transport.

If handling raw HTTP instead of a resolved SDK result, supply the real status as
`http_status=...`; a non-200 status produces an error reply with no payload. The
default 200 is a normalization for an already resolved tool result, not a way to
override a failed HTTP request. The transport must enforce HTTP response-size
limits and deadlines before parsing; this helper does not implement a transport.

## What survives conversion

The [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
defines structured result objects and a separate tool-error flag. This invoice
integration intentionally requires structured results even though MCP also permits
unstructured tools.

| Received result | This integration does |
|---|---|
| `isError: true`, including a conflicting valid-looking dossier | Returns an error with an empty payload |
| Non-boolean `isError` such as `"false"` or `0` | Rejects the result |
| Missing `isError` | Uses MCP's no-declared-error default, then still requires structured data |
| Text-only result, even if its text contains valid-looking JSON | Rejects it; no text-to-dossier fallback |
| Nonempty `structuredContent` object | Copies finite JSON data, up to 1,000,000 compact UTF-8 bytes, for subsequent guard validation |
| JSON-RPC error/envelope, missing data or unsupported task handle | Rejects it |

Content text, resource links and returned instructions are not used to approve or
purchase anything. Error payloads are discarded. Malformed input produces fixed
local errors without embedding remote prose or document contents.

A structured x402 challenge is still not an invoice dossier. In the adapter it
fails the required signed-receipt/contract checks. An otherwise complete dossier
with an invalid signature also remains on hold. The helper does not establish
that settlement occurred, which a buyer/operator must reconcile through its
authorized transport and records. Missing settlement evidence is not repaired by
retrying a purchase.

The existing journal records the purchase attempt before calling the transport.
After an error or uncertain delivery, a second evaluation of identical input
stops for reconciliation. A valid cached dossier can be reused. Advancing to
`ready_for_buyer_approval` enters only the buyer's existing approval stage;
`ready_to_pay` remains false.

## Runnable offline cases

From a reviewed checkout, using Python 3.10+ and its standard library:

```sh
python3 -m unittest integrations.invoice_guard.test_mcp_result -v
```

Nine tests exercise actual result conversion plus the existing guard and journal:
synthetic approval-stage handoff/cache reuse, tool/HTTP/RPC errors, payment
requirements, text-only output, malformed JSON values, size limits and invalid
signatures. The signature fixture is explicitly test-only HMAC; the production
adapter still requires an issuer-pinned cryptographic verifier. These are offline
integration checks, not a live paid end-to-end or legal certification.
