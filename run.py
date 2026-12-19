import sys

if sys.version_info < (3, 10):
    raise SystemExit("DoneAck needs Python 3.10 or newer.")
# The documented isolated invocation omits the launcher directory from sys.path.
if sys.flags.isolated:
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from doneack.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
