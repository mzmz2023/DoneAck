"""Exercise a deployed skill outside the application and without site packages."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agent import skill


class SkillDeployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.skills = self.folder / "Agent 技能"
        self.target = self.skills / "doneack"

    def test_conflict_and_idempotence(self):
        self.assertEqual(skill.status(self.skills), "absent")
        subprocess.run([sys.executable, str(skill.HERE / "skill.py"),
                        "--skills-dir", str(self.skills)], check=True)
        self.assertEqual(skill.status(self.skills), "installed")
        self.assertEqual(skill.install(self.skills), self.target)
        entry = self.target / "SKILL.md"
        entry.write_text("personal", "utf8")
        self.assertEqual(skill.status(self.skills), "conflict")
        with self.assertRaises(FileExistsError):
            skill.install(self.skills)
        self.assertEqual(entry.read_text("utf8"), "personal")

    def test_standalone_review(self):
        skill.install(self.skills)
        repo = self.folder / "目标 项目"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "doneack.json").write_text(json.dumps({
            "title": "订单", "criteria": [{"id": "PAY", "title": "金额正确", "kind": "unittest"}]
        }), "utf8")
        (repo / "doneack.py").write_text("raise SystemExit(39)", "utf8")

        def run(*args, code=0):
            p = subprocess.run(
                [sys.executable, "-I", "-B", "-S", "-X", "utf8",
                 str(self.target / "scripts" / "run.py"), "-C", str(repo), *args],
                cwd=repo, capture_output=True, encoding="utf8",
                env=dict(os.environ, DONEACK_HOME=str(self.folder / "private")),
            )
            self.assertEqual(p.returncode, code, p.stderr)
            return p.stdout

        snap = run("snapshot", "交付前").strip()
        (repo / "price.py").write_text("amount = 150", "utf8")
        report = self.folder / "审查.html"
        run("report", "--base", snap, "--no-open", "-o", str(report))
        self.assertIn("price.py", report.read_text("utf8"))
        result = json.loads(run("gate", code=1))
        self.assertFalse(result["pass"])
        self.assertEqual(result["criteria"][0]["status"], "missing")
        self.assertEqual(sorted(p.name for p in repo.iterdir()),
                         [".git", "doneack.json", "doneack.py", "price.py"])
