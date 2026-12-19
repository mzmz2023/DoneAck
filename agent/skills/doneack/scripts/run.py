"""Run this skill's private copy of DoneAck, independent of the reviewed repository."""

from pathlib import Path
import sys

folder = Path(__file__).resolve().parent
if not (folder / "doneack" / "cli.py").is_file():
    raise SystemExit("技能文件不完整，请从 DoneAck 工作台部署完整技能。")
sys.path.insert(0, str(folder))
from doneack.cli import main

raise SystemExit(main())
