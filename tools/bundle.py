"""Build or verify the two offline ZIP downloads from explicit file lists."""

import argparse
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent.skill import RUNTIME

COMMON = ["doneack/" + name for name in RUNTIME]
BUNDLES = {
    "DoneAck-Desktop": COMMON + [
        "Start.cmd", "run.py", "doneack/__main__.py", "doneack/gui.py",
        "examples/DoneAck-Demo.html", "examples/try-checkout.html", "docs/architecture.md", "README.md",
    ],
    "DoneAck-Agent": COMMON + [
        "agent/Start-Agent.cmd", "agent/__init__.py", "agent/deploy.py",
        "agent/server.py", "agent/skill.py", "agent/README.md",
        "agent/skills/doneack/SKILL.md", "agent/skills/doneack/agents/openai.yaml",
        "agent/skills/doneack/scripts/run.py",
    ],
}


def bundle(name, files, check):
    path = ROOT / "downloads" / (name + ".zip")
    contents = {}
    for filename in files:
        data = (ROOT / filename).read_bytes().replace(b"\r\n", b"\n")
        if filename.endswith(".cmd"):
            data = data.replace(b"\n", b"\r\n")
        contents[name + "/" + filename] = data
    if check:
        with ZipFile(path) as archive:
            if archive.namelist() != list(contents) or any(
                archive.read(key) != data for key, data in contents.items()
            ):
                raise SystemExit(f"{name} 已过期，请运行 python tools/bundle.py")
    else:
        path.parent.mkdir(exist_ok=True)
        with ZipFile(path, "w") as archive:
            for key, data in contents.items():
                archive.writestr(ZipInfo(key), data, compress_type=ZIP_DEFLATED)
    print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, files in BUNDLES.items():
        bundle(name, files, args.check)
