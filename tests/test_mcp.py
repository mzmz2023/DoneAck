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
    def test_structure_paging_refresh(self):
        from agent import server
        from unittest.mock import patch
        cache = {}
        root = Path("fixture")
        rows = [dict(path=str(i)) for i in range(51)]
        report = dict(structure=rows, criteria=[], files=[])
        with patch.object(core, "review", return_value=report) as review:
            first = server.call(root, "doneack_structure", {}, cache)
            self.assertEqual(first["next_offset"], 50)
            second = server.call(root, "doneack_structure", {"offset": 50}, cache)
            self.assertEqual(second["files"][0]["path"], "50")
            self.assertEqual(review.call_count, 1)
            server.call(root, "doneack_structure", {}, cache)
            server.call(Path("other"), "doneack_structure", {"offset": 50}, cache)
            self.assertEqual(review.call_count, 3)

    def test_stdio_and_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder).resolve() / "验收 target"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "payment.py").write_text("def pay(): return 'PRIVATE-FIXTURE'\n# TODO: PRIVATE-FIXTURE", "utf8")
            (repo / "doneack.json").write_text(json.dumps({
                "title": "交付", "criteria": [{"id": "PAY", "title": "核对实付", "feature": "结算", "steps": ["核对金额"], "links": ["payment.py"]}],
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
                ("doneack_structure", {}),
                ("doneack_structure", {"offset": -1}),
                ("doneack_features", {}),
                ("doneack_features", {"command": "no"}),
            ], 3):
                requests.append({"id": i, "method": "tools/call",
                                 "params": {"name": name, "arguments": args}})
            data = "".join(json.dumps(dict(r, jsonrpc="2.0")) + "\n" for r in requests)
            p = subprocess.run([config["command"], *config["args"]], input=data, cwd=folder,
                               env=dict(os.environ, DONEACK_HOME=str(Path(folder) / "data")),
                               capture_output=True, encoding="utf8", timeout=60, check=True)
            self.assertNotIn("PRIVATE-FIXTURE", p.stdout)
            responses = [json.loads(line) for line in p.stdout.splitlines()]
            self.assertEqual([r["id"] for r in responses], list(range(1, 14)))
            self.assertEqual(len(responses[1]["result"]["tools"]), 5)
            self.assertEqual(responses[2]["result"]["structuredContent"]["changed_files"], 2)
            report = Path(responses[3]["result"]["structuredContent"]["report"])
            self.assertTrue(report.is_file() and not report.is_relative_to(repo))
            self.assertTrue(responses[4]["result"]["structuredContent"]["pass"])
            self.assertFalse(responses[5]["result"]["structuredContent"]["pass"])
            self.assertTrue(responses[6]["result"]["isError"])
            self.assertTrue(responses[7]["result"]["isError"])
            self.assertEqual(responses[8]["error"]["code"], -32602)
            index = responses[9]["result"]["structuredContent"]
            entry = next(f for f in index["files"] if f["path"] == "payment.py")
            self.assertEqual(entry["criteria"], ["PAY"])
            self.assertEqual(entry["symbols"], [[1, "pay"]])
            self.assertEqual(entry["findings"][0]["line"], 2)
            self.assertTrue(responses[10]["result"]["isError"])
            features = responses[11]["result"]["structuredContent"]
            self.assertEqual(features["features"], [{"name": "结算", "ids": ["PAY"]}])
            self.assertEqual(features["criteria"][0]["steps"], ["核对金额"])
            self.assertNotIn("result", features["criteria"][0])
            self.assertTrue(responses[12]["result"]["isError"])
