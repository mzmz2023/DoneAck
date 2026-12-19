import sys

if sys.version_info < (3, 10):
    raise SystemExit("DoneAck needs Python 3.10 or newer.")
from doneack.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
