"""Unit and integration tests for multi-round history, repeat-failure detection, and CLI history."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from doneack import core, history


class HistoryModuleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.repo = self.folder / "订单历史"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "tests").mkdir()
        self.old_home = os.environ.get("DONEACK_HOME")
        os.environ["DONEACK_HOME"] = str(self.folder / "private")
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self.old_home is None:
            os.environ.pop("DONEACK_HOME", None)
        else:
            os.environ["DONEACK_HOME"] = self.old_home

    def _write_fixture(self):
        (self.repo / "coupons.py").write_text(
            "def calc(subtotal, rate):\n    return subtotal * rate // 100\n", "utf8"
        )
        (self.repo / "tests/test_coupons.py").write_text(
            "import unittest\n"
            "from coupons import calc\n"
            "class CouponTest(unittest.TestCase):\n"
            "    def test_cap(self):\n"
            "        self.assertEqual(calc(50000, 10), 5000)\n"
            "    def test_neg(self):\n"
            "        self.assertEqual(calc(10000, -10), 0)\n",
            "utf8",
        )
        plan = {
            "title": "订单验收",
            "criteria": [
                {
                    "id": "AC-01",
                    "title": "负折扣率不应增加实付",
                    "kind": "unittest",
                    "tests": ["test_coupons.CouponTest.test_neg"],
                },
                {
                    "id": "AC-02",
                    "title": "结算页展示运费",
                    "kind": "manual",
                },
            ],
        }
        (self.repo / "doneack.json").write_text(json.dumps(plan, ensure_ascii=False), "utf8")

    def test_repeat_failure_same_vs_different_cases(self):
        ws = "a" * 16
        # Same test case failing across two rounds -> confirmed
        same = history.detect_repeat_failure(
            [
                {
                    "id": "AC-01",
                    "title": "负折扣保护",
                    "kind": "unittest",
                    "evidenceKey": "1" * 64,
                    "evidenceStatus": "failed",
                    "decision": "rework",
                    "failedCases": ["test_c.T.test_neg"],
                    "unmet": ["test_c.T.test_neg"],
                    "exitCode": 1,
                },
                {
                    "id": "AC-01",
                    "title": "负折扣保护",
                    "kind": "unittest",
                    "evidenceKey": "2" * 64,
                    "evidenceStatus": "failed",
                    "decision": "pending",
                    "failedCases": ["test_c.T.test_neg"],
                    "unmet": ["test_c.T.test_neg"],
                    "exitCode": 1,
                },
            ],
            ws,
        )
        self.assertEqual(same["level"], "confirmed")
        self.assertEqual(same["kind"], "same_test_failed")
        self.assertEqual(same["consecutiveFailures"], 2)

        # Different failed test cases -> NOT merged as confirmed identical root cause
        diff = history.detect_repeat_failure(
            [
                {
                    "id": "AC-01",
                    "title": "负折扣保护",
                    "kind": "unittest",
                    "evidenceKey": "1" * 64,
                    "evidenceStatus": "failed",
                    "decision": "rework",
                    "failedCases": ["test_c.T.test_cap"],
                    "unmet": ["test_c.T.test_cap"],
                    "exitCode": 1,
                },
                {
                    "id": "AC-01",
                    "title": "负折扣保护",
                    "kind": "unittest",
                    "evidenceKey": "2" * 64,
                    "evidenceStatus": "failed",
                    "decision": "pending",
                    "failedCases": ["test_c.T.test_neg"],
                    "unmet": ["test_c.T.test_neg"],
                    "exitCode": 1,
                },
            ],
            ws,
        )
        self.assertEqual(diff["level"], "suspected")
        self.assertEqual(diff["kind"], "different_test_failed")

        # Unchanged evidenceKey resubmitted after rejection -> confirmed
        unchanged = history.detect_repeat_failure(
            [
                {
                    "id": "AC-02",
                    "title": "展示运费",
                    "kind": "manual",
                    "evidenceKey": "3" * 64,
                    "evidenceStatus": "manual",
                    "decision": "rework",
                    "failedCases": [],
                    "unmet": [],
                    "exitCode": None,
                },
                {
                    "id": "AC-02",
                    "title": "展示运费",
                    "kind": "manual",
                    "evidenceKey": "3" * 64,
                    "evidenceStatus": "manual",
                    "decision": "pending",
                    "failedCases": [],
                    "unmet": [],
                    "exitCode": None,
                },
            ],
            ws,
        )
        self.assertEqual(unchanged["level"], "confirmed")
        self.assertEqual(unchanged["kind"], "unchanged_resubmit")

        # Consecutive manual rejections with changed evidence -> suspected, tracks count
        manual_twice = history.detect_repeat_failure(
            [
                {
                    "id": "AC-02",
                    "title": "展示运费",
                    "kind": "manual",
                    "evidenceKey": "3" * 64,
                    "evidenceStatus": "manual",
                    "decision": "rework",
                    "failedCases": [],
                    "unmet": [],
                    "exitCode": None,
                },
                {
                    "id": "AC-02",
                    "title": "展示运费",
                    "kind": "manual",
                    "evidenceKey": "4" * 64,
                    "evidenceStatus": "manual",
                    "decision": "rework",
                    "failedCases": [],
                    "unmet": [],
                    "exitCode": None,
                },
            ],
            ws,
        )
        self.assertEqual(manual_twice["level"], "suspected")
        self.assertEqual(manual_twice["consecutiveReworks"], 2)

        # Missing evidence key from legacy round -> unknown
        unknown = history.detect_repeat_failure(
            [
                {
                    "id": "AC-02",
                    "title": "展示运费",
                    "kind": "manual",
                    "evidenceKey": None,
                    "evidenceStatus": "unknown",
                    "decision": "rework",
                    "failedCases": [],
                    "unmet": [],
                    "exitCode": None,
                },
                {
                    "id": "AC-02",
                    "title": "展示运费",
                    "kind": "manual",
                    "evidenceKey": "4" * 64,
                    "evidenceStatus": "failed",
                    "decision": "pending",
                    "failedCases": [],
                    "unmet": [],
                    "exitCode": 1,
                },
            ],
            ws,
        )
        self.assertEqual(unknown["level"], "unknown")

    def test_validation_merge_cli_and_corrupt_recovery(self):
        self._write_fixture()
        self.assertEqual(core.check(self.repo, [], criterion="AC-01", unit=("tests", "test*.py", "")), 1)
        ws = core.home_for(self.repo).name
        ev1 = core.evidence(self.repo)
        r1 = history.round_from_evidence(
            ev1,
            {"AC-01": {"decision": "rework", "note": "负折扣错误"}, "AC-02": {"decision": "accepted", "note": "正常"}},
            rework=False,
        )
        doc = history.empty_history(ws, self.repo.name, limit=1)
        doc["rounds"].append(r1)
        # Rework round 1 reaches limit=1
        r2 = history.round_from_evidence(
            ev1,
            {"AC-01": {"decision": "rework", "note": "仍未修复"}},
            rework=True,
            parent_id=r1["id"],
            round_id="rw-1",
        )
        doc["rounds"].append(r2)

        full = dict(doc, rounds=[dict(r1, id=f"full-{i}", seq=i+1) for i in range(50)])
        with self.assertRaisesRegex(core.LensError, "50"):
            history.merge_history(full, doc, ws)
        self.assertEqual(len(history.merge_history(full, full, ws)["rounds"]), 50)
        east = dict(id="east", time="2026-10-01T09:00:00+08:00", fromLimit=3, toLimit=1, reason="首次")
        utc = dict(id="utc", time="2026-10-01T01:01:00Z", fromLimit=1, toLimit=3, reason="再授权")
        self.assertEqual(history.merge_history(dict(doc, extensions=[east]),
                                               dict(doc, extensions=[utc], limit=3), ws)["limit"], 3)

        # Duplicate round IDs rejected
        bad_dup = dict(doc, rounds=[r1, r1])
        with self.assertRaises(core.LensError):
            history.validate_history(bad_dup, ws)

        # Other workspace rejected
        with self.assertRaises(core.LensError):
            history.validate_history(doc, "other-workspace")

        # Save via file + CLI import idempotency
        hfile = self.folder / "export.history.json"
        hfile.write_text(json.dumps(doc, ensure_ascii=False), "utf8")
        history.import_file(self.repo, hfile)
        history.import_file(self.repo, hfile)  # idempotent!
        loaded, warn = history.load_history(self.repo)
        self.assertEqual(warn, "")
        self.assertEqual(len(loaded["rounds"]), 2)

        # CLI history shows paused due to limit=1 & repeated failure
        p = subprocess.run(
            [sys.executable, "-B", "-m", "doneack", "-C", str(self.repo), "history"],
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        summary = json.loads(p.stdout)
        self.assertTrue(summary["paused"])
        self.assertEqual(summary["rework_used"], 1)
        self.assertEqual(summary["rework_limit"], 1)

        # Explicit user extension via CLI records audit trail
        p2 = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "doneack",
                "-C",
                str(self.repo),
                "history",
                "--limit",
                "3",
                "--reason",
                "人工确认追加 2 轮",
            ],
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        summary2 = json.loads(p2.stdout)
        self.assertEqual(summary2["rework_limit"], 3)
        self.assertEqual(len(summary2["extensions"]), 1)
        self.assertEqual(summary2["extensions"][0]["reason"], "人工确认追加 2 轮")

        # Lowering limit via extension is preserved on merge (latest extension wins)
        p_low = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "doneack",
                "-C",
                str(self.repo),
                "history",
                "--limit",
                "2",
                "--reason",
                "收紧至 2 轮",
            ],
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        self.assertEqual(json.loads(p_low.stdout)["rework_limit"], 2)
        fresh_empty = history.empty_history(ws, self.repo.name, limit=3)
        current_doc, _ = history.load_history(self.repo)
        self.assertEqual(history.merge_history(fresh_empty, current_doc, ws)["limit"], 2)

        # Exporting inside repo or overwriting an existing file is rejected
        in_repo = self.repo / "leak.history.json"
        r_in = subprocess.run(
            [sys.executable, "-B", "-m", "doneack", "-C", str(self.repo), "history", "--export", str(in_repo)],
            capture_output=True,
            encoding="utf8",
        )
        self.assertNotEqual(r_in.returncode, 0)
        self.assertFalse(in_repo.exists())

        out_hist = self.folder / "exported.history.json"
        subprocess.run(
            [sys.executable, "-B", "-m", "doneack", "-C", str(self.repo), "history", "--export", str(out_hist)],
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        self.assertTrue(out_hist.is_file())
        r_dup_exp = subprocess.run(
            [sys.executable, "-B", "-m", "doneack", "-C", str(self.repo), "history", "--export", str(out_hist)],
            capture_output=True,
            encoding="utf8",
        )
        self.assertNotEqual(r_dup_exp.returncode, 0)

        # Corrupt history.json on disk degrades cleanly with warning without crashing report()
        # and refuses to silently overwrite on import or extend_limit
        history.history_path(self.repo).write_text("{corrupt", "utf8")
        fallback, warning = history.load_history(self.repo)
        self.assertEqual(fallback["rounds"], [])
        self.assertIn("损坏", warning)
        rep = core.review(self.repo)
        self.assertIn("损坏", rep.get("historyWarning", ""))
        with self.assertRaises(core.LensError):
            history.extend_limit(self.repo, 4, "尝试覆盖损坏文件")
        with self.assertRaises(core.LensError):
            history.import_file(self.repo, out_hist)
        self.assertEqual(history.history_path(self.repo).read_text("utf8"), "{corrupt")

    def test_history_cannot_override_live_evidence(self):
        self._write_fixture()
        # Fix code, run passing test, record accepted round in history
        (self.repo / "coupons.py").write_text(
            "def calc(subtotal, rate):\n    return 0 if rate <= 0 else subtotal * rate // 100\n",
            "utf8",
        )
        self.assertEqual(core.check(self.repo, [], criterion="AC-01", unit=("tests", "test*.py", "")), 0)
        ev_pass = core.evidence(self.repo)
        ws = ev_pass["workspace"]
        doc = history.empty_history(ws, self.repo.name)
        doc["rounds"].append(
            history.round_from_evidence(
                ev_pass,
                {
                    "AC-01": {"decision": "accepted", "note": "通过"},
                    "AC-02": {"decision": "accepted", "note": "通过"},
                },
            )
        )
        history.save_history(self.repo, doc)

        # Modify tracked file -> live evidence becomes stale; historical acceptance MUST NOT carry over!
        (self.repo / "coupons.py").write_text(
            "def calc(subtotal, rate):\n    return 0 if rate < 0 else subtotal * rate // 100\n",
            "utf8",
        )
        live = core.evidence(self.repo)
        info = history.analyze(doc, live)
        ac1 = next(c for c in info["criteria"] if c["id"] == "AC-01")
        self.assertEqual(ac1["evidence_status"], "stale")
        self.assertEqual(ac1["last_decision"], "pending")
        self.assertNotEqual(ac1["lifecycle"], "accepted")
        self.assertIn("AC-01", info["unresolved"])

    def test_bundles_run_independently(self):
        """Scenario 20: Both Desktop and Agent bundles unpack and run independently outside the repo."""
        import importlib.util
        from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

        self._write_fixture()
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("bundle_mod", root / "tools" / "bundle.py")
        bundle_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bundle_mod)

        clean_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        clean_env["DONEACK_HOME"] = str(self.folder / "bundle-private")

        for name, files in bundle_mod.BUNDLES.items():
            zpath = self.folder / (name + ".zip")
            with ZipFile(zpath, "w") as archive:
                for filename in files:
                    data = (root / filename).read_bytes()
                    archive.writestr(ZipInfo(name + "/" + filename), data, compress_type=ZIP_DEFLATED)
            dest = self.folder / ("unpacked-" + name)
            with ZipFile(zpath) as archive:
                archive.extractall(dest)

        desktop_dir = self.folder / "unpacked-DoneAck-Desktop" / "DoneAck-Desktop"
        out_html = self.folder / "desktop-report.html"
        p_ver = subprocess.run(
            [sys.executable, "-B", "run.py", "--version"],
            cwd=desktop_dir,
            env=clean_env,
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        self.assertTrue(p_ver.stdout.strip())
        subprocess.run(
            [sys.executable, "-B", "run.py", "-C", str(self.repo), "report", "--no-open", "-o", str(out_html)],
            cwd=desktop_dir,
            env=clean_env,
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        self.assertTrue(out_html.is_file())
        p_hist = subprocess.run(
            [sys.executable, "-B", "run.py", "-C", str(self.repo), "history"],
            cwd=desktop_dir,
            env=clean_env,
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        self.assertEqual(json.loads(p_hist.stdout)["rework_limit"], 3)

        agent_dir = self.folder / "unpacked-DoneAck-Agent" / "DoneAck-Agent"
        requests = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            + "\n"
            + json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "doneack_history", "arguments": {}},
                }
            )
            + "\n"
        )
        p_mcp = subprocess.run(
            [sys.executable, "-B", "agent/server.py", "--repo", str(self.repo)],
            cwd=agent_dir,
            env=clean_env,
            input=requests,
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        lines = [json.loads(line) for line in p_mcp.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        tool_names = [t["name"] for t in lines[0]["result"]["tools"]]
        self.assertIn("doneack_history", tool_names)
        self.assertFalse(lines[1]["result"]["isError"])
        self.assertEqual(lines[1]["result"]["structuredContent"]["rework_limit"], 3)

        p_skill = subprocess.run(
            [sys.executable, "-B", "agent/skill.py", "--help"],
            cwd=agent_dir,
            env=clean_env,
            capture_output=True,
            encoding="utf8",
            check=True,
        )
        self.assertEqual(p_skill.returncode, 0)

    def test_shared_timezone_and_cycle_parity(self):
        """Milestone A: cross-timezone sorting, invalid timestamps, un-audited limit guard, and cycle stats."""
        fixture_path = Path(__file__).resolve().parent / "fixtures" / "history_shared.json"
        fx = json.loads(fixture_path.read_text("utf8"))
        ws = fx["workspace"]

        base = history.empty_history(ws, "parity", limit=3)
        inc = history.empty_history(ws, "parity", limit=3)
        inc["extensions"] = fx["timezone_extensions"]
        merged = history.merge_history(base, inc, ws)
        self.assertEqual(merged["limit"], fx["expected_timezone_limit"])
        self.assertEqual([e["id"] for e in merged["extensions"]], fx["expected_timezone_order"])

        # Un-audited raised limit without extension MUST NOT silently raise local limit
        un_audited = history.empty_history(ws, "parity", limit=12)
        self.assertEqual(history.merge_history(base, un_audited, ws)["limit"], 3)
        # Tightening without extensions is permitted
        tightened = history.empty_history(ws, "parity", limit=2)
        self.assertEqual(history.merge_history(base, tightened, ws)["limit"], 2)

        # Consecutive rework cycle resets only after genuinely accepted full round (not fake partial accepted)
        cycle_doc = history.empty_history(ws, "parity", limit=3)
        cycle_doc["rounds"] = fx["cycle_rounds"]
        report = {
            "workspace": ws,
            "revision": "rev-live",
            "criteria": [
                {
                    "id": "AC-01",
                    "title": "功能一",
                    "kind": "unittest",
                    "status": "failed",
                    "evidenceKey": None,
                    "unmet": ["t.a"],
                    "result": {"code": 1, "cases": {"t.a": "failed"}},
                }
            ],
        }
        info = history.analyze(cycle_doc, report)
        self.assertEqual(info["rework_used"], fx["expected_consecutive_rework"])
        self.assertEqual(info["total_rework_rounds"], fx["expected_total_rework"])

    def test_capacity_errors_and_pending_def_change(self):
        """Milestone A: >50 rounds / >20 extensions raise errors, compact save, and pending-failed def change."""
        self._write_fixture()
        ws = core.home_for(self.repo).name

        def mk_round(i):
            return {
                "id": f"rnd-{i}",
                "seq": i + 1,
                "rework": i > 0,
                "parentId": f"rnd-{i-1}" if i else None,
                "createdAt": "2026-12-24T10:00:00Z",
                "source": "report",
                "revision": f"rev-{i}",
                "head": "abc",
                "branch": "main",
                "fingerprint": "f" * 16,
                "planDigest": "p" * 16,
                "planTitle": "cap",
                "outcome": "rework_requested",
                "pendingIssues": 1,
                "diff": {"added": [], "removed": [], "changed": [], "evidenceChanged": [], "reusable": []},
                "criteria": [
                    {
                        "id": "AC-01",
                        "title": "负折扣率不应增加实付",
                        "kind": "unittest",
                        "defDigest": history.definition_digest("负折扣率不应增加实付", "unittest"),
                        "evidenceKey": f"{i:064x}",
                        "evidenceStatus": "failed",
                        "decision": "pending",
                        "reason": "",
                        "unmet": ["test_coupons.CouponTest.test_neg"],
                        "failedCases": ["test_coupons.CouponTest.test_neg"],
                        "exitCode": 1,
                        "failureSummary": "failed",
                    }
                ],
            }

        # 50 + 1 raises explicit error instead of silently dropping round 51
        d50 = history.empty_history(ws, self.repo.name, limit=20)
        d50["rounds"] = [mk_round(i) for i in range(50)]
        d1 = history.empty_history(ws, self.repo.name, limit=20)
        d1["rounds"] = [mk_round(50)]
        with self.assertRaises(core.LensError):
            history.merge_history(d50, d1, ws)

        # 15 + 10 extensions raises explicit error instead of truncating newest records
        e15 = history.empty_history(ws, self.repo.name, limit=15)
        e15["extensions"] = [
            {"id": f"ea-{i}", "time": f"2026-12-24T09:{i:02d}:00Z", "fromLimit": 1, "toLimit": 15, "reason": "a"}
            for i in range(15)
        ]
        e10 = history.empty_history(ws, self.repo.name, limit=10)
        e10["extensions"] = [
            {"id": f"eb-{i}", "time": f"2026-12-24T10:{i:02d}:00Z", "fromLimit": 15, "toLimit": 10, "reason": "b"}
            for i in range(10)
        ]
        with self.assertRaises(core.LensError):
            history.merge_history(e15, e10, ws)

        # save_history writes compact JSON (no pretty-print bloat)
        saved = history.save_history(self.repo, d50)
        disk_raw = history.history_path(self.repo).read_bytes()
        self.assertNotIn(b"\n  ", disk_raw)
        self.assertEqual(len(saved["rounds"]), 50)

        # BUG-09: failed + pending item renamed/changed to manual MUST be flagged removed_or_changed
        one_fail = history.empty_history(ws, self.repo.name, limit=3)
        one_fail["rounds"] = [mk_round(0)]
        mutated_plan_report = {
            "workspace": ws,
            "revision": "rev-mutated",
            "criteria": [
                {
                    "id": "AC-01",
                    "title": "改为人工检查",
                    "kind": "manual",
                    "status": "manual",
                    "evidenceKey": None,
                }
            ],
        }
        info_mut = history.analyze(one_fail, mutated_plan_report)
        ac1 = next(c for c in info_mut["criteria"] if c["id"] == "AC-01")
        self.assertEqual(ac1["lifecycle"], "removed_or_changed")
        self.assertIn("不能自动视为已修复", ac1["repeat_detail"])
        self.assertIn("AC-01", info_mut["unresolved"])

        # Removed failed+pending criterion MUST remain unresolved
        removed_report = {"workspace": ws, "revision": "rev-removed", "criteria": []}
        info_rem = history.analyze(one_fail, removed_report)
        self.assertIn("AC-01", info_rem["unresolved"])

    def test_session_archive_cannot_act_as_receipt(self):
        from doneack import acceptance
        sess = self.folder / "DoneAck.session.json"
        sess.write_text(
            json.dumps(
                {
                    "schema": "doneack-session/1",
                    "workspace": "ws",
                    "revision": "rev-1",
                    "votes": {"AC-01": {"decision": "accepted", "note": "fake"}},
                }
            ),
            "utf8",
        )
        fake_report = {
            "revision": "rev-1",
            "criteria": [{"id": "AC-01", "title": "t", "kind": "manual", "status": "manual"}],
        }
        with self.assertRaises(core.LensError):
            acceptance.evaluate(fake_report, acceptance.read_receipt(sess))

    def test_a5_limit_escalation_guard_and_boundaries(self):
        """Milestone A3/A5: 49/50/51 & 19/20/21 boundaries, UTF-8 byte parity, and no silent limit increase on import."""
        self._write_fixture()
        ws = core.home_for(self.repo).name
        # Seed local history at limit=2
        history.extend_limit(self.repo, 2, "本机收紧至 2 轮")
        # Build external history trying to raise limit to 7 via an extension record
        ext_doc = history.empty_history(ws, self.repo.name, limit=7)
        ext_doc["extensions"] = [
            {
                "id": "ext-raise-7",
                "time": "2099-01-01T10:00:00Z",
                "fromLimit": 2,
                "toLimit": 7,
                "reason": "外部文件试图提高上限 🚀 中文",
            }
        ]
        ext_doc["rounds"] = [
            {
                "id": "r-ext-1",
                "seq": 1,
                "parentId": None,
                "revision": "rev-ext-1",
                "createdAt": "2026-12-26T09:00:00Z",
                "source": "report",
                "head": "abc1234",
                "branch": "main",
                "planDigest": "p" * 12,
                "rework": False,
                "outcome": "rework_requested",
                "pendingIssues": 1,
                "diff": {"added": [], "removed": [], "changed": [], "evidenceChanged": [], "reusable": []},
                "criteria": [
                    {
                        "id": "AC-01",
                        "title": "负折扣保护",
                        "kind": "unittest",
                        "defDigest": "d" * 12,
                        "evidenceKey": None,
                        "evidenceStatus": "failed",
                        "decision": "rework",
                        "reason": "中文与表情 🧪",
                        "unmet": [],
                        "failedCases": ["t.a"],
                        "exitCode": 1,
                        "failureSummary": "fail",
                    }
                ],
            }
        ]
        ext_path = self.folder / "ext-raise.history.json"
        ext_path.write_text(json.dumps(ext_doc, ensure_ascii=False), "utf8")

        # Default import_file_with_stats MUST merge rounds while blocking silent limit escalation
        saved, stats = history.import_file_with_stats(self.repo, ext_path, allow_limit_increase=False)
        self.assertEqual(saved["limit"], 2)
        self.assertTrue(stats["limit_escalation_blocked"])
        self.assertEqual(stats["new_rounds"], 1)
        self.assertEqual(len(saved["rounds"]), 1)

        # Re-importing with explicit allow_limit_increase=True applies limit=7 and skips duplicate round
        saved2, stats2 = history.import_file_with_stats(self.repo, ext_path, allow_limit_increase=True)
        self.assertEqual(saved2["limit"], 7)
        self.assertFalse(stats2["limit_escalation_blocked"])
        self.assertEqual(stats2["new_rounds"], 0)
        self.assertEqual(stats2["duplicate_rounds"], 1)

        # Boundary checks: 19 -> 20 extensions succeeds, 21 raises
        base19 = history.empty_history(ws, self.repo.name, limit=5)
        base19["extensions"] = [
            {"id": f"e-{i}", "time": f"2026-12-25T00:{i:02d}:00Z", "fromLimit": 3, "toLimit": 5, "reason": "r"}
            for i in range(19)
        ]
        one_more = history.empty_history(ws, self.repo.name, limit=6)
        one_more["extensions"] = [
            {"id": "e-19", "time": "2026-12-25T00:19:00Z", "fromLimit": 5, "toLimit": 6, "reason": "r20"}
        ]
        m20 = history.merge_history(base19, one_more, ws)
        self.assertEqual(len(m20["extensions"]), 20)
        extra21 = history.empty_history(ws, self.repo.name, limit=7)
        extra21["extensions"] = [
            {"id": "e-20", "time": "2026-12-25T00:20:00Z", "fromLimit": 6, "toLimit": 7, "reason": "r21"}
        ]
        with self.assertRaisesRegex(core.LensError, "20"):
            history.merge_history(m20, extra21, ws)

        # Boundary checks: 49 -> 50 rounds succeeds, 51 raises
        r_tpl = ext_doc["rounds"][0]
        base49 = history.empty_history(ws, self.repo.name, limit=3)
        base49["rounds"] = [dict(r_tpl, id=f"b-{i}", seq=i + 1, revision=f"rv-{i}") for i in range(49)]
        r50 = history.empty_history(ws, self.repo.name, limit=3)
        r50["rounds"] = [dict(r_tpl, id="b-49", seq=1, revision="rv-49")]
        m50 = history.merge_history(base49, r50, ws)
        self.assertEqual(len(m50["rounds"]), 50)
        r51 = history.empty_history(ws, self.repo.name, limit=3)
        r51["rounds"] = [dict(r_tpl, id="b-50", seq=1, revision="rv-50")]
        with self.assertRaisesRegex(core.LensError, "50"):
            history.merge_history(m50, r51, ws)


if __name__ == "__main__":
    unittest.main()
