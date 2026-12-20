"""Child process for explicitly requested unittest runs. Never loaded from repository settings."""

import ast
import inspect
import json
import sys
import textwrap
import unittest
from pathlib import Path


def assertion_count(test):
    """Static hints only. Helper methods and runtime control flow are unknown."""
    try:
        method = getattr(type(test), test._testMethodName)
        tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
    except (AttributeError, OSError, TypeError, ValueError, SyntaxError, RecursionError):
        return None
    return sum(
        isinstance(node, ast.Assert) or
        (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
         and node.func.attr.startswith("assert"))
        for node in ast.walk(tree)
    )


class EvidenceResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = {}
        self.sources = {}
        self.assertions = {}
        self.incomplete = False

    def record(self, test, outcome):
        name = test.id()
        if len(self.cases) >= 2000 or not isinstance(name, str) or not 0 < len(name) <= 300:
            self.incomplete = True
            return
        try:
            source = Path(inspect.getfile(type(test))).resolve().relative_to(Path.cwd().resolve()).as_posix()
        except (OSError, TypeError, ValueError, RuntimeError):
            source = None
        if self.sources.setdefault(name, source) != source:
            self.sources[name] = None
            self.incomplete = True
        if name in self.cases and self.cases[name] != "passed":
            return
        self.cases[name] = outcome
        count = assertion_count(test)
        if count is not None:
            self.assertions[name] = count

    def addSuccess(self, test):
        self.record(test, "passed")
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.record(test, "failed")
        super().addFailure(test, err)

    def addError(self, test, err):
        self.record(test, "error")
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.record(getattr(test, "test_case", test), "skipped")
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self.record(test, "expected")
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.record(test, "unexpected")
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.record(test, "failed")
        super().addSubTest(test, subtest, err)


def run():
    outfile, folder, pattern, keyword = sys.argv[1:]
    sys.path.insert(0, str(Path.cwd()))
    loader = unittest.TestLoader()
    if keyword:
        loader.testNamePatterns = ["*" + keyword + "*"]
    tests = loader.discover(folder, pattern=pattern)
    result = unittest.TextTestRunner(verbosity=2, resultclass=EvidenceResult).run(tests)
    ran = result.testsRun - len(result.skipped) - len(result.expectedFailures)
    Path(outfile).write_text(
        json.dumps(
            {
                "ran": max(0, ran),
                "skipped": len(result.skipped),
                "expectedFailures": len(result.expectedFailures),
                "cases": result.cases,
                "sources": result.sources,
                "assertions": result.assertions,
            }
        ),
        encoding="utf8",
    )
    if not result.wasSuccessful():
        return 1
    if result.incomplete:
        print("DoneAck: incomplete case list. Narrow the test selection (2000 IDs, 300 chars each).",
              file=sys.stderr)
        return 5
    return 0 if ran > 0 else 5


if __name__ == "__main__":
    raise SystemExit(run())
