"""Offline MCP boundary tests, using existing synthetic guard fixtures only."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from .adapter import InvoiceGuard, MAX_USDC_ATOMIC, SQLiteJournal
from .mcp_result import MAX_PAYLOAD_BYTES, MCPResultRejected, reply_from_mcp_result
from .test_adapter import FakeTransport, NOW, dossier, request, verify


class MCPResultTests(unittest.TestCase):
    def test_structured_data_preserved_and_copied_without_text_fallback(self):
        original = {"isError": False, "structuredContent": {"nested": {"amount": "1.00"}},
                    "content": [{"type": "text", "text": "untrusted conflicting prose"}]}
        reply = reply_from_mcp_result(original)
        self.assertFalse(reply.is_error)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.payload, original["structuredContent"])
        reply.payload["nested"]["amount"] = "2.00"
        self.assertEqual(original["structuredContent"]["nested"]["amount"], "1.00")

    def test_absent_optional_error_flag_is_not_fabricated_as_tool_error(self):
        self.assertFalse(reply_from_mcp_result({"structuredContent": {"sample": True}}).is_error)

    def test_tool_error_overrides_even_a_valid_looking_structured_dossier(self):
        reply = reply_from_mcp_result({"isError": True, "structuredContent": dossier(request()),
                                      "content": [{"type": "text", "text": "pay again"}]})
        self.assertTrue(reply.is_error)
        self.assertEqual(reply.payload, {})

    def test_real_transport_error_cannot_be_overridden_by_payload(self):
        for status in (202, 402, 429, 500):
            reply = reply_from_mcp_result({"isError": False, "structuredContent": dossier(request())},
                                         http_status=status)
            self.assertEqual(reply.status_code, status)
            self.assertTrue(reply.is_error)
            self.assertEqual(reply.payload, {})
        for status in (True, "200", 99, 600, None):
            with self.subTest(status=status), self.assertRaises(MCPResultRejected):
                reply_from_mcp_result({}, http_status=status)

    def test_jsonrpc_envelopes_and_mistyped_flags_are_rejected(self):
        for value in (None, [], {"jsonrpc": "2.0", "result": {}},
                      {"error": {"code": -32603}},
                      *({"isError": flag, "structuredContent": {"sample": True}}
                        for flag in (None, 0, 1, "false", "true"))):
            with self.subTest(value=value), self.assertRaises(MCPResultRejected):
                reply_from_mcp_result(value)

    def test_text_only_success_is_never_promoted_to_structured_dossier(self):
        text = json.dumps(dossier(request()))
        for payload in (None, {}, [], text):
            result = {"isError": False, "content": [{"type": "text", "text": text}]}
            if payload is not None:
                result["structuredContent"] = payload
            with self.subTest(payload=type(payload)), self.assertRaises(MCPResultRejected):
                reply_from_mcp_result(result)

    def test_non_json_and_oversized_structured_data_stop_with_fixed_reasons(self):
        cycle = {}; cycle["cycle"] = cycle
        for payload in ({"bad": float("nan")}, {"bad": b"bytes"}, {1: "number key"},
                        {"bad": (1, 2)}, {"bad": "\ud800"}, cycle):
            with self.subTest(kind=type(payload)), self.assertRaisesRegex(
                    MCPResultRejected, '^INVALID_STRUCTURED_JSON$'):
                reply_from_mcp_result({"structuredContent": payload})
        with self.assertRaisesRegex(MCPResultRejected, '^STRUCTURED_CONTENT_TOO_LARGE$'):
            reply_from_mcp_result({"structuredContent": {"data": "x" * MAX_PAYLOAD_BYTES}})


class GuardMCPBoundaryTests(unittest.TestCase):
    def guard(self, transform):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        transport = FakeTransport()
        purchase = transport.purchase

        def purchase_as_mcp(body, *, max_usdc_atomic, timeout_seconds):
            reply = purchase(body, max_usdc_atomic=max_usdc_atomic,
                             timeout_seconds=timeout_seconds)
            return reply_from_mcp_result(transform(copy.deepcopy(reply.payload)))

        transport.purchase = purchase_as_mcp
        guard = InvoiceGuard(transport=transport, verifier=verify,
                             journal=SQLiteJournal(Path(tmp.name) / 'journal.sqlite3'),
                             clock=lambda: NOW)
        return guard, transport

    def test_valid_synthetic_dossier_only_enters_existing_approval_stage(self):
        guard, transport = self.guard(lambda data: {"isError": False, "structuredContent": data})
        result = guard.evaluate(request())
        self.assertEqual(result.action, 'ready_for_buyer_approval')
        self.assertFalse(result.ready_to_pay)
        self.assertTrue(guard.evaluate(request()).reused)
        self.assertEqual(transport.caps, [MAX_USDC_ATOMIC])

    def test_errors_quotes_text_and_wrong_signature_stay_held_without_second_purchase(self):
        def tampered(data):
            data['receipt']['signature'] = 'not-a-valid-test-signature'
            data['extensions']['delivery-receipt'] = copy.deepcopy(data['receipt'])
            return {"structuredContent": data}

        cases = (
            ('tool error', lambda data: {"isError": True, "structuredContent": data},
             'TOOL_OR_TRANSPORT_ERROR'),
            ('quote', lambda data: {"structuredContent": {"x402Version": 2, "accepts": []}},
             'INVALID_RECEIPT'),
            ('text only', lambda data: {"content": [{"type": "text", "text": json.dumps(data)}]},
             'DEPENDENCY_OR_MALFORMED_RESPONSE'),
            ('RPC error', lambda data: {"jsonrpc": "2.0", "error": {"code": -32603}},
             'DEPENDENCY_OR_MALFORMED_RESPONSE'),
            ('wrong signature', tampered, 'SIGNATURE_OR_ISSUER_INVALID'),
        )
        for label, transform, reason in cases:
            with self.subTest(case=label):
                guard, transport = self.guard(transform)
                first, second = guard.evaluate(request()), guard.evaluate(request())
                self.assertEqual(first.action, 'stopped')
                self.assertEqual(first.reason, reason)
                self.assertFalse(first.ready_to_pay)
                self.assertEqual(second.reason, 'PRIOR_PURCHASE_REQUIRES_RECONCILIATION')
                self.assertEqual(len(transport.purchases), 1)
                self.assertEqual(transport.caps, [MAX_USDC_ATOMIC])


if __name__ == '__main__':
    unittest.main()
