"""Integration tests with isolated, real Git repositories. No network."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from doneack import acceptance, cli, core


class Repository(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name).resolve()
        self.root = self.dir / "我的 repo"
        self.root.mkdir()
        if "DONEACK_HOME" in os.environ:
            self.addCleanup(os.environ.__setitem__, "DONEACK_HOME", os.environ["DONEACK_HOME"])
        else:
            self.addCleanup(os.environ.pop, "DONEACK_HOME", None)
        os.environ["DONEACK_HOME"] = str(self.dir / "data")
        self.git("init", "-q")
        for key, value in [
            ("user.email", "local@example.invalid"),
            ("user.name", "Test"),
            ("commit.gpgsign", "false"),
            ("core.autocrlf", "false"),
        ]:
            self.git("config", key, value)

    def git(self, *cmd):
        return subprocess.check_output(["git", "-C", str(self.root), *cmd])

    def put(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode() if isinstance(data, str) else data)
        return p

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-m", "baseline", "-q")
        return self.git("rev-parse", "HEAD").decode().strip()

    def files(self, base="HEAD"):
        return {f["path"]: f for f in core.review(self.root, base)["files"]}

    def test_unborn_and_clean(self):
        self.assertEqual(self.files(), {})
        self.put("a", "abc")
        self.assertEqual(self.files()["a"]["status"], "A")
        self.commit()
        self.assertEqual(self.files(), {})

    def test_fast_evidence_tracks_changes_without_diff(self):
        from unittest.mock import patch
        self.plan()
        self.unit()
        r = core.review(self.root)
        with patch.object(core, "changes", side_effect=AssertionError), \
                patch.object(core, "outline", side_effect=AssertionError):
            current = core.evidence(self.root)
            self.assertEqual(current["revision"], r["revision"])
            self.assertEqual(current["criteria"], r["criteria"])
            self.put("tests/test_work.py", "")
            self.assertEqual(core.evidence(self.root)["criteria"][0]["status"], "stale")

    def test_token_source_names(self):
        for path in ("src/token.py", "tokens.ts", "auth_token.py"):
            self.assertFalse(core.secret(path))
        for path in ("token", ".env.token.py", "tokens.json", "secret_token.py",
                     "token.pem", "access_token.txt", "token.py.bak", "credentials.py"):
            self.assertTrue(core.secret(path))

    def test_status_skips_structure_and_diff(self):
        from agent import server
        from unittest.mock import patch
        self.put("a.py", "x = 1\n")
        deleted = self.put("removed.py", "pass")
        self.commit()
        deleted.unlink()
        self.put("a.py", "x = 1\r\n")
        self.put("test_b.py", "assert True\n")
        expected = core.review(self.root)
        with patch.object(core, "outline", side_effect=AssertionError), \
                patch.object(core, "LineMatcher", side_effect=AssertionError):
            status = server.call(self.root, "doneack_status", {})
        self.assertEqual(status["changed_files"], len(expected["files"]))
        self.assertEqual(status["criteria"], acceptance.evaluate(expected)["criteria"])

    def test_summary_preserves_changes_and_findings(self):
        self.put("a.py", "x = 1\n")
        self.put("b.py", "y = 1\n")
        self.put("test_a.py", "def test_a():\n    assert x\n")
        self.commit()
        self.put("a.py", "x = 1\r\n")
        self.put("b.py", "y = 2\n")
        self.put("test_a.py", "def test_a():\n    pass\n")
        full = core.review(self.root)
        brief = core.review(self.root, summary=True)
        self.assertEqual(brief["structure"], full["structure"])
        self.assertEqual([f["path"] for f in brief["files"]], ["b.py", "test_a.py"])
        self.assertEqual(brief["files"][0]["rows"], [])
        self.assertEqual(brief["files"][1], full["files"][1])

    def test_fast_diff_matches_standard_library(self):
        import difflib
        left = [str(i) for i in range(500)]
        for right in (left, left[::-1], left[::2], left + left, ["x"] * 500,
                      [v if i % 2 else "-" + v for i, v in enumerate(left)]):
            for a, b in [(left, right), (right, left)]:
                self.assertEqual(list(core.LineMatcher(None, a, b).get_grouped_opcodes()),
                                 list(difflib.SequenceMatcher(None, a, b).get_grouped_opcodes()))

    def test_business_groups_and_legacy_plan(self):
        story = dict(feature="结算", source="需求第 2 节", steps=["选择商品", "检查实付"])
        items = [dict(id="A", title="金额", **story), dict(id="B", title="金额"),
                 dict(id="C", title="运费", feature="结算"), dict(id="D", title="金额")]
        path = self.put("doneack.json", json.dumps(dict(title="订单", criteria=items)))
        self.commit()
        report = core.review(self.root)
        self.assertEqual(report["features"], [
            {"name": "结算", "ids": ["A", "C"]}, {"name": "金额", "ids": ["B"]},
            {"name": "金额", "ids": ["D"]}])
        self.assertFalse(report["files"])
        self.assertEqual(report["criteria"][0]["steps"], story["steps"])
        self.assertFalse(acceptance.evaluate(report)["pass"])
        receipt = dict(schema="doneack-review/1", revision=report["revision"],
                       votes={x["id"]: dict(decision="accepted", note="核实") for x in items})
        self.assertTrue(acceptance.evaluate(report, receipt)["pass"])
        items[0]["steps"][1] = "核对金额"
        path.write_text(json.dumps(dict(title="订单", criteria=items)), encoding="utf8")
        with self.assertRaises(core.LensError):
            acceptance.evaluate(core.review(self.root), receipt)

    def test_business_fields_are_declarative(self):
        for key, value in [
            ("feature", " "), ("feature", "a" * 61), ("source", "a" * 161),
            ("source", {}), ("steps", []), ("steps", ["a"] * 13), ("steps", ["a" * 161]),
            ("steps", ["a\nb"]), ("steps", "one"), ("steps", [{"command": "no"}]),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(core.LensError):
                acceptance.validate_plan(dict(title="测试", criteria=[{"id":"A","title":"测试",key:value}]))

    def test_static_imports_are_bounded_and_filtered(self):
        self.put("pkg/total.py", "from .prices import fee\nfrom . import prices\nfrom .. import private\n")
        self.put("pkg/prices.py", "raise RuntimeError('PRIVATE-BODY')")
        self.put("test.py", "import pkg.total\nimport secret\nimport removed\nimport UNRESOLVED_NAME")
        self.put("secret.py", "pass")
        self.put("ui/pay.ts", "import { fee } from './fee'\nimport './ambiguous'\n"
                 "import './components'\nimport '../../outside'\nimport 'unrelated'\n")
        self.put("ui/components/index.tsx", "export default 1;")
        self.put("ui/fee.ts", "export const fee = 1;")
        self.put("ui/ambiguous.js", "")
        self.put("ui/ambiguous.ts", "")
        self.put("outside.ts", "")
        self.put("many.py", "".join(f"import part{i}\n" for i in range(30)))
        for i in range(30):
            self.put(f"part{i}.py", "")
        removed = self.put("removed.py", "pass")
        self.commit()
        removed.unlink()
        report = core.review(self.root)
        index = {r["path"]: r.get("imports", []) for r in report["structure"]}
        self.assertEqual(index["pkg/total.py"], [{"line": 1, "path": "pkg/prices.py"}])
        self.assertEqual(index["test.py"], [{"line": 1, "path": "pkg/total.py"}])
        self.assertEqual(index["ui/pay.ts"], [{"line": 1, "path": "ui/fee.ts"},
                                              {"line": 3, "path": "ui/components/index.tsx"}])
        self.assertEqual(len(index["many.py"]), 24)
        for text in ("_refs", "UNRESOLVED_NAME", "PRIVATE-BODY"):
            self.assertNotIn(text, json.dumps(report))

    def test_structure_includes_clean_code_without_embedding_source(self):
        self.put("src/pay.py", "def charge():\n    return 'HIDDEN-BODY'\n")
        self.put("screen.ts", "export const total = (n: number) => n")
        self.put("tests/test_pay.py", "def test_total(): pass")
        self.put("src/secret.py", "def secret_name(): pass")
        self.put(".codex/config.toml", "token = 'PRIVATE-MCP-CONFIG'")
        self.assertNotIn("PRIVATE-MCP-CONFIG", json.dumps(core.review(self.root)))
        self.commit()
        report = core.review(self.root)
        self.assertFalse(report["files"])
        by_path = {item["path"]: item for item in report["structure"]}
        self.assertEqual(by_path["src/pay.py"]["symbols"], [[1, "charge"]])
        self.assertEqual(by_path["screen.ts"]["symbols"], [[1, "total"]])
        self.assertEqual(by_path["tests/test_pay.py"]["role"], "测试")
        self.assertNotIn("src/secret.py", by_path)
        self.assertNotIn(".codex/config.toml", by_path)
        self.assertNotIn("HIDDEN-BODY", json.dumps(report))
        (self.root / "screen.ts").unlink()
        self.assertTrue(any(r["path"] == "screen.ts" and r["deleted"]
                            for r in core.review(self.root)["structure"]))

    def test_implementation_links_do_not_narrow_scope(self):
        from doneack import acceptance as ac
        row = {"id": "PAY", "title": "显示金额", "links": ["src/pay.py"], "how": "按分取整"}
        ac.init_plan(self.root, {"title": "订单", "criteria": [row]})
        self.assertEqual(core.review(self.root)["criteria"][0]["links"], ["src/pay.py"])
        tree = {"other": {"oid": "a", "mode": "100644"}, "src/pay.py": {"oid": "b", "mode": "100644"}}
        self.assertEqual(ac.scope(tree, row), core.fingerprint(tree))
        self.assertEqual(ac.scope(tree, dict(row, watch=["other"])), core.fingerprint(tree))
        for links in (["../a"], ["C:/src/pay.py"], ["a/*"], ["a\\b"], "a", ["a", "a"]):
            with self.assertRaises(core.LensError):
                ac.validate_plan({"title": "订单", "criteria": [dict(row, links=links)]})

    def test_no_git_mutations_in_combined_report(self):
        self.put("old.txt", "hello\n")
        self.put("a.txt", "zero\n")
        self.put(".gitignore", "logs/\n")
        self.commit()
        self.put("a.txt", "intermediate\n")
        self.git("add", "a.txt")
        self.put("a.txt", "one\ntwo\n")
        self.put("tests/test_日本.py", "ok\n")
        self.put("logs/debug", "skip")
        (self.root / "old.txt").unlink()
        before = self.git("status", "--porcelain=v1", "-z")
        index = (self.root / ".git/index").read_bytes()
        f = self.files()
        self.assertEqual(set(f), {"tests/test_日本.py", "old.txt", "a.txt"})
        self.assertEqual(f["old.txt"]["status"], "D")
        self.assertEqual(f["old.txt"]["minus"], 1)
        self.assertEqual((f["a.txt"]["plus"], f["a.txt"]["minus"]), (2, 1))
        self.assertTrue(f["tests/test_日本.py"]["test"])
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertEqual(before, self.git("status", "--porcelain=v1", "-z"))

    def test_checkpoint_persists_over_commits(self):
        self.put("draft.txt", "uncommitted\n")
        tag = core.snapshot(self.root, "任务一")["id"]
        self.put("draft.txt", "uncommitted\nnew\n")
        self.commit()
        self.assertFalse(self.files())
        f = self.files(tag)["draft.txt"]
        self.assertEqual((f["plus"], f["minus"]), (1, 0))
        self.assertEqual(core.snapshots(self.root)[0]["name"], "任务一")
        core.drop_snapshot(self.root, tag)
        self.assertFalse(core.snapshots(self.root))
        self.assertTrue((self.root / "draft.txt").exists())

    def test_commit_or_invalid_base(self):
        self.put("a", "a")
        ref = self.commit()
        self.put("b", "b")
        self.commit()
        self.assertEqual(set(self.files(ref)), {"b"})
        with self.assertRaises(core.LensError):
            self.files("not-a-branch")

    def test_line_endings_and_blank(self):
        self.put("a", "line\n")
        self.commit()
        self.put("a", "line\r\n")
        self.put("empty", b"")
        self.assertEqual(set(self.files()), {"empty"})
        self.put("a", "line")
        self.assertIn("eof", self.files()["a"])

    def test_hidden_or_undecodable(self):
        self.put("blob.bin", b"\0abc")
        self.put("gbk.txt", b"\xff\x81")
        self.put("large.js", b"a" * (core.MAX_FILE + 1))
        self.put("config/.env.local", "example-do-not-show")
        self.put("credentials.json", "also-do-not-show")
        data = core.review(self.root)
        self.assertEqual(len(data["files"]), 5)
        self.assertTrue(all(f["reason"] and not f["rows"] for f in data["files"]))
        self.assertNotIn(b"do-not-show", cli.render(data))
        tag = core.snapshot(self.root, "protected")["id"]
        saved = core.read_json(core.home_for(self.root) / "snapshots" / (tag + ".json"))
        self.assertNotIn("body", saved["config/.env.local"])
        self.assertNotIn("body", saved["credentials.json"])

    def test_no_link_traversal(self):
        p = self.dir / "outside"
        p.write_text("outside secret")
        try:
            (self.root / "reference").symlink_to(p)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.assertFalse(self.files()["reference"]["rows"])
        self.assertNotIn("outside secret", str(self.files()))

    def test_data_cannot_close_embedded_script(self):
        text = "</script><img src=x onerror=alert(1)> & 你好"
        self.put("file.txt", text)
        page = cli.render(core.review(self.root)).decode()
        self.assertNotIn(text, page)
        data = json.loads(re.search(r'id="report">(.*?)</script>', page).group(1))
        self.assertEqual(data["files"][0]["rows"][1][-1], text)

    def test_command_evidence(self):
        self.put("a", "v1")
        self.assertEqual(core.review(self.root)["checks"], [])
        code = core.check(
            self.root,
            [sys.executable, "-c", "import sys;sys.exit(3)", "demo-private-arg"],
        )
        self.assertEqual(code, 3)
        records = core.review(self.root)["checks"]
        self.assertEqual(records[0]["state"], "current")
        self.assertNotIn("demo-private-arg", str(records))
        self.put("a", "v2")
        self.assertEqual(core.review(self.root)["checks"][0]["state"], "stale")
        self.assertEqual(
            core.check(self.root, [sys.executable, "-c", "pass"], "test-ok"), 0
        )
        self.assertEqual(core.review(self.root)["checks"][0]["name"], "test-ok")

    def test_command_changed_tree(self):
        core.check(self.root, [sys.executable, "-c", 'open("new.txt","w").close()'])
        self.assertEqual(core.review(self.root)["checks"][0]["state"], "changed")

    def test_no_overwrite(self):
        kept = self.put("existing.html", "keep")
        for p in [kept, self.root / "new.html"]:
            with self.assertRaises(core.LensError):
                cli.generate(self.root, "HEAD", p, False)
        self.assertEqual(kept.read_bytes(), b"keep")
        self.assertFalse((self.root / "new.html").exists())
        self.assertTrue(
            cli.generate(self.root, "HEAD", self.dir / "file.html", False).exists()
        )
        with self.assertRaises(core.LensError):
            cli.generate(self.root, "HEAD", self.dir / "file.html", False)

    def test_limited_preview(self):
        self.put("many.txt", "x\n" * 3100)
        f = self.files()["many.txt"]
        self.assertTrue(f["partial"])
        self.assertEqual(f["plus"], 3100)
        self.assertEqual(len(f["rows"]), 2500)

    def test_root_from_subdir(self):
        self.put("sub/a", "abc")
        self.assertEqual(core.repo_root(self.root / "sub"), self.root)

    def test_nested_data_rejected(self):
        os.environ["DONEACK_HOME"] = str(self.root / "private")
        with self.assertRaises(core.LensError):
            core.snapshot(self.root, "test")

    def test_sparse_paths_are_not_reported_as_removals(self):
        self.put("file.py", "pass")
        self.commit()
        self.git("update-index", "--skip-worktree", "file.py")
        with self.assertRaises(core.LensError):
            self.files()

    def test_latest_snapshot_and_cache(self):
        core.snapshot(self.root, "first")
        second = core.snapshot(self.root, "second")
        self.assertEqual(core.snapshots(self.root)[0]["id"], second["id"])
        self.put("src/__pycache__/ignored.pyc", b"abc")
        self.assertFalse(self.files(second["id"]))

    def test_isolated_report_launcher(self):
        launcher = Path(__file__).resolve().parents[1] / "run.py"
        page = self.dir / "isolated.html"
        self.put("doneack.py", "raise SystemExit(39)")
        subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", str(launcher),
                        "-C", str(self.root), "report", "--no-open", "-o", str(page)],
                       cwd=self.root, check=True)
        self.assertIn('id="featureTab"', page.read_text("utf8"))

    def test_cli_smoke(self):
        path = self.dir / "project.html"
        cmd = [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "run.py"),
            "-C",
            str(self.root),
        ]
        subprocess.run(cmd + ["snapshot", "start"], check=True)
        self.put("foo.py", "print(0)\n")
        subprocess.run(
            cmd + ["check", "--label", "unit", "--", sys.executable, "-c", "pass"],
            check=True,
        )
        subprocess.run(
            cmd + ["report", "--base", "latest", "-o", str(path), "--no-open"],
            check=True,
        )
        page = path.read_text("utf8")
        self.assertIn("foo.py", page)
        self.assertIn('"state":"current"', page)
        self.assertIn('"name":"unit"', page)

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_windows_launcher(self):
        launcher = Path(__file__).resolve().parents[1] / "Start.cmd"
        env = dict(os.environ, LOCALAPPDATA=str(self.dir / "全新目录"))

        def launch(inputs):
            return subprocess.run(
                ["cmd.exe", "/d", "/c", "Start.cmd", "--menu", str(self.root)],
                cwd=launcher.parent, input=inputs, capture_output=True,
                env=env, timeout=30,
            )

        result = launch(b"0\r\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(self.root).encode(), result.stdout)
        env["PATH"] = os.pathsep.join([
            str(Path(os.environ["SystemRoot"]) / "System32"),
            str(Path(shutil.which("git")).parent),
        ])
        result = launch(b"x")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"Python 3.10", result.stdout)
        self.assertIn(b"DoneAck-Demo.html", result.stdout)

    def plan(self, kind="unittest", watch=None):
        item = {"id": "AC-01", "title": "效果符合预期", "kind": kind}
        if watch is not None:
            item["watch"] = watch
        return self.put(
            "doneack.json", json.dumps({"title": "演示", "criteria": [item]})
        )

    def unit(self, statement="self.assertTrue(True)", query=""):
        self.put(
            "tests/test_work.py",
            "import unittest\nclass Work(unittest.TestCase):\n    def test_actual(self):\n        "
            + statement
            + "\n",
        )
        return core.check(
            self.root, [], criterion="AC-01", unit=("tests", "test*.py", query)
        )

    def status(self):
        return core.review(self.root)["criteria"][0]["status"]

    def receipt(self):
        return {
            "schema": "doneack-review/1",
            "revision": core.review(self.root)["revision"],
            "votes": {"AC-01": {"decision": "accepted", "note": "检查完成"}},
        }

    def test_plan_is_declarative(self):
        from doneack import acceptance as ac

        p = ac.init_plan(self.root)
        with self.assertRaises(FileExistsError):
            ac.init_plan(self.root)
        data = json.loads(p.read_text("utf-8"))
        for fields in [
            {"command": "python -V"},
            {"id": "AC-02"},
            {"id": "__proto__"},
            {"watch": ["../*"]},
            {"kind": "exec"},
        ]:
            data = json.loads(json.dumps(ac.SAMPLE))
            data["criteria"][0].update(fields)
            self.put("doneack.json", json.dumps(data))
            with self.assertRaises(core.LensError):
                ac.read_plan(self.root)

    def test_visual_plan_validation_before_write(self):
        from doneack import acceptance as ac

        plan = {"title": "订单", "criteria": [{"id": "PAY", "title": "核对实付", "kind": "command"}]}
        with self.assertRaises(core.LensError):
            ac.init_plan(self.root, dict(plan, criteria=plan["criteria"] * 2))
        self.assertFalse((self.root / "doneack.json").exists())
        ac.init_plan(self.root, plan)
        self.assertEqual(ac.read_plan(self.root), plan)
        with self.assertRaises(FileExistsError):
            ac.init_plan(self.root)

    def test_manual_review_and_revision(self):
        from doneack import acceptance as ac

        self.assertFalse(ac.evaluate(core.review(self.root))["pass"])
        self.plan("manual")
        self.assertEqual("manual", self.status())
        r = self.receipt()
        self.assertTrue(ac.evaluate(core.review(self.root), r)["pass"])
        r["votes"]["AC-01"]["note"] = "  "
        self.assertFalse(ac.evaluate(core.review(self.root), r)["pass"])
        self.put("src.py", "pass")
        with self.assertRaises(core.LensError):
            ac.evaluate(core.review(self.root), r)

    def test_kind_binding(self):
        self.plan()
        with self.assertRaises(core.LensError):
            core.check(
                self.root, [sys.executable, "-c", "pass"], "unittest", criterion="AC-01"
            )
        self.assertEqual(self.status(), "missing")
        self.assertEqual(self.unit(), 0)
        self.assertEqual(self.status(), "ready")
        self.assertEqual(self.unit("self.fail()"), 1)
        self.assertEqual(self.status(), "failed")

    def test_skips_and_empty_selection_do_not_pass(self):
        self.plan()
        self.assertEqual(self.unit(query="unknown_function"), 5)
        self.assertEqual(self.unit("self.skipTest('not now')"), 5)
        self.assertEqual(self.status(), "failed")
        self.assertEqual(core.review(self.root)["criteria"][0]["result"]["skipped"], 1)

    def test_unrelated_pass_cannot_replace_failure(self):
        from doneack import acceptance as ac
        self.plan()
        code = ("import unittest\nclass Coupon(unittest.TestCase):\n"
                "    def test_cap(self): self.assertEqual(2, 2)\n"
                "    def test_rate(self):\n"
                "        with self.subTest(rate=-1): self.assertEqual(1, 0)\n")
        path = self.put("tests/test_coupon.py", code)

        def run(key):
            return core.check(self.root, [], criterion="AC-01", unit=("tests", "test*.py", key))

        self.assertEqual(run("test_rate"), 1)
        self.assertEqual(run("test_cap"), 0)
        report = core.review(self.root)
        row = report["criteria"][0]
        self.assertEqual(row["status"], "incomplete")
        self.assertEqual(row["unmet"], ["test_coupon.Coupon.test_rate"])
        self.assertFalse(ac.evaluate(report, self.receipt())["pass"])
        path.write_text(code.replace("1, 0", "0, 0"), encoding="utf8")
        self.assertEqual(run("test_rate"), 0)
        self.assertEqual(self.status(), "ready")

    def test_same_case_name_in_another_directory_cannot_clear_failure(self):
        from doneack import acceptance as ac
        name = "test_pay.Pay.test_rate"
        item = dict(id="AC-01", title="核对金额", kind="unittest", tests=[name])
        ac.init_plan(self.root, dict(title="金额", criteria=[item]))
        source = "import unittest\nclass Pay(unittest.TestCase):\n    def test_rate(self): self.assertEqual({}, 0)\n"
        self.put("real/test_pay.py", source.format(1))
        self.put("other/test_pay.py", source.format(0))

        def run(folder, code):
            with tempfile.TemporaryFile() as log:
                self.assertEqual(core.check(self.root, [], criterion="AC-01",
                                            unit=(folder, "test*.py", ""), log=log), code)
            return core.review(self.root)

        self.assertEqual(run("real", 1)["criteria"][0]["status"], "failed")
        report = run("other", 0)
        row = report["criteria"][0]
        self.assertEqual(row["status"], "incomplete")
        self.assertEqual(row["unmet"], [name])
        self.assertEqual(row["result"]["origins"][name], "real/test_pay.py")
        self.assertFalse(ac.evaluate(report, self.receipt())["pass"])
        self.put("real/test_pay.py", source.format(0))
        self.assertEqual(run("real", 0)["criteria"][0]["status"], "ready")
        self.assertEqual(run("other", 0)["criteria"][0]["status"], "incomplete")
        item["links"] = ["real/test_pay.py"]
        self.put("doneack.json", json.dumps(dict(title="金额", criteria=[item])))
        self.assertEqual(run("other", 0)["criteria"][0]["status"], "incomplete")
        self.assertEqual(run("real", 0)["criteria"][0]["status"], "ready")

    def test_feature_edits_do_not_forget_failed_cases(self):
        path = self.plan()
        self.put("tests/test_work.py",
                 "import unittest\nclass Work(unittest.TestCase):\n"
                 "    def test_good(self): self.assertTrue(True)\n"
                 "    def test_bad(self): self.fail()\n")
        self.assertEqual(core.check(self.root, [], criterion="AC-01",
                                    unit=("tests", "test*.py", "test_bad")), 1)
        plan = acceptance.read_plan(self.root)
        plan["criteria"][0].update(feature="支付", source="访谈", steps=["支付"])
        path.write_text(json.dumps(plan), "utf8")
        self.assertEqual(self.status(), "stale")
        self.assertEqual(core.check(self.root, [], criterion="AC-01",
                                    unit=("tests", "test*.py", "test_good")), 0)
        row = core.review(self.root)["criteria"][0]
        self.assertEqual(row["status"], "incomplete")
        self.assertEqual(row["unmet"], ["test_work.Work.test_bad"])

    def test_bound_cases_must_all_pass_together(self):
        from doneack import acceptance as ac
        names = ["test_work.Work.test_a", "test_work.Work.test_b"]
        item = dict(id="AC-01", title="两项边界", kind="unittest", tests=names)
        ac.init_plan(self.root, dict(title="边界", criteria=[item]))
        for tests in ([], names * 2, "test", ["*"], ["a.b()"], [None]):
            with self.assertRaises(core.LensError):
                ac.validate_plan(dict(title="边界", criteria=[dict(item, tests=tests)]))
        with self.assertRaises(core.LensError):
            ac.validate_plan(dict(title="边界", criteria=[dict(item, kind="command")]))
        source = ("import unittest\nclass Work(unittest.TestCase):\n"
                  "    def test_a(self): self.assertEqual(2, 2)\n")
        for body, status in [("", "incomplete"), ("self.skipTest('later')", "incomplete"),
                             ("self.assertEqual(1, 1)", "ready"), ("", "incomplete")]:
            self.put("tests/test_work.py", source + ("    def test_b(self): " + body if body else ""))
            self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=("tests", "test*.py", "")), 0)
            row = core.review(self.root)["criteria"][0]
            self.assertEqual(row["status"], status)
            self.assertEqual(row["result"]["cases"][names[0]], "passed")
            self.assertEqual(row["result"]["assertions"][names[0]], 1)
            self.assertEqual(row["unmet"], names[1:] if status == "incomplete" else [])

    def test_draft_from_notes(self):
        from doneack import acceptance as ac
        notes = "# 验收\n- [ ] 查看订单；支持退款\n~~~py\nprint(1)\n~~~\n2. 显示提示\n- [x] 查看订单"
        self.assertEqual(ac.requirements(notes), ["查看订单", "支持退款", "显示提示"])
        self.assertEqual(ac.requirements("149.99 元不可用券\n1. 支付"), ["149.99 元不可用券", "支付"])

    def test_extra_failure_survives_a_filtered_pass_and_empty_selection(self):
        from doneack import acceptance as ac
        names = ["test_work.Work.test_a", "test_work.Work.test_b"]
        item = dict(id="AC-01", title="绑定用例", kind="unittest", tests=names[:1])
        ac.init_plan(self.root, dict(title="边界", criteria=[item]))
        source = ("import unittest\nclass Work(unittest.TestCase):\n"
                  "    def test_a(self): self.assertEqual(2, 2)\n"
                  "    def test_b(self): self.fail()\n")
        self.put("tests/test_work.py", source)
        for pattern, code in [("", 1), ("no_match", 5), ("test_a", 0)]:
            self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=("tests", "test*.py", pattern)), code)
        row = ac.evaluate(core.review(self.root))["criteria"][0]
        self.assertEqual(row["status"], "incomplete")
        self.assertEqual(row["unmet"], names[1:])
        self.put("tests/test_work.py", source.replace("self.fail()", "self.assertEqual(3, 3)"))
        self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=("tests", "test*.py", "")), 0)
        self.assertEqual(self.status(), "ready")

    def test_reduced_assertions_are_advisory(self):
        self.plan()
        self.unit("self.assertEqual(1, 1)")
        self.commit()
        self.unit("pass")
        report = core.review(self.root)
        row = report["criteria"][0]
        self.assertEqual(row["status"], "ready")
        self.assertEqual(row["result"]["weakened"], ["test_work.Work.test_actual"])
        hints = next(f["findings"] for f in report["structure"] if f["role"] == "测试")
        self.assertTrue(any(h.get("old") and h["line"] == 4 for h in hints))

    def test_review_hints_do_not_expose_source_or_block(self):
        self.plan("manual")
        self.put("ui.ts", "// TODO: PRIVATE\nconst onSave = () => {};\ntry {} catch (err) {}\n")
        self.put("api.py", "def save():\n    raise NotImplementedError('PRIVATE')\n")
        self.put("tests/test_a.py", "def test_a():\n    assert True\n")
        self.put("docs.md", "# TODO: PRIVATE")
        self.put("secret.py", "# TODO: PRIVATE")
        self.commit()
        report = core.review(self.root)
        files = {r["path"]: r for r in report["structure"]}
        self.assertEqual([h["line"] for h in files["ui.ts"]["findings"]], [1, 2, 3])
        self.assertEqual(files["api.py"]["findings"][0]["line"], 2)
        self.assertTrue(files["tests/test_a.py"]["findings"])
        self.assertFalse(files["docs.md"].get("findings"))
        self.assertNotIn("secret.py", files)
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertEqual(report["criteria"][0]["status"], "manual")

    def test_audit_custom_test_source_drift(self):
        self.plan(watch=["src/*"])
        self.put("src/pay.py", "amount = 1")
        body = "import unittest\nclass Pay(unittest.TestCase):\n    def test_rate(self): self.assertEqual(1, 1)\n"
        source = self.put("quality/suite.py", body)
        unit = ("quality", "suite.py", "")
        self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=unit), 0)
        self.put("README.md", "unrelated")
        self.assertEqual(self.status(), "ready")
        source.write_text("", encoding="utf8")
        self.assertEqual(self.status(), "stale")
        self.assertFalse(acceptance.evaluate(core.review(self.root), self.receipt())["pass"])
        source.unlink()
        self.assertEqual(self.status(), "stale")
        self.put("quality/suite.py", body.replace("self.assertEqual(1, 1)",
                 "from pathlib import Path; Path(__file__).write_text('')"))
        self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=unit), 0)
        self.assertEqual(self.status(), "stale")

    def test_audit_explanation_preserves_extra_failure(self):
        item = dict(id="AC-01", title="金额", kind="unittest", how="旧说明", tests=["suite.Pay.test_a"])
        plan = dict(title="订单", criteria=[item])
        path = acceptance.init_plan(self.root, plan)
        self.put("quality/suite.py", "import unittest\nclass Pay(unittest.TestCase):\n"
                 "    def test_a(self): self.assertEqual(1, 1)\n    def test_b(self): self.fail()\n")
        with tempfile.TemporaryFile() as log:
            self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=("quality","suite.py",""), log=log), 1)
            item.update(how="新说明", title="核对金额")
            path.write_text(json.dumps(plan), encoding="utf8")
            self.assertEqual(core.check(self.root, [], criterion="AC-01", unit=("quality","suite.py","test_a"), log=log), 0)
        row = core.review(self.root)["criteria"][0]
        self.assertEqual(row["status"], "incomplete")
        self.assertEqual(row["unmet"], ["suite.Pay.test_b"])

    def test_audit_command_identity(self):
        self.plan("command")
        cmd = [sys.executable, "-c", "from pathlib import Path; assert Path('ok').exists()"]
        with tempfile.TemporaryFile() as log:
            self.assertEqual(core.check(self.root, cmd, "build", criterion="AC-01", log=log), 1)
        for _ in range(2):
            self.assertEqual(core.check(self.root, [sys.executable, "-c", "pass # PRIVATE-ARG"],
                                        "build", criterion="AC-01"), 0)
            self.assertEqual(self.status(), "incomplete")
        self.assertFalse(acceptance.evaluate(core.review(self.root), self.receipt())["pass"])
        for record in (core.home_for(self.root) / "checks").glob("*.json"):
            self.assertNotIn("PRIVATE-ARG", record.read_text("utf8"))
        self.put("ok", "yes")
        self.assertEqual(core.check(self.root, cmd, "retry", criterion="AC-01"), 0)
        self.assertEqual(self.status(), "ready")

    def test_audit_receipt_is_workspace_specific(self):
        self.plan("manual")
        other = self.dir / "copy"
        shutil.copytree(self.root, other)
        receipt = self.receipt()
        self.assertTrue(acceptance.evaluate(core.review(self.root), receipt)["pass"])
        with self.assertRaises(core.LensError):
            acceptance.evaluate(core.review(other), receipt)

    def test_scope_and_test_drift(self):
        self.plan(watch=["src/*"])
        self.put("src/logic.py", "pass")
        self.assertEqual(self.unit(), 0)
        self.put("README.md", "updated")
        self.assertEqual(self.status(), "ready")
        self.put("tests/test_work.py", "")
        self.assertEqual(self.status(), "stale")
        self.unit()
        self.put("src/logic.py", "print(1)")
        self.assertEqual(self.status(), "stale")
        self.unit()
        self.plan(watch=["src/*.py"])
        self.assertEqual(self.status(), "stale")

    def test_missing_scope_and_conditional_evidence(self):
        self.plan("command", ["src/*"])
        with self.assertRaises(core.LensError):
            core.check(self.root, [sys.executable, "-c", "pass"], criterion="AC-01")
        self.put("src/a", "a")
        for code, expected in [(0, "ready"), (3, "failed")]:
            self.assertEqual(
                core.check(
                    self.root,
                    [sys.executable, "-c", f"raise SystemExit({code})"],
                    criterion="AC-01",
                ),
                code,
            )
            self.assertEqual(self.status(), expected)
        self.assertEqual(
            core.check(
                self.root,
                [sys.executable, "-c", "open('src/a','w').write('b')"],
                criterion="AC-01",
            ),
            0,
        )
        self.assertEqual(self.status(), "stale")

    def test_cli_gate(self):
        self.plan()
        args = ["-C", str(self.root), "gate"]
        self.assertEqual(cli.main(args), 1)
        p = self.dir / "report.review.json"

        def gate():
            p.write_text(json.dumps(self.receipt()), encoding="utf-8")
            return cli.main(args + [str(p)])

        self.assertEqual(gate(), 1)
        self.unit()
        self.assertEqual(gate(), 0)
        self.unit()
        self.assertEqual(cli.main(args + [str(p)]), 2)
        p.write_bytes(b" " * 1048577)
        self.assertEqual(cli.main(args + [str(p)]), 2)


if __name__ == "__main__":
    unittest.main()
