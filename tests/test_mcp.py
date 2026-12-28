import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def exchange(*messages):
    process = subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "backend" / "mcp_server.py"), str(ROOT / "demo" / "parcel_service")],
        input="\n".join(item if isinstance(item, str) else json.dumps({"jsonrpc": "2.0", **item}) for item in messages) + "\n",
        text=True, capture_output=True, check=True, timeout=15,
    )
    return [json.loads(line) for line in process.stdout.splitlines()]


def call(number, **arguments):
    return {"id": number, "method": "tools/call", "params": {"name": "search_code", "arguments": arguments}}


class McpTests(unittest.TestCase):
    def test_handshake_and_search_return_exact_source_lines(self):
        start, listed, found = exchange(
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            call(3, query="Where is the delivery fee calculated?", limit=1),
        )
        self.assertEqual("2025-06-18", start["result"]["protocolVersion"])
        self.assertEqual(["search_code"], [tool["name"] for tool in listed["result"]["tools"]])
        heading, _, source = found["result"]["content"][0]["text"].partition("\n")
        path, span = heading.split(" ")[0].split(":")
        first, last = map(int, span.split("-"))
        lines = (ROOT / "demo" / "parcel_service" / path).read_text(encoding="utf-8").splitlines()
        self.assertEqual("\n".join(lines[first - 1:last]), source)
        self.assertIn("def delivery_fee", source)

    def test_unsupported_questions_and_bad_calls_are_reported(self):
        missing, invalid, parse, method, tool = exchange(
            call(1, query="Where is warehouse refrigeration configured?"),
            call(2, query="delivery", limit=99),
            "not json",
            {"id": 4, "method": "resources/list"},
            {"id": 5, "method": "tools/call", "params": {"name": "delete_code"}},
        )
        self.assertIn("No source in this repository", missing["result"]["content"][0]["text"])
        self.assertTrue(invalid["result"]["isError"])
        self.assertEqual([-32700, -32601, -32602], [item["error"]["code"] for item in (parse, method, tool)])


if __name__ == "__main__":
    unittest.main()
