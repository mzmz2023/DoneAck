"""Read a Git worktree without checking out files, changing the index or running project hooks."""

from __future__ import annotations

import base64
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import time
import sys
import stat
import subprocess
import tempfile
from itertools import islice
from pathlib import Path

from . import features, hints

MAX_FILE = 256 * 1024
MAX_LINES = 5000
MAX_SCAN = 320 * 1024 * 1024
MAX_SNAPSHOT = 48 * 1024 * 1024
MAX_ROWS = 22000
MAX_CHANGES = 1500
MAX_PREVIEW = 3000000
MAX_PATHS = 50000


class LensError(Exception):
    pass


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def write_file(path, raw):
    """Atomic, user-private on POSIX."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
            tmp = Path(fp.name)
            fp.write(raw)
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def write_json(path, obj):
    write_file(
        path, json.dumps(obj, ensure_ascii=True, separators=(",", ":")).encode("utf8")
    )


def read_json(path):
    try:
        return json.loads(path.read_bytes())
    except (ValueError, OSError, RecursionError) as e:
        raise LensError(f"无法读取本机记录 {path.name}，请检查数据目录。") from e


def git(root, *args, optional=False, data=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
    )
    result = subprocess.run(
        [
            "git",
            "--no-pager",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=/dev/null",
            "-C",
            str(root),
            *args,
        ],
        input=data,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env=env,
    )
    if result.returncode:
        if optional:
            return b""
        why = result.stderr.decode(errors="replace").strip()
        raise LensError(why or "无法读取 Git 项目。")
    return result.stdout


def repo_root(folder):
    root = git(folder, "rev-parse", "--show-toplevel").decode("utf-8").rstrip("\r\n")
    if not root:
        raise LensError("请选择有工作区的 Git 项目。")
    return Path(root).resolve()


def home_for(root):
    base = Path(
        os.getenv("DONEACK_HOME")
        or (Path(os.getenv("LOCALAPPDATA") or Path.home()) / ".doneack")
    )
    if base.resolve().is_relative_to(root):
        raise LensError(
            "数据目录不能位于被审查的项目中，请将 DONEACK_HOME 指向项目外。"
        )
    key = hashlib.sha256(os.fsencode(str(root))).hexdigest()[:16]
    return base.resolve() / key


def ref_id(root, ref="HEAD"):
    result = git(
        root,
        "rev-parse",
        "--verify",
        "--end-of-options",
        ref + "^{commit}",
        optional=True,
    )
    if result:
        return result.decode().strip()
    if ref == "HEAD" and git(root, "symbolic-ref", "-q", "HEAD", optional=True):
        return ""
    raise LensError("没有找到该提交或分支，请检查对比起点。")


def secret(path):
    if path.lower() in (".codex/config.toml", ".mcp.json"):
        return True
    name = path.split("/")[-1].lower()
    if re.fullmatch(r"(?:auth[_-])?tokens?\.(?:py|[jt]sx?|go|rs|java|cs)", name):
        return False
    return (
        name.startswith((".env", "id_rsa", "id_dsa", "id_ed25519", "id_ecdsa"))
        or name
        in {
            ".netrc",
            ".npmrc",
            ".pypirc",
            ".git-credentials",
            "credentials",
            "kubeconfig",
            "auth.json",
            "keyfile.json",
            "private_key",
            ".envrc",
        }
        or name.endswith((".key", ".pem", ".p12", ".pfx", ".kdbx", ".jks"))
        or bool(
            re.search(
                r"(^|[._-])(credentials?|secrets?|service[-_]?account|tokens?)([._-]|$)",
                name,
            )
        )
    )


def test_file(path):
    return bool(
        re.search(
            r"(^|/)(__tests__|tests?|specs?)/|(^|/)(tests?|specs?)[_.-]|[._-](test|spec)s?\.|(Test|Tests|Spec)\.",
            path,
        )
    )


def text_reason(path, data):
    if secret(path):
        return "敏感文件，仅展示路径"
    if b"\0" in data:
        return "二进制文件"
    try:
        s = data.decode("utf-8")
    except UnicodeDecodeError:
        return "非 UTF-8 文件"
    if s.count("\n") > MAX_LINES or any(len(line) > 5000 for line in s.split("\n")):
        return "行数过多或含超长行"
    return ""


def encode(path, data):
    reason = text_reason(path, data)
    if reason:
        return {"reason": reason}
    return {"body": base64.b64encode(data).decode("ascii")}


def payload(entry):
    return base64.b64decode(entry["body"]) if entry else b""


def safe_path(root, name):
    # Never traverse symlink/junction parents or leave this checkout.
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise LensError("Git 返回了无效路径。")
    current = root
    for part in parts[:-1]:
        current /= part
        try:
            info = current.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        if stat.S_ISLNK(info.st_mode) or (
            os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            return None
    return root / name


def read_tree(root, commit):
    if not commit:
        return {}
    items = git(root, "ls-tree", "-r", "-z", "-l", commit).split(b"\0")
    tree = {}
    for entry in items:
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, typ, oid, size = meta.decode().split()
        record = dict(mode=mode, oid=oid, size=0 if size == "-" else int(size))
        if typ != "blob" or mode == "120000":
            record["reason"] = "符号链接或子模块"
        elif secret(path.decode()):
            record["reason"] = "敏感文件，仅展示路径"
        elif record["size"] > MAX_FILE:
            record["reason"] = "文件大于 256 KiB"
        tree[path.decode()] = record
    return tree


def load_blobs(root, base, names):
    """Read only changed, displayable Git blobs. No textconv or external diff."""
    wanted = [
        p
        for p in names
        if p in base and "reason" not in base[p] and "body" not in base[p]
    ]
    for i in range(0, len(wanted), 40):
        batch = wanted[i : i + 40]
        data = "".join(base[p]["oid"] + "\n" for p in batch).encode()
        result = git(root, "cat-file", "--batch", data=data)
        pos = 0
        for p in batch:
            end = result.index(b"\n", pos)
            head = result[pos:end].split()
            if len(head) != 3 or head[1] != b"blob":
                raise LensError("有本地 Git 对象不可用。")
            pos = end + 1
            blob = result[pos : pos + int(head[2])]
            base[p].update(encode(p, blob))
            pos += int(head[2]) + 1


SOURCE = set("py pyw js jsx ts tsx vue svelte mjs cjs go rs java kt swift c cpp h hpp cs php rb html css scss sql sh ps1 dart".split())
DECLARATION = re.compile(
    r"^\s*(?:(?:export|default|async|pub|public|private|static|abstract)\s+)*"
    r"(?:(?:def|class|function|interface|enum|fn|func|struct)\s+([^\W\d]\w{0,79})\b"
    r"|(?:const|let|var)\s+([^\W\d]\w{0,79})\s*=\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>))"
)


def outline(path, data=None, deleted=False):
    ext = Path(path).suffix.lower()[1:]
    if test_file(path):
        role = "测试"
    elif ext in SOURCE:
        role = "实现"
    elif ext in ("md", "rst", "txt", "adoc"):
        role = "文档"
    elif ext in ("toml", "json", "ini", "yaml", "yml", "xml", "cfg"):
        role = "配置与数据"
    else:
        role = "其他"
    symbols = []
    result = dict(path=path, role=role, symbols=symbols, deleted=deleted)
    if ext in SOURCE and data and not text_reason(path, data):
        lines = data.decode("utf8").splitlines()
        result["_refs"] = list(islice(features.candidates(path, lines), 24))
        findings = hints.scan(lines, role == "测试")
        if findings:
            result["findings"] = findings
        for line, content in enumerate(lines, 1):
            match = DECLARATION.match(content)
            if match:
                symbols.append([line, match[1] or match[2]])
                if len(symbols) >= 12:
                    break
    return result


def worktree(root, *, keep=True, baseline=None, structure=None):
    tracked = git(root, "ls-files", "--cached", "--stage", "--others",
                  "--exclude-standard", "-t", "-z").split(b"\0")
    modes = {}
    other_names = set()
    for item in tracked:
        if not item:
            continue
        if item.startswith(b"? "):
            if b"__pycache__" not in item[2:].split(b"/"):
                other_names.add(item[2:].decode())
            continue
        info, filename = item.split(b"\t", 1)
        flag, mode, _, stage = info.split()
        if flag == b"S":
            raise LensError(
                "发现稀疏检出或 skip-worktree 路径。请使用完整检出的仓库，以免误报文件删除。"
            )
        if stage != b"0":
            raise LensError("检测到未解决的 Git 冲突，请先处理冲突。")
        modes[filename.decode()] = mode.decode()
    names = sorted(set(modes) | other_names)
    if len(names) > MAX_PATHS:
        raise LensError("项目文件超过 5 万，请先忽略依赖和构建产物。")
    alg = git(root, "rev-parse", "--show-object-format").decode().strip()
    use_exec = (
        os.name != "nt"
        and git(root, "config", "--bool", "core.filemode", optional=True).strip()
        != b"false"
    )
    tree, total, kept = {}, 0, 0
    for name in names:
        path = safe_path(root, name)
        if path is None:
            continue
        try:
            info = path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        if stat.S_ISLNK(info.st_mode):
            data = os.fsencode(os.readlink(path))
            mode, reason = "120000", "符号链接或子模块"
        elif stat.S_ISDIR(info.st_mode):
            # Nested repositories and submodules are out of scope.
            continue
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
            if total > MAX_SCAN:
                raise LensError(
                    "项目扫描量超过 320 MiB，请忽略大型依赖、数据及构建产物。"
                )
            executable = (
                (info.st_mode & stat.S_IXUSR)
                if use_exec
                else modes.get(name) == "100755"
            )
            mode = "100755" if executable else "100644"
            reason = (
                "敏感文件，仅展示路径"
                if secret(name)
                else "文件大于 256 KiB"
                if info.st_size > MAX_FILE
                else ""
            )
            data = None
        else:
            continue
        size = len(data) if data is not None else info.st_size
        h = hashlib.new(alg, usedforsecurity=False)
        h.update(f"blob {size}\0".encode())
        if data is None:
            with path.open("rb") as f:
                if reason or not keep:
                    while chunk := f.read(131072):
                        h.update(chunk)
                else:
                    data = f.read(MAX_FILE + 1)
                    if len(data) != size:
                        raise LensError("扫描期间文件发生变化，请重试。")
                    h.update(data)
        else:
            h.update(data)
        entry = dict(oid=h.hexdigest(), mode=mode, size=size)
        if structure is not None and mode != "120000" and not secret(name):
            structure.append(outline(name, data))
        if reason:
            entry["reason"] = reason
        elif keep and (baseline is None or not same(baseline.get(name), entry)):
            entry.update(encode(name, data))
            if "body" in entry:
                kept += size
                if kept > MAX_SNAPSHOT:
                    raise LensError("本次需保留的文本超过 48 MiB，请缩小项目范围。")
        tree[name] = entry
    return tree


def same(a, b):
    return bool(a and b and a["oid"] == b["oid"] and a["mode"] == b["mode"])


def fingerprint(tree):
    keys = [(k, v["mode"], v["oid"]) for k, v in sorted(tree.items())]
    return hashlib.sha256(json.dumps(keys).encode()).hexdigest()


def snapshot(root, name):
    home_for(root)
    tree = worktree(root)
    moment = now()
    tag = (
        "snap-"
        + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        + "-"
        + os.urandom(3).hex()
    )
    meta = dict(
        id=tag,
        created=time.time_ns(),
        name=name.strip()[:80] or "任务起点",
        time=moment,
        head=ref_id(root),
    )
    folder = home_for(root) / "snapshots"
    write_json(folder / (tag + ".json"), tree)
    write_json(folder / (tag + ".meta"), meta)
    return meta


def snapshots(root):
    records = (read_json(p) for p in (home_for(root) / "snapshots").glob("snap-*.meta"))
    return sorted(records, key=lambda r: r.get("created", 0), reverse=True)


def drop_snapshot(root, tag):
    if not any(s["id"] == tag for s in snapshots(root)) or not re.fullmatch(
        r"snap-[0-9a-f-]+", tag
    ):
        raise LensError("找不到该快照。")
    folder = home_for(root) / "snapshots"
    for ext in (".meta", ".json"):
        (folder / (tag + ext)).unlink(missing_ok=True)


def previous_check(folder, item):
    """Changes to the plan invalidate evidence but must not erase unresolved failures."""
    for path in sorted(folder.glob("*.json"), reverse=True):
        record = read_json(path)
        if record.get("criterion") == item["id"] and record.get("kind") == item["kind"]:
            return record
    return {}


def track_cases(previous, item, stats, stable):
    cases = stats.get("cases", {})
    origins = previous.get("origins", {})
    sources = stats.get("sources", {})
    for name, outcome in cases.items():
        source = sources.get(name)
        if outcome in ("passed", "failed", "error", "unexpected"):
            # unittest discovery drops the start directory from the module name.
            module = name.rsplit(".", 2)[0].replace(".", "/") + ".py"
            linked = [p for p in item.get("links", []) if p == module or p.endswith("/" + module)]
            if len(linked) == 1:
                origins[name] = linked[0]
            elif name not in origins and source and (not linked or source in linked):
                origins[name] = source
        if not source or source != origins.get(name):
            if outcome == "passed":
                cases[name] = "unverified"
            stats.get("assertions", {}).pop(name, None)
    stats["origins"] = origins
    failed = {t for t, result in cases.items() if result in ("failed", "error", "unexpected")
              and not t.startswith("unittest.loader._FailedTest.") and "(" not in t}
    passed = {t for t, result in cases.items() if result == "passed"}
    pending = set(previous.get("pending", [])) | failed
    if stable:
        pending -= passed
    if not item.get("tests"):
        stats["baseline"] = previous.get("baseline") or sorted(failed | passed)
    peak = previous.get("peak", {})
    for name, count in stats.get("assertions", {}).items():
        peak[name] = max(peak.get(name, 0), count)
    stats.update(pending=sorted(pending), peak=peak,
                 weakened=sorted(t for t, n in stats.get("assertions", {}).items() if n < peak[t]))


def check(root, cmd, label="", *, criterion="", unit=None, log=None):
    """Only an explicit caller can start a process. Never run plan text."""
    from . import acceptance as ac

    plan = ac.read_plan(root)
    kind = "unittest" if unit is not None else "command"
    item = ac.find(plan, criterion, kind)
    folder = home_for(root) / "checks"
    if unit is not None:
        test_dir, pattern, keyword = unit
        if not (root / test_dir).resolve().is_relative_to(root):
            raise LensError("测试目录必须在项目内。")
        cmd = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            Path(__file__).with_name("unittest_runner.py").read_text(encoding="utf8"),
        ]

    if not cmd:
        raise LensError("请在 -- 后指定要执行的命令。")
    start = now()
    start_tree = worktree(root, keep=False)
    before = ac.scope(start_tree, item)
    exe = Path(cmd[0]).name
    default = exe
    if (
        len(cmd) > 2
        and cmd[1] == "-m"
        and cmd[2] in ("unittest", "pytest", "compileall")
    ):
        default += " -m " + cmd[2]
    if len(cmd) > 1 and cmd[1] in ("test", "check", "build", "lint", "verify"):
        default += " " + cmd[1]
    # Use only the operator-specified command. Do not infer it from the repository.
    options = {}
    if log is not None:
        options.update(stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    stats = {}
    if unit is None:
        if item:
            signature = ac.digest([os.fsdecode(arg) for arg in cmd])
            bound = previous_check(folder, item).get("commandKey", signature)
            stats.update(commandKey=bound, commandMatches=signature == bound)
            if signature != bound and log is None:
                print("命令与该编号的首次记录不符，本次成功也不能用于签收。请重跑原命令或使用新编号。", file=sys.stderr)
        code = subprocess.run(cmd, cwd=root, shell=False, **options).returncode
    else:
        default = "unittest " + (keyword or pattern)
        with tempfile.TemporaryDirectory() as tmp:
            outfile = Path(tmp) / "counts.json"
            code = subprocess.run(
                cmd + [str(outfile), test_dir, pattern, keyword], cwd=root, shell=False, **options
            ).returncode
            if outfile.exists():
                raw = read_json(outfile)
                stats = {
                    k: v
                    for k, v in raw.items()
                    if k in ("ran", "skipped", "expectedFailures") and type(v) is int
                }
                cases = raw.get("cases", {})
                if (isinstance(cases, dict) and len(cases) <= 2000 and
                        all(ac.valid_text(t, 300) and v in ("passed", "failed", "error", "skipped",
                                                            "expected", "unexpected")
                            for t, v in cases.items())):
                    stats["cases"] = cases
                    stats["sources"] = {t: p for t, p in raw.get("sources", {}).items()
                                        if t in cases and ac.valid_text(p, 1024)
                                        and not Path(p).is_absolute() and ".." not in Path(p).parts}
                    stats["assertions"] = {t: n for t, n in raw.get("assertions", {}).items()
                                           if t in cases and type(n) is int and n >= 0}
            if code == 0 and stats.get("ran", 0) < 1:
                code = 5
    # Discovery reveals the actual test files only after execution.
    sources = stats.get("sources", {}).values()
    try:
        if sources:
            before = ac.scope(start_tree, item, sources)
        after = ac.scope(worktree(root, keep=False), item, sources)
    except LensError:
        after = "unknown"
    if item and unit is not None:
        track_cases(previous_check(folder, item), item, stats, before == after)
    key = str(time.time_ns()) + "-" + os.urandom(4).hex()
    record = dict(
        time=start,
        end=now(),
        name=(label.strip() or default)[:90],
        before=before,
        after=after,
        code=code,
        id=key,
        kind=kind,
        criterion=criterion,
        spec=ac.digest(plan) if item else "",
        **stats,
    )
    write_json(
        folder / (dt.datetime.now().strftime("%Y%m%d%H%M%S%f") + "-" + key + ".json"),
        record,
    )
    return code


def records(root, fp, plan=None, tree=None):
    from . import acceptance as ac

    items = []
    criteria = {i["id"]: i for i in plan["criteria"]} if plan else {}
    scopes = {}
    pending = set(criteria)
    for path in sorted((home_for(root) / "checks").glob("*.json"), reverse=True):
        if len(items) >= 40 and not pending:
            break
        item = read_json(path)
        cid = item.get("criterion")
        if len(items) >= 40 and cid not in pending:
            continue
        details = ac.CASE_FIELDS if cid in pending else ()
        pending.discard(cid)
        expected = fp
        if cid:
            if cid not in criteria or ac.digest(plan) != item.get("spec"):
                expected = None
            else:
                sources = frozenset(item.get("sources", {}).values())
                key = (cid, sources)
                if key not in scopes:
                    try:
                        scopes[key] = ac.scope(tree, criteria[cid], sources)
                    except LensError:
                        scopes[key] = None
                expected = scopes[key]
        item["state"] = (
            "changed"
            if item["before"] != item["after"]
            else "current"
            if item["after"] == expected
            else "stale"
        )
        items.append(
            {
                k: item[k]
                for k in (
                    "time",
                    "end",
                    "name",
                    "code",
                    "state",
                    "criterion",
                    "id",
                    "kind",
                    "ran",
                    "skipped",
                    "expectedFailures",
                    "commandMatches",
                    *details,
                )
                if k in item
            }
        )
    return items


def normalized(s):
    return s.decode("utf-8").replace("\r\n", "\n")


class LineMatcher(difflib.SequenceMatcher):
    """When all common lines are unique and ordered, every match is forced."""

    def get_matching_blocks(self):
        if self.bpopular or self.bjunk or len(self.a) < 100:
            return super().get_matching_blocks()
        blocks = []
        last_i = last_j = -2
        for i, line in enumerate(self.a):
            hits = self.b2j.get(line)
            if not hits:
                continue
            if len(hits) != 1 or hits[0] <= last_j:
                return super().get_matching_blocks()
            j = hits[0]
            if i == last_i + 1 and j == last_j + 1:
                x, y, length = blocks[-1]
                blocks[-1] = difflib.Match(x, y, length + 1)
            else:
                blocks.append(difflib.Match(i, j, 1))
            last_i, last_j = i, j
        blocks.append(difflib.Match(len(self.a), len(self.b), 0))
        return blocks


def changes(name, old, new, limit, budget, *, summary=False):
    flag = "A" if not old else "D" if not new else "M"
    out = dict(
        path=name,
        status=flag,
        test=test_file(name),
        plus=0,
        minus=0,
        rows=[],
        reason="",
        mode="",
        partial=False,
    )
    if old and new and old["mode"] != new["mode"]:
        out["mode"] = old["mode"] + " → " + new["mode"]
    for v in (old, new):
        if v and v.get("reason"):
            out["reason"] = v["reason"]
            return out
    a, b = normalized(payload(old)), normalized(payload(new))
    if a == b:
        if flag == "M" and not out["mode"]:
            return None
        out["reason"] = "仅文件模式发生变化" if out["mode"] else "空文件"
        return out
    if summary:
        return out
    left, right = a.splitlines(True), b.splitlines(True)
    seq = LineMatcher(None, left, right)
    rows = out["rows"]

    def add(row):
        nonlocal budget
        size = len(row[-1])
        if out["partial"] or len(rows) >= limit or size > budget:
            out["partial"] = True
            return
        budget -= size
        rows.append(row)

    for group in seq.get_grouped_opcodes(3):
        _, i, _, j, _ = group[0]
        _, _, u, _, v = group[-1]
        add(
            [
                "h",
                0,
                0,
                f"@@ -{i + 1 if u > i else i},{u - i} +{j + 1 if v > j else j},{v - j} @@",
            ]
        )
        for tag, i, u, j, v in group:
            if tag in ("replace", "delete"):
                out["minus"] += u - i
                for n in range(i, u):
                    add(["-", n + 1, 0, left[n].rstrip("\n")])
            if tag in ("replace", "insert"):
                out["plus"] += v - j
                for n in range(j, v):
                    add(["+", 0, n + 1, right[n].rstrip("\n")])
            if tag == "equal":
                for n in range(u - i):
                    add([" ", i + n + 1, j + n + 1, left[i + n].rstrip("\n")])
    if (left and not left[-1].endswith("\n")) or (
        right and not right[-1].endswith("\n")
    ):
        out["eof"] = (
            ("原文件" if left and not left[-1].endswith("\n") else "")
            + (" 新文件" if right and not right[-1].endswith("\n") else "")
            + " 末尾无换行"
        )
    return out


def review(root, base="HEAD", *, summary=False, status_only=False):
    from . import acceptance as ac

    plan = ac.read_plan(root)
    head = ref_id(root)
    if re.fullmatch(r"snap-\d{8}-\d{6}-[0-9a-f]{6}", base):
        meta = read_json(home_for(root) / "snapshots" / (base + ".meta"))
        before = read_json(home_for(root) / "snapshots" / (base + ".json"))
        label = meta["name"]
        detail = meta["time"] + " · " + base
    else:
        commit = head if base == "HEAD" else ref_id(root, base)
        before = read_tree(root, commit)
        label = (base + " · " + commit[:8]) if commit else "空仓库"
        detail = commit or "项目暂无提交"
    structure = []
    after = worktree(root, baseline=before, structure=None if status_only else structure)
    if not status_only:
        features.resolve(structure)
    candidates = sorted(
        p
        for p in before.keys() | after.keys()
        if not same(before.get(p), after.get(p))
        and before.get(p, {}).get("mode") != "160000"
    )
    if len(candidates) > MAX_PATHS:
        raise LensError("变动路径过多，请缩小比较范围。")
    files = []
    test_changes = {}
    rows, budget = MAX_ROWS, MAX_PREVIEW
    # Bounded batches prevent deleted or CRLF-normalized files from exhausting memory.
    for i in range(0, len(candidates), 40):
        subset = candidates[i : i + 40]
        load_blobs(root, before, subset)
        for path in subset:
            item = changes(path, before.get(path), after.get(path), min(rows, 2500),
                           budget, summary=status_only or (summary and not test_file(path)))
            if item:
                if not status_only and item["status"] == "D" and not secret(path) and before[path]["mode"] != "120000":
                    structure.append(outline(path, deleted=True))
                if not status_only and item["test"] and not item["partial"]:
                    hint = hints.removed_assertions(item["rows"])
                    if hint:
                        test_changes[path] = hint
                rows -= len(item["rows"])
                budget -= sum(len(row[-1]) for row in item["rows"])
                files.append(item)
                if len(files) > MAX_CHANGES:
                    raise LensError("变动文件超过 1500 个，请缩小比较范围。")
            if path in before:
                before[path].pop("body", None)
    for entry in structure:
        if entry["path"] in test_changes:
            entry.setdefault("findings", []).append(test_changes[entry["path"]])
    result = _evidence(root, plan, head, after)
    identity = hashlib.sha256((str(root) + detail + result["fingerprint"]).encode()).hexdigest()
    result.update(base=label, detail=detail, files=files, structure=structure, id=identity)
    if not status_only:
        from . import history as hist
        doc, warning = hist.load_history(root)
        result["history"] = doc
        if warning:
            result["historyWarning"] = warning
    return result


def evidence(root):
    """Rehash the current worktree without loading the baseline or producing a diff."""
    from . import acceptance as ac

    return _evidence(root, ac.read_plan(root), ref_id(root), worktree(root, keep=False))


def _evidence(root, plan, head, after):
    from . import acceptance as ac

    fp = fingerprint(after)
    branch = (
        git(root, "symbolic-ref", "--short", "-q", "HEAD", optional=True)
        .decode()
        .strip()
        or head[:8]
    )
    checks = records(root, fp, plan, after)
    criteria = ac.summarize(plan, checks)
    # Detailed case lists are already included in the matching criterion.
    checks = [{k: v for k, v in c.items() if k not in ac.CASE_FIELDS} for c in checks]
    workspace = home_for(root).name
    plan_digest = ac.digest(plan)
    revision = ac.digest([workspace, fp, head, branch, plan, criteria])
    for row in criteria:
        try:
            sources = row.get("result", {}).get("sources", {}).values()
            tracked = ac.scope(after, row, sources) if row.get("watch") else fp
        except LensError:
            tracked = None
        row["evidenceKey"] = ac.digest([tracked, row]) if tracked else None
    return dict(
        workspace=workspace,
        project=root.name,
        branch=branch,
        fingerprint=fp,
        planDigest=plan_digest,
        head=head[:8],
        time=now(),
        features=features.group(criteria),
        checks=checks,
        demo=False,
        title=plan["title"],
        criteria=criteria,
        revision=revision,
    )
