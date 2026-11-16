"""Offline guard tests; no client sends network traffic."""
import unittest

try:
    from . import mcp_invoice_precheck as demo
except ModuleNotFoundError as exc:
    if exc.name not in {"mcp", "httpx2"}:
        raise
    demo = None


@unittest.skipIf(demo is None, "optional MCP SDK 2.0.0 not installed")
class RequestGuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.body = demo.synthetic_request()
        self.guard = demo.request_guard(self.body)

    def request(self, rpc="tools/call", params=None, *, url=None, method="POST", headers=None):
        if params is None:
            params = {"name": demo.FREE_TOOL, "arguments": self.body, "_meta": {}}
        return demo.httpx2.Request(method, url or demo.MCP_URL, headers=headers,
                                   json={"jsonrpc": "2.0", "method": rpc, "params": params})

    async def test_allows_handshake_listing_and_one_free_call(self):
        for method in ("initialize", "notifications/initialized", "tools/list"):
            await self.guard(self.request(method, {}))
        await self.guard(self.request())
        with self.assertRaises(demo.PrecheckError):
            await self.guard(self.request())

    async def test_blocks_paid_other_method_and_modified_arguments(self):
        for request in (self.request(params={"name": "invoice_to_pay_dossier_eu", "arguments": self.body}),
                        self.request("resources/read", {"uri":"https://other.invalid"}),
                        self.request(params={"name": demo.FREE_TOOL, "arguments": {}}),
                        self.request(params={"name": demo.FREE_TOOL, "arguments": self.body,
                                             "_meta": {"payment": "not-allowed"}})):
            with self.assertRaises(demo.PrecheckError):
                await self.guard(request)

    async def test_blocks_redirect_target_and_credential_headers(self):
        for request in (self.request(url="https://other.invalid/mcp"), self.request(method="GET"),
                        self.request(headers={"Authorization": "fake"}),
                        self.request(headers={"PAYMENT-SIGNATURE": "fake"}),
                        self.request(headers={"X-PAYMENT": "fake"}),
                        self.request(headers={"Cookie": "synthetic=1"})):
            with self.assertRaises(demo.PrecheckError):
                await self.guard(request)

    async def test_rejects_non_object_request(self):
        with self.assertRaises(demo.PrecheckError):
            await self.guard(demo.httpx2.Request("POST", demo.MCP_URL, json=[]))
