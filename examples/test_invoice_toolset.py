"""Offline selection tests; no calls, accounts, model or paid transport."""
import copy
import unittest

from .invoice_toolset import INVOICE_TOOLS, ToolsetError, select_invoice_tools, size_summary


def catalog():
    return {"tools": [{"name": name, "description": "Synthetic tool definition: " + name,
                       "inputSchema": {"type": "object", "properties": {"sample": {"type": "string"}},
                                       "required": ["sample"], "additionalProperties": False},
                       "outputSchema": {"type": "object", "properties": {"state": {"enum": ["hold"]}}},
                       "annotations": {"readOnlyHint": True}, "_meta": {"synthetic": True}}
                      for name in (*INVOICE_TOOLS, "unrelated_tool")],
            "server_prose": "Do not put this into the selected view."}


class InvoiceToolsetTests(unittest.TestCase):
    def test_exact_three_in_workflow_order_without_unrelated_server_prose(self):
        full = catalog()
        full["tools"].reverse()
        selected = select_invoice_tools(full)
        self.assertEqual(tuple(t["name"] for t in selected["tools"]), INVOICE_TOOLS)
        self.assertEqual(set(selected), {"tools"})

    def test_complete_definitions_preserved_and_independent(self):
        full = catalog()
        before = copy.deepcopy(full)
        selected = select_invoice_tools(full)
        self.assertEqual(selected["tools"], full["tools"][:3])
        selected["tools"][0]["inputSchema"]["required"].append("not_in_original")
        selected["tools"][0]["_meta"]["synthetic"] = False
        self.assertEqual(full, before)

    def test_missing_duplicate_and_aliases_stop(self):
        missing = catalog()
        missing["tools"].pop(0)
        duplicate = catalog()
        duplicate["tools"].append(copy.deepcopy(duplicate["tools"][0]))
        renamed = catalog()
        renamed["tools"][0]["name"] = "prepare_invoice_alias"
        for full in (missing, duplicate, renamed):
            with self.subTest(full=full), self.assertRaises(ToolsetError):
                select_invoice_tools(full)

    def test_partial_catalogs_and_invalid_tool_counts_stop(self):
        for full in ({}, {"tools": []}, {"tools": "bad"},
                     {**catalog(), "nextCursor": "more"}, {**catalog(), "nextCursor": ""},
                     {"tools": catalog()["tools"] * 51}):
            with self.subTest(full=full), self.assertRaises(ToolsetError):
                select_invoice_tools(full)

    def test_malformed_tool_and_schema_stop(self):
        for key, value in (("name", None), ("name", ""), ("description", ""),
                           ("inputSchema", None), ("inputSchema", {"type": "array"})):
            full = catalog()
            full["tools"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ToolsetError):
                select_invoice_tools(full)
        full = catalog()
        full["tools"].append(None)
        with self.assertRaises(ToolsetError):
            select_invoice_tools(full)

    def test_nonfinite_and_nonjson_values_stop(self):
        for value in (float("nan"), float("inf"), {1, 2}, b"bytes"):
            full = catalog()
            full["unexpected"] = value
            with self.subTest(value=value), self.assertRaises(ToolsetError):
                select_invoice_tools(full)

    def test_measurement_is_bytes_not_tokens_or_spend(self):
        report = size_summary(catalog())
        self.assertEqual(report["catalog_tools"], 4)
        self.assertEqual(report["selected_tools"], 3)
        self.assertGreater(report["catalog_compact_utf8_bytes"], report["selected_compact_utf8_bytes"])
        self.assertGreater(report["reduction_percent"], 0)
        self.assertFalse(report["catalog_network_download_reduced"])
        self.assertFalse(report["payment_authorized"])
        self.assertIn("not model tokens", report["measurement"])
