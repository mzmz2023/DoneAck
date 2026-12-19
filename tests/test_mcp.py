"""Exercise the generated command against the actual stdio server."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from agent import deploy
from doneack import core


class AgentTests(unittest.TestCase):
    def test_stdio_and_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder).resolve() / "验收 target"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "private.txt").write_text("PRIVATE-FIXTURE", "utf8")
            (repo / "doneack.json").write_text(json.dumps({
                "title": "交付", "criteria": [{"id": "PAY", "title": "核对实付"}],
            }), "utf8")
            config = json.loads(deploy.configuration(repo, "json"))["mcpServers"]["doneack"]
            receipt = {"schema": "doneack-review/1", "revision": core.review(repo)["revision"],
                       "votes": {"PAY": {"decision": "accepted", "note": "已核对"}}}
            requests = [
                {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
            ]
            for i, (name, args) in enumerate([
                ("doneack_status", {}),
                ("doneack_report", {}),
                ("doneack_gate", {"receipt": receipt}),
                ("doneack_gate", {"receipt": dict(receipt, votes={"PAY": {"decision": "rework"}})}),
                ("doneack_gate", {"receipt": dict(receipt, revision="old")}),
                ("doneack_status", {"repo": "elsewhere"}),
                ("check", {"cmd": "echo"}),
            ], 3):
                requests.append({"id": i, "method": "tools/call",
                                 "params": {"name": name, "arguments": args}})
            data = "".join(json.dumps(dict(r, jsonrpc="2.0")) + "\n" for r in requests)
            p = subprocess.run([config["command"], *config["args"]], input=data, cwd=folder,
                               env=dict(os.environ, DONEACK_HOME=str(Path(folder) / "data")),
                               capture_output=True, encoding="utf8", timeout=60, check=True)
            self.assertNotIn("PRIVATE-FIXTURE", p.stdout)
            responses = [json.loads(line) for line in p.stdout.splitlines()]
            self.assertEqual([r["id"] for r in responses], list(range(1, 10)))
            self.assertEqual(len(responses[1]["result"]["tools"]), 3)
            self.assertEqual(responses[2]["result"]["structuredContent"]["changed_files"], 2)
            report = Path(responses[3]["result"]["structuredContent"]["report"])
            self.assertTrue(report.is_file() and not report.is_relative_to(repo))
            self.assertTrue(responses[4]["result"]["structuredContent"]["pass"])
            self.assertFalse(responses[5]["result"]["structuredContent"]["pass"])
            self.assertTrue(responses[6]["result"]["isError"])
            self.assertTrue(responses[7]["result"]["isError"])
            self.assertEqual(responses[8]["error"]["code"], -32602)
