"""Compare DoneAck checkouts on disposable Git repositories. Run from the repository root."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time

parser = argparse.ArgumentParser()
parser.add_argument("--checkout", type=Path, default=Path.cwd())
parser.add_argument("--mode", choices=["typical", "bulk"], default="typical")
parser.add_argument("--runs", type=int, default=3)
parser.add_argument("--files", type=int)
args = parser.parse_args()
checkout = args.checkout.resolve()
sys.path.insert(0, str(checkout))
from doneack import core, cli, acceptance


def fixture(repo):
    def git(*cmd):
        subprocess.run(["git", "-C", str(repo), *cmd], check=True)
    git("init", "-q")
    git("config", "core.autocrlf", "false")
    bulk = args.mode == "bulk"
    count = args.files or (20 if bulk else 600)
    paths = []
    for i in range(count):
        p = repo / f"src/group{i // 50}" / (f"labels{i}.txt" if bulk else f"m{i}.py")
        p.parent.mkdir(parents=True, exist_ok=True)
        body = ("".join(f"key{n}\nold value {n}\n" for n in range(2500)) if bulk else
                "".join(f"def value_{n}():\n    return {n}\n" for n in range(40)))
        p.write_bytes(body.encode())
        paths.append(p)
    git("add", ".")
    git("-c", "user.name=Bench", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "start")
    for p in paths if bulk else paths[::10]:
        p.write_bytes(p.read_bytes().replace(b"old value", b"new value") if bulk
                      else p.read_bytes() + b"\n# TODO: review\n")


def pages(repo):
    proc = subprocess.Popen([sys.executable, str(checkout / "agent/server.py"), "--repo", str(repo)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    times, files = [], []
    offset = 0
    try:
        while offset is not None:
            req = dict(jsonrpc="2.0", method="tools/call", id=offset,
                       params=dict(name="doneack_structure", arguments=dict(offset=offset)))
            start = time.perf_counter()
            proc.stdin.write(json.dumps(req).encode() + b"\n")
            proc.stdin.flush()
            reply = json.loads(proc.stdout.readline())["result"]["structuredContent"]
            times.append(time.perf_counter() - start)
            files.extend(reply["files"])
            offset = reply["next_offset"]
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
    assert len(files) == reply["total"]
    print("pages", len(times), "first", round(times[0], 5),
          "next median", round(median(times[1:]), 6) if len(times) > 1 else None,
          "total", round(sum(times), 5), "digest", digest(files), flush=True)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve() / "repo"
    root.mkdir()
    os.environ["DONEACK_HOME"] = str(root.parent / "private")
    fixture(root)
    print(checkout, args.mode, flush=True)
    for action in ["report", "gate"]:
        times = []
        for _ in range(args.runs):
            start = time.perf_counter()
            if action == "report":
                r = core.review(root)
                cli.render(r)
            else:
                acceptance.evaluate(getattr(core, "evidence", core.review)(root))
            times.append(time.perf_counter() - start)
            print(action, round(times[-1], 5), flush=True)
        print("median", round(median(times), 5),
              digest([r["files"], r["structure"]]) if action == "report" else "", flush=True)
    if args.mode == "typical":
        pages(root)
