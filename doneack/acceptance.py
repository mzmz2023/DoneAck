"""Minimal acceptance plans. Repository data never supplies commands."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from pathlib import Path

from .core import LensError

PLAN_NAME = "doneack.json"
ID = re.compile(r"[A-Z][A-Z0-9_-]{0,31}")
KINDS = {"manual", "command", "unittest"}
SAMPLE = {
    "title": "项目交付验收",
    "criteria": [
        {"id": "AC-01", "title": "填写一个可以实际观察到的结果", "kind": "manual"},
        {"id": "AC-02", "title": "关键流程的测试通过", "kind": "unittest"},
    ],
}


def init_plan(root: Path, plan=None):
    target = root / PLAN_NAME
    plan = validate_plan(SAMPLE if plan is None else plan)
    raw = json.dumps(plan, ensure_ascii=False, indent=2) + "\n"
    if len(raw.encode("utf-8")) > 256 * 1024:
        raise LensError("清单超过 256 KiB，请精简验收项。")
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(raw)
    return target


def valid_text(val, maxlen):
    return (
        isinstance(val, str)
        and 0 < len(val.strip()) <= maxlen
        and all(c.isprintable() for c in val)
    )


def read_plan(root: Path):
    p = root / PLAN_NAME
    if p.is_symlink():
        raise LensError(f"{PLAN_NAME} 不能是符号链接。")
    if not p.exists():
        return {"title": root.name, "criteria": []}
    if not p.is_file() or p.stat().st_size > 256 * 1024:
        raise LensError(f"{PLAN_NAME} 必须是小于 256 KiB 的文件。")
    try:
        obj = json.loads(p.read_text(encoding="utf-8-sig"))
    except (ValueError, RecursionError) as err:
        raise LensError(f"{PLAN_NAME} JSON 格式错误。{err}") from err
    return validate_plan(obj)


def validate_plan(obj):
    if (
        not isinstance(obj, dict)
        or set(obj) - {"title", "criteria"}
        or not valid_text(obj.get("title"), 100)
    ):
        raise LensError(f"{PLAN_NAME} 须含 title 和 criteria。")
    items = obj.get("criteria")
    if not isinstance(items, list) or not 1 <= len(items) <= 80:
        raise LensError("请设置 1 至 80 条验收项。")
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) - {"id", "title", "kind", "watch", "links", "how"}:
            raise LensError(
                "仅支持 id、title、kind、watch、links、how，禁止在清单里配置可执行命令。"
            )
        cid = item.get("id")
        if not isinstance(cid, str) or not ID.fullmatch(cid) or cid in seen:
            raise LensError("请使用唯一的大写字母开头的编号，例如 AC-01。")
        seen.add(cid)
        if not valid_text(item.get("title"), 300) or item.setdefault(
            "kind", "manual"
        ) not in tuple(KINDS):
            raise LensError(
                f"{cid} 缺少标题或 kind 不属于 manual / command / unittest。"
            )
        if "how" in item and not valid_text(item["how"], 500):
            raise LensError(f"{cid} 的 how 应为 500 字以内的单行实现说明。")
        links = item.get("links", [])
        if (
            not isinstance(links, list) or len(links) > 30
            or any(not valid_text(p, 300) or any(c in p for c in "\\:*?")
                   or any(part in ("", ".", "..", ".git") for part in p.split("/"))
                   for p in links)
            or len(set(links)) != len(links)
        ):
            raise LensError(f"{cid} 的 links 需为最多 30 个不重复的仓库相对文件路径。")
        watch = item.get("watch", [])
        if (
            not isinstance(watch, list)
            or len(watch) > 30
            or any(
                not valid_text(g, 180)
                or g.startswith("/")
                or "\\" in g
                or ".." in g.split("/")
                for g in watch
            )
        ):
            raise LensError(f"{cid} watch 必须为仓库相对路径模式的数组。")
    return obj


def find(plan, cid, kind):
    if not cid:
        return None
    item = next((i for i in plan["criteria"] if i["id"] == cid), None)
    if item is None or item["kind"] != kind:
        raise LensError(f"清单中未找到类型为 {kind} 的 {cid}。")
    return item


def scope(tree, item):
    """By default track all project files. Opt-in watch patterns never exclude tests."""
    from .core import fingerprint, test_file

    watch = item.get("watch") if item else None
    if not watch:
        return fingerprint(tree)
    matched = {
        name: v
        for name, v in tree.items()
        if any(fnmatch.fnmatchcase(name, w) for w in watch)
    }
    if not matched:
        raise LensError(f"{item['id']} 的 watch 没有匹配任何路径。")
    matched.update(
        {name: v for name, v in tree.items()
         if name == PLAN_NAME or test_file(name) or name in item.get("links", [])}
    )
    return fingerprint(matched)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode("ascii")).hexdigest()


def summarize(plan, checks):
    rows = []
    for item in plan["criteria"]:
        row = dict(item)
        check = next((c for c in checks if c.get("criterion") == item["id"]), None)
        status = "manual" if item["kind"] == "manual" else "missing"
        if check and status != "manual":
            if check["state"] != "current" or check.get("kind") != item["kind"]:
                status = "stale"
            elif check["code"] != 0:
                status = "failed"
            elif item["kind"] == "unittest" and not check.get("ran", 0):
                status = "missing"
            else:
                status = "ready"
            row["result"] = {
                k: check[k]
                for k in ("name", "code", "time", "ran", "skipped", "id")
                if k in check
            }
        row["status"] = status
        rows.append(row)
    return rows


def read_receipt(path):
    from .core import read_json

    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise LensError("请提供 1 MiB 以内的 JSON 回执。")
    return read_json(path)


def evaluate(report, decisions=None):
    """No implicit approval. Human notes are local assertions, not a signature."""
    rows = report["criteria"]
    blockers = []
    if not rows:
        blockers.append("缺少验收清单")
    votes = {}
    if decisions is not None:
        if (
            not isinstance(decisions, dict)
            or decisions.get("schema") != "doneack-review/1"
            or decisions.get("revision") != report["revision"]
            or not isinstance(decisions.get("votes"), dict)
        ):
            raise LensError(
                "验收回执与当前项目、清单或执行记录不匹配，请重新生成并核对。"
            )
        votes = decisions["votes"]
        if set(votes) != {row["id"] for row in rows}:
            raise LensError("回执编号不完整或存在额外编号。")
    for row in rows:
        key = row["id"]
        if row["status"] not in ("manual", "ready"):
            blockers.append(key + " " + row["status"])
        vote = votes.get(key)
        if (
            not isinstance(vote, dict)
            or vote.get("decision") != "accepted"
            or not isinstance(vote.get("note"), str)
            or not vote["note"].strip()
            or len(vote["note"]) > 1600
        ):
            blockers.append(key + " 需要人工确认及说明")
    return {
        "pass": not blockers,
        "revision": report["revision"],
        "blockers": blockers,
        "criteria": [{"id": row["id"], "status": row["status"]} for row in rows],
    }
