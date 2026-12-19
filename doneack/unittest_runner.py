"""Child process for explicitly requested unittest runs. Never loaded from repository settings."""

import json
import sys
import unittest
from pathlib import Path


def run():
    outfile, folder, pattern, keyword = sys.argv[1:]
    sys.path.insert(0, str(Path.cwd()))
    loader = unittest.TestLoader()
    if keyword:
        loader.testNamePatterns = ["*" + keyword + "*"]
    tests = loader.discover(folder, pattern=pattern)
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    ran = result.testsRun - len(result.skipped) - len(result.expectedFailures)
    Path(outfile).write_text(
        json.dumps(
            {
                "ran": max(0, ran),
                "skipped": len(result.skipped),
                "expectedFailures": len(result.expectedFailures),
            }
        ),
        encoding="utf8",
    )
    if not result.wasSuccessful():
        return 1
    return 0 if ran > 0 else 5


if __name__ == "__main__":
    raise SystemExit(run())
