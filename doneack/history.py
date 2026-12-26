"""Local multi-round verification history, lifecycle analysis, and bounded rework policy."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path

from . import acceptance as ac
from . import core

HISTORY_SCHEMA = "doneack-history/1"
ROUND_SCHEMA = "doneack-round/1"
REVIEW_SCHEMA = "doneack-review/1"
DEFAULT_LIMIT = 3
MIN_LIMIT = 1
MAX_LIMIT = 20
MAX_ROUNDS = 50
MAX_EXTENSIONS = 20
MAX_HISTORY_BYTES = 2 * 1024 * 1024
ISO_TZ_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)

EVIDENCE_STATES = {
    "manual",
    "ready",
    "missing",
    "failed",
    "incomplete",
    "stale",
    "removed",
    "unknown",
}
DECISION_STATES = {"pending", "accepted", "rework", "unknown", "none"}
OUTCOME_STATES = {
    "in_progress",
    "rework_requested",
    "blocked",
    "awaiting_human",
    "accepted",
    "paused",
    "unknown",
}
ROUND_SOURCES = {"report", "doneack-round/1", "doneack-review/1", "cli"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
DEMO_KEY = re.compile(r"^demo-evidence-\d+$")
SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


def parse_iso_time(value):
    """Return UTC epoch seconds for a strict timezone-aware ISO 8601 timestamp, else None."""
    if not isinstance(value, str) or not ISO_TZ_RE.fullmatch(value):
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(dt.timezone.utc).timestamp()


def round_is_closed_cycle(rnd):
    """True only when a round achieved full verified human sign-off for every criterion."""
    criteria = rnd.get("criteria") or []
    return (
        rnd.get("outcome") == "accepted"
        and len(criteria) > 0
        and all(
            c.get("decision") == "accepted"
            and c.get("evidenceStatus") in ("manual", "ready")
            for c in criteria
        )
    )


def rework_cycle_stats(rounds):
    """Return (consecutive_rework_used, total_rework_rounds)."""
    total = 0
    consecutive = 0
    for rnd in rounds:
        if rnd.get("rework"):
            total += 1
            consecutive += 1
        if round_is_closed_cycle(rnd):
            consecutive = 0
    return consecutive, total


def valid_evidence_key(value, workspace=""):
    if not isinstance(value, str):
        return False
    if HEX64.fullmatch(value):
        return True
    return workspace == "demo" and bool(DEMO_KEY.fullmatch(value))


def definition_digest(title, kind):
    return hashlib.sha256(
        json.dumps([title, kind], ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]


def empty_history(workspace, project="", limit=DEFAULT_LIMIT):
    return {
        "schema": HISTORY_SCHEMA,
        "workspace": workspace,
        "project": project,
        "limit": limit,
        "extensions": [],
        "rounds": [],
    }


def history_path(root: Path) -> Path:
    return core.home_for(root) / "history.json"


def _valid_str(value, maxlen, *, allow_empty=True, single_line=False):
    if not isinstance(value, str):
        return False
    if len(value) > maxlen:
        return False
    if not allow_empty and not value.strip():
        return False
    if single_line and any(ord(c) < 32 or ord(c) == 127 for c in value):
        return False
    return True


def _valid_id_list(values, limit=100, item_max=300):
    if not isinstance(values, list) or len(values) > limit:
        return False
    return all(_valid_str(v, item_max, allow_empty=False, single_line=True) for v in values)


def validate_history(payload, workspace):
    """Strictly validate a doneack-history/1 document for a specific workspace."""
    if (
        not isinstance(payload, dict)
        or payload.get("schema") != HISTORY_SCHEMA
        or not isinstance(workspace, str)
        or not workspace
        or payload.get("workspace") != workspace
    ):
        raise core.LensError("请选择本仓库对应的复验历史文件（doneack-history/1）。")

    project = payload.get("project", "")
    if not _valid_str(project, 200, allow_empty=True, single_line=True):
        raise core.LensError("复验历史格式无效（project）。")

    limit = payload.get("limit", DEFAULT_LIMIT)
    if type(limit) is not int or not (MIN_LIMIT <= limit <= MAX_LIMIT):
        raise core.LensError(f"返工轮次上限须为 {MIN_LIMIT} 至 {MAX_LIMIT} 的整数。")

    raw_ext = payload.get("extensions", [])
    if not isinstance(raw_ext, list) or len(raw_ext) > MAX_EXTENSIONS:
        raise core.LensError("复验历史格式无效（extensions）。")
    extensions = []
    seen_ext = set()
    for ext in raw_ext:
        if not isinstance(ext, dict):
            raise core.LensError("复验历史格式无效（extension 项）。")
        eid = ext.get("id")
        if not isinstance(eid, str) or not SAFE_ID.fullmatch(eid) or eid in seen_ext:
            raise core.LensError("复验历史包含无效或重复的延长记录编号。")
        seen_ext.add(eid)
        frm = ext.get("fromLimit")
        to = ext.get("toLimit")
        reason = ext.get("reason", "")
        moment = ext.get("time", "")
        if (
            type(frm) is not int
            or type(to) is not int
            or not (MIN_LIMIT <= frm <= MAX_LIMIT)
            or not (MIN_LIMIT <= to <= MAX_LIMIT)
            or not _valid_str(reason, 300, allow_empty=False)
            or not _valid_str(moment, 64, allow_empty=True, single_line=True)
        ):
            raise core.LensError("复验历史延长记录字段无效。")
        extensions.append(
            {
                "id": eid,
                "time": moment,
                "fromLimit": frm,
                "toLimit": to,
                "reason": reason.strip(),
            }
        )

    raw_rounds = payload.get("rounds", [])
    if not isinstance(raw_rounds, list) or len(raw_rounds) > MAX_ROUNDS:
        raise core.LensError(f"复验历史轮次数量无效（最多 {MAX_ROUNDS} 轮）。")
    rounds = []
    seen_rounds = set()
    for idx, rnd in enumerate(raw_rounds, 1):
        if not isinstance(rnd, dict):
            raise core.LensError("复验历史轮次格式无效。")
        rid = rnd.get("id")
        if not isinstance(rid, str) or not SAFE_ID.fullmatch(rid) or rid in seen_rounds:
            raise core.LensError("复验历史包含无效或重复的轮次编号。")
        seen_rounds.add(rid)

        rework = rnd.get("rework", False)
        if type(rework) is not bool:
            raise core.LensError("复验历史轮次 rework 字段无效。")
        parent_id = rnd.get("parentId")
        if parent_id is not None and (
            not isinstance(parent_id, str) or not SAFE_ID.fullmatch(parent_id)
        ):
            raise core.LensError("复验历史轮次 parentId 无效。")
        source = rnd.get("source", "report")
        if source not in ROUND_SOURCES:
            raise core.LensError("复验历史轮次 source 无效。")
        outcome = rnd.get("outcome", "unknown")
        if outcome not in OUTCOME_STATES:
            raise core.LensError("复验历史轮次 outcome 无效。")
        created_at = rnd.get("createdAt", "")
        revision = rnd.get("revision", "")
        head = rnd.get("head", "")
        branch = rnd.get("branch", "")
        fp = rnd.get("fingerprint", "")
        plan_digest = rnd.get("planDigest", "")
        plan_title = rnd.get("planTitle", "")
        if not (
            _valid_str(created_at, 64, single_line=True)
            and _valid_str(revision, 128, single_line=True)
            and _valid_str(head, 64, single_line=True)
            and _valid_str(branch, 200, single_line=True)
            and _valid_str(fp, 128, single_line=True)
            and _valid_str(plan_digest, 128, single_line=True)
            and _valid_str(plan_title, 200, single_line=True)
        ):
            raise core.LensError("复验历史轮次元数据字段无效。")

        raw_diff = rnd.get("diff") or {}
        if not isinstance(raw_diff, dict):
            raise core.LensError("复验历史 diff 字段无效。")
        diff = {}
        for key in ("added", "removed", "changed", "evidenceChanged", "reusable"):
            vals = raw_diff.get(key, [])
            if not _valid_id_list(vals, limit=80, item_max=32):
                raise core.LensError(f"复验历史 diff.{key} 无效。")
            diff[key] = list(vals)

        raw_criteria = rnd.get("criteria")
        if not isinstance(raw_criteria, list) or len(raw_criteria) > 80:
            raise core.LensError("复验历史验收项列表无效。")
        criteria = []
        seen_cids = set()
        for item in raw_criteria:
            if not isinstance(item, dict):
                raise core.LensError("复验历史验收项格式无效。")
            cid = item.get("id")
            if not isinstance(cid, str) or not ac.ID.fullmatch(cid) or cid in seen_cids:
                raise core.LensError("复验历史包含无效或重复的验收编号。")
            seen_cids.add(cid)
            title = item.get("title", "")
            kind = item.get("kind", "")
            if (
                not isinstance(title, str)
                or not title.strip()
                or len(title.strip()) > 300
                or any(ord(c) < 32 or ord(c) == 127 for c in title)
                or kind not in ac.KINDS
            ):
                raise core.LensError(f"复验历史 {cid} 的标题或类型无效。")
            ev_key = item.get("evidenceKey")
            if ev_key is not None and ev_key != "" and not valid_evidence_key(ev_key, workspace):
                raise core.LensError(f"复验历史 {cid} 的证据键格式无效。")
            ev_key = ev_key if valid_evidence_key(ev_key, workspace) else None
            ev_status = item.get("evidenceStatus", "unknown")
            decision = item.get("decision", "unknown")
            reason = item.get("reason", "")
            failure_summary = item.get("failureSummary", "")
            if (
                ev_status not in EVIDENCE_STATES
                or decision not in DECISION_STATES
                or not _valid_str(reason, 1600)
                or not _valid_str(failure_summary, 300)
            ):
                raise core.LensError(f"复验历史 {cid} 的状态或说明无效。")
            unmet = item.get("unmet", [])
            failed_cases = item.get("failedCases", [])
            if not _valid_id_list(unmet) or not _valid_id_list(failed_cases):
                raise core.LensError(f"复验历史 {cid} 的用例列表无效。")
            exit_code = item.get("exitCode")
            if exit_code is not None and type(exit_code) is not int:
                raise core.LensError(f"复验历史 {cid} 的退出码无效。")
            criteria.append(
                {
                    "id": cid,
                    "title": title,
                    "kind": kind,
                    "defDigest": definition_digest(title, kind),
                    "evidenceKey": ev_key,
                    "evidenceStatus": ev_status,
                    "decision": decision,
                    "reason": reason if reason.strip() else "",
                    "unmet": list(dict.fromkeys(unmet)),
                    "failedCases": list(dict.fromkeys(failed_cases)),
                    "exitCode": exit_code,
                    "failureSummary": failure_summary,
                }
            )
        pending_issues = sum(
            1
            for c in criteria
            if c["decision"] == "rework"
            or c["evidenceStatus"] in ("missing", "failed", "incomplete", "stale")
        )
        rounds.append(
            {
                "id": rid,
                "seq": idx,
                "rework": rework,
                "parentId": parent_id,
                "createdAt": created_at,
                "source": source,
                "revision": revision,
                "head": head,
                "branch": branch,
                "fingerprint": fp,
                "planDigest": plan_digest,
                "planTitle": plan_title,
                "outcome": outcome,
                "pendingIssues": pending_issues,
                "diff": diff,
                "criteria": criteria,
            }
        )

    return {
        "schema": HISTORY_SCHEMA,
        "workspace": workspace,
        "project": project,
        "limit": limit,
        "extensions": extensions,
        "rounds": rounds,
    }


def load_history(root: Path):
    """Load local workspace history safely. Returns (history, warning_message)."""
    workspace = core.home_for(root).name
    path = history_path(root)
    if not path.exists():
        return empty_history(workspace, root.name), ""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_HISTORY_BYTES:
        return empty_history(workspace, root.name), "本机历史记录文件大小或类型异常，已忽略。"
    try:
        raw = core.read_json(path)
        return validate_history(raw, workspace), ""
    except (OSError, ValueError, core.LensError) as exc:
        return empty_history(workspace, root.name), f"本机历史记录已损坏，未覆盖现有数据：{exc}"


def save_history(root: Path, doc):
    workspace = core.home_for(root).name
    clean = validate_history(doc, workspace)
    raw = json.dumps(clean, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_HISTORY_BYTES:
        raise core.LensError("复验历史超过 2 MiB 上限，请先备份全部历史并归档。")
    core.write_file(history_path(root), raw)
    return clean


def _failed_cases_for(row):
    result = row.get("result") or {}
    cases = result.get("cases") or {}
    failed = sorted(
        name
        for name, outcome in cases.items()
        if outcome in ("failed", "error", "unexpected", "unverified")
    )
    unmet = list(row.get("unmet") or [])
    return failed, unmet


def _failure_summary(row, failed_cases, unmet):
    status = row.get("status", "unknown")
    result = row.get("result") or {}
    code = result.get("code")
    if status in ("ready", "manual"):
        return ""
    parts = [status]
    if code is not None:
        parts.append(f"退出码 {code}")
    focus = failed_cases or unmet
    if focus:
        parts.append("用例 " + "、".join(focus[:3]))
    return " · ".join(parts)[:300]


def round_from_evidence(report, votes=None, *, rework=False, parent_id=None, source="report", round_id=None):
    """Build a lightweight doneack-history/1 round entry from live evidence + optional votes."""
    criteria = []
    votes = votes or {}
    for row in report.get("criteria", []):
        cid = row["id"]
        vote = votes.get(cid) if isinstance(votes.get(cid), dict) else {}
        decision = vote.get("decision", "pending")
        if decision not in ("pending", "accepted", "rework"):
            decision = "pending"
        if decision == "accepted" and row["status"] not in ("manual", "ready"):
            decision = "pending"
        reason = vote.get("note", "") if isinstance(vote.get("note"), str) else ""
        reason = reason if reason.strip() else ""
        failed_cases, unmet = _failed_cases_for(row)
        result = row.get("result") or {}
        criteria.append(
            {
                "id": cid,
                "title": row["title"],
                "kind": row["kind"],
                "defDigest": definition_digest(row["title"], row["kind"]),
                "evidenceKey": row.get("evidenceKey"),
                "evidenceStatus": row["status"],
                "decision": decision,
                "reason": reason,
                "unmet": unmet,
                "failedCases": failed_cases,
                "exitCode": result.get("code") if type(result.get("code")) is int else None,
                "failureSummary": _failure_summary(row, failed_cases, unmet),
            }
        )
    has_rework = any(c["decision"] == "rework" for c in criteria)
    has_blocked = any(
        c["evidenceStatus"] in ("missing", "failed", "incomplete", "stale")
        for c in criteria
    )
    all_accepted = bool(criteria) and all(
        c["decision"] == "accepted" and c["evidenceStatus"] in ("manual", "ready")
        for c in criteria
    )
    outcome = (
        "accepted"
        if all_accepted
        else "rework_requested"
        if has_rework
        else "blocked"
        if has_blocked
        else "awaiting_human"
    )
    rid = round_id or (
        "rnd-"
        + hashlib.sha256(
            json.dumps(
                [report.get("revision", ""), parent_id or "", bool(rework), criteria],
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()[:12]
    )
    return {
        "id": rid,
        "seq": 1,
        "rework": bool(rework),
        "parentId": parent_id,
        "createdAt": report.get("time", ""),
        "source": source,
        "revision": report.get("revision", ""),
        "head": report.get("head", ""),
        "branch": report.get("branch", ""),
        "fingerprint": report.get("fingerprint", ""),
        "planDigest": ac.digest(
            {"title": report.get("title", ""), "criteria": [{k: r[k] for k in ("id", "title", "kind") if k in r} for r in criteria]}
        ),
        "planTitle": report.get("title", ""),
        "outcome": outcome,
        "pendingIssues": sum(
            1
            for c in criteria
            if c["decision"] == "rework"
            or c["evidenceStatus"] in ("missing", "failed", "incomplete", "stale")
        ),
        "diff": {
            "added": [],
            "removed": [],
            "changed": [],
            "evidenceChanged": [],
            "reusable": [],
        },
        "criteria": criteria,
    }


def round_from_legacy_round(payload, workspace):
    """Convert a doneack-round/1 file into a single history round without fabricating missing data."""
    if (
        not isinstance(payload, dict)
        or payload.get("schema") != ROUND_SCHEMA
        or payload.get("workspace") != workspace
    ):
        raise core.LensError("请选择本仓库上轮保存的 .round.json 文件。")
    raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list) or not (1 <= len(raw_rows) <= 80):
        raise core.LensError("上轮记录格式无效。")
    criteria = []
    seen = set()
    for row in raw_rows:
        if not isinstance(row, dict):
            raise core.LensError("上轮记录格式无效。")
        cid = row.get("id")
        if not isinstance(cid, str) or not ac.ID.fullmatch(cid) or cid in seen:
            raise core.LensError("上轮记录包含无效或重复的验收编号。")
        seen.add(cid)
        title = row.get("title", "")
        kind = row.get("kind", "")
        if (
            not isinstance(title, str)
            or not title.strip()
            or len(title.strip()) > 300
            or any(ord(c) < 32 or ord(c) == 127 for c in title)
            or kind not in ac.KINDS
        ):
            raise core.LensError("上轮记录格式无效。")
        ev_key = row.get("key")
        if ev_key is not None and ev_key != "" and not valid_evidence_key(ev_key, workspace):
            raise core.LensError("上轮记录证据键无效。")
        ev_key = ev_key if valid_evidence_key(ev_key, workspace) else None
        prev = row.get("previous", "")
        if not isinstance(prev, str) or len(prev) > 1600:
            raise core.LensError("上轮记录格式无效。")
        prev = prev if prev.strip() else ""
        criteria.append(
            {
                "id": cid,
                "title": title,
                "kind": kind,
                "defDigest": definition_digest(title, kind),
                "evidenceKey": ev_key,
                "evidenceStatus": "unknown",
                "decision": "rework" if prev else "unknown",
                "reason": prev,
                "unmet": [],
                "failedCases": [],
                "exitCode": None,
                "failureSummary": "",
            }
        )
    digest = hashlib.sha256(
        json.dumps(criteria, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
    return {
        "id": "legacy-" + digest,
        "seq": 1,
        "rework": False,
        "parentId": None,
        "createdAt": "",
        "source": ROUND_SCHEMA,
        "revision": "",
        "head": "",
        "branch": "",
        "fingerprint": "",
        "planDigest": "",
        "planTitle": "",
        "outcome": "rework_requested" if any(c["reason"] for c in criteria) else "unknown",
        "pendingIssues": sum(1 for c in criteria if c["decision"] == "rework"),
        "diff": {
            "added": [],
            "removed": [],
            "changed": [],
            "evidenceChanged": [],
            "reusable": [],
        },
        "criteria": criteria,
    }


def merge_history(existing, incoming, workspace):
    """Idempotently merge incoming history into existing history without duplicating rounds."""
    base = validate_history(existing, workspace)
    inc = validate_history(incoming, workspace)
    rounds = list(base["rounds"])
    seen_ids = {r["id"] for r in rounds}
    seen_rework_keys = {
        (r["parentId"], r["revision"])
        for r in rounds
        if r["rework"] and r["revision"]
    }
    for rnd in inc["rounds"]:
        if rnd["id"] in seen_ids:
            continue
        if rnd["rework"] and rnd["revision"] and (rnd["parentId"], rnd["revision"]) in seen_rework_keys:
            continue
        if len(rounds) >= MAX_ROUNDS:
            raise core.LensError(
                f"合并后超过 {MAX_ROUNDS} 轮，未写入历史。请先备份全部历史并归档旧记录。"
            )
        rounds.append(rnd)
        seen_ids.add(rnd["id"])
        if rnd["rework"] and rnd["revision"]:
            seen_rework_keys.add((rnd["parentId"], rnd["revision"]))

    extensions = list(base["extensions"])
    seen_ext = {e["id"] for e in extensions}
    for ext in inc["extensions"]:
        if ext["id"] in seen_ext:
            continue
        if len(extensions) >= MAX_EXTENSIONS:
            raise core.LensError(
                f"合并后超过 {MAX_EXTENSIONS} 条调整记录，未写入历史。请先备份全部历史并归档。"
            )
        extensions.append(ext)
        seen_ext.add(ext["id"])

    # Sort extensions deterministically by true UTC epoch; invalid/empty timestamps never override valid ones.
    valid_timed = []
    untimed = []
    for ext in extensions:
        epoch = parse_iso_time(ext.get("time", ""))
        if epoch is not None:
            valid_timed.append((epoch, ext["id"], ext))
        else:
            untimed.append(ext)
    valid_timed.sort(key=lambda entry: (entry[0], entry[1]))
    extensions = [entry[2] for entry in valid_timed] + untimed

    if valid_timed:
        limit = valid_timed[-1][2]["toLimit"]
    elif not base["rounds"] and not base["extensions"] and not inc["extensions"]:
        # Without any valid extension audit record, imports may only tighten (never silently raise) the limit.
        limit = min(base["limit"], inc["limit"])
    else:
        limit = base["limit"]

    for i, rnd in enumerate(rounds, 1):
        rnd["seq"] = i

    return validate_history(
        {
            "schema": HISTORY_SCHEMA,
            "workspace": workspace,
            "project": base["project"] or inc["project"],
            "limit": limit,
            "extensions": extensions,
            "rounds": rounds,
        },
        workspace,
    )


def _round_matches_legacy(round_entry, legacy_round):
    if round_entry["id"] == legacy_round["id"]:
        return True
    a = round_entry.get("criteria", [])
    b = legacy_round.get("criteria", [])
    if len(a) != len(b):
        return False
    for item, other in zip(a, b):
        if (
            item["id"] != other["id"]
            or item["title"] != other["title"]
            or item["kind"] != other["kind"]
            or item.get("evidenceKey") != other.get("evidenceKey")
        ):
            return False
        if other["reason"]:
            if item["decision"] != "rework" or item["reason"] != other["reason"]:
                return False
        elif item["decision"] == "rework":
            return False
    return True


SESSION_SCHEMA = "doneack-session/1"
MAX_SESSION_BYTES = 5 * 1024 * 1024


def _verify_session_history(raw, workspace):
    """Verify doneack-session/1 integrity digest and extract its optional historySummary."""
    if not isinstance(raw, dict) or raw.get("schema") != SESSION_SCHEMA:
        raise core.LensError("统一存档格式无效。")
    if raw.get("workspace") != workspace:
        raise core.LensError("无法导入其他工作区的统一存档。")
    integrity = raw.get("integrity")
    if (
        not isinstance(integrity, dict)
        or integrity.get("algorithm") != "sha256"
        or not isinstance(integrity.get("digest"), str)
        or not HEX64.fullmatch(integrity["digest"])
    ):
        raise core.LensError("统一存档缺少完整性校验摘要。")
    canonical = json.dumps(
        {
            "schema": raw.get("schema"),
            "workspace": raw.get("workspace"),
            "project": raw.get("project"),
            "title": raw.get("title"),
            "revision": raw.get("revision"),
            "savedAt": raw.get("savedAt"),
            "progress": raw.get("progress"),
            "roundSnapshot": raw.get("roundSnapshot"),
            "annotations": raw.get("annotations"),
            "historySummary": raw.get("historySummary"),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf8")
    if hashlib.sha256(canonical).hexdigest() != integrity["digest"]:
        raise core.LensError("统一存档完整性校验未通过，文件可能已损坏或被修改。")
    hist = raw.get("historySummary")
    if hist is not None:
        return validate_history(hist, workspace)
    rs = raw.get("roundSnapshot")
    if isinstance(rs, dict) and rs.get("schema") == ROUND_SCHEMA:
        rnd = round_from_legacy_round(rs, workspace)
        doc = empty_history(workspace, str(raw.get("project") or ""), DEFAULT_LIMIT)
        doc["rounds"] = [rnd]
        return doc
    raise core.LensError("统一存档中不包含可导入的历史记录。")


def inspect_history_import(existing, incoming, workspace):
    """Inspect merge stats and detect whether incoming extensions would raise local rework limit."""
    base = validate_history(existing, workspace)
    inc = validate_history(incoming, workspace)
    seen_ids = {r["id"] for r in base["rounds"]}
    seen_rework_keys = {
        (r.get("parentId"), r.get("revision"))
        for r in base["rounds"]
        if r["rework"] and r["revision"]
    }
    new_rounds = 0
    duplicate_rounds = 0
    for rnd in inc["rounds"]:
        rk = (rnd.get("parentId"), rnd.get("revision"))
        if rnd["id"] in seen_ids or (rnd["rework"] and rnd["revision"] and rk in seen_rework_keys):
            duplicate_rounds += 1
        else:
            new_rounds += 1
            seen_ids.add(rnd["id"])
            if rnd["rework"] and rnd["revision"]:
                seen_rework_keys.add(rk)
    seen_ext = {e["id"] for e in base["extensions"]}
    new_extensions = [e for e in inc["extensions"] if e["id"] not in seen_ext]
    merged_full = merge_history(base, inc, workspace)
    raises_limit = merged_full["limit"] > base["limit"]
    raising_extensions = [e for e in new_extensions if e["toLimit"] > base["limit"]] if raises_limit else []
    merged_preserve = (
        validate_history(
            {
                **merged_full,
                "limit": base["limit"],
                "extensions": [dict(e) for e in base["extensions"]],
            },
            workspace,
        )
        if raises_limit
        else merged_full
    )
    return {
        "new_rounds": new_rounds,
        "duplicate_rounds": duplicate_rounds,
        "new_extensions_count": len(new_extensions),
        "current_limit": base["limit"],
        "incoming_limit": merged_full["limit"],
        "raises_limit": raises_limit,
        "raising_extensions": raising_extensions,
        "merged_full": merged_full,
        "merged_preserve_limit": merged_preserve,
    }


def _resolve_import_doc(root: Path, path: Path, existing, workspace):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SESSION_BYTES:
        raise core.LensError("请提供 5 MiB 以内的有效 JSON 文件。")
    raw = core.read_json(path)
    if not isinstance(raw, dict):
        raise core.LensError("导入文件格式无效。")
    schema = raw.get("schema")
    if schema == HISTORY_SCHEMA:
        if path.stat().st_size > MAX_HISTORY_BYTES:
            raise core.LensError("复验历史文件超过 2 MiB 上限。")
        return validate_history(raw, workspace), HISTORY_SCHEMA
    if schema == SESSION_SCHEMA:
        return _verify_session_history(raw, workspace), SESSION_SCHEMA
    if schema == ROUND_SCHEMA:
        if path.stat().st_size > MAX_HISTORY_BYTES:
            raise core.LensError("上轮记录超过 2 MiB 上限。")
        rnd = round_from_legacy_round(raw, workspace)
        if any(_round_matches_legacy(r, rnd) for r in existing["rounds"]):
            return existing, ROUND_SCHEMA
        incoming = empty_history(workspace, root.name, existing["limit"])
        incoming["rounds"] = [rnd]
        return incoming, ROUND_SCHEMA
    if schema == REVIEW_SCHEMA:
        if path.stat().st_size > 1024 * 1024:
            raise core.LensError("客户回执超过 1 MiB 上限。")
        report = core.evidence(root)
        ac.evaluate(report, raw)
        rnd = round_from_evidence(report, raw.get("votes"), rework=False, source=REVIEW_SCHEMA)
        incoming = empty_history(workspace, root.name, existing["limit"])
        incoming["rounds"] = [rnd]
        return incoming, REVIEW_SCHEMA
    raise core.LensError("仅支持 doneack-history/1、doneack-session/1、doneack-round/1 或 doneack-review/1 文件。")


def inspect_import_file(root: Path, path: Path):
    """Preview merge stats and limit changes before modifying local history.json."""
    workspace = core.home_for(root).name
    existing, warning = load_history(root)
    if warning:
        raise core.LensError(warning + " 请先检查或移除损坏的历史文件后再导入。")
    incoming, source_schema = _resolve_import_doc(root, path, existing, workspace)
    plan = inspect_history_import(existing, incoming, workspace)
    plan["source_schema"] = source_schema
    return plan


def import_file_with_stats(root: Path, path: Path, allow_limit_increase: bool = False):
    """Import supported JSON into local history.json, refusing silent limit escalation by default."""
    plan = inspect_import_file(root, path)
    blocked_escalation = bool(plan["raises_limit"] and not allow_limit_increase)
    target = plan["merged_preserve_limit"] if blocked_escalation else plan["merged_full"]
    saved = save_history(root, target)
    stats = {
        "source_schema": plan["source_schema"],
        "new_rounds": plan["new_rounds"],
        "duplicate_rounds": plan["duplicate_rounds"],
        "new_extensions_count": 0 if blocked_escalation else plan["new_extensions_count"],
        "current_limit": saved["limit"],
        "incoming_limit": plan["incoming_limit"],
        "limit_escalation_blocked": blocked_escalation,
        "raising_extensions": plan["raising_extensions"],
    }
    return saved, stats


def import_file(root: Path, path: Path, allow_limit_increase: bool = False):
    """Import doneack-history/1, doneack-session/1, doneack-round/1, or doneack-review/1."""
    saved, _ = import_file_with_stats(root, path, allow_limit_increase=allow_limit_increase)
    return saved


def extend_limit(root: Path, new_limit: int, reason: str):
    """Explicitly update rework limit with a traceable audit record."""
    if type(new_limit) is not int or not (MIN_LIMIT <= new_limit <= MAX_LIMIT):
        raise core.LensError(f"返工轮次上限须为 {MIN_LIMIT} 至 {MAX_LIMIT} 的整数。")
    reason = (reason or "").strip()
    if not reason or len(reason) > 300:
        raise core.LensError("请填写 1 至 300 字的调整/延长说明。")
    doc, warning = load_history(root)
    if warning:
        raise core.LensError(warning + " 请先检查或移除损坏的历史文件后再调整上限。")
    old_limit = doc["limit"]
    if new_limit == old_limit:
        raise core.LensError("新上限与当前上限相同，请输入不同的轮次数。")
    if len(doc["extensions"]) >= MAX_EXTENSIONS:
        raise core.LensError("延长记录已达上限，请先导出归档当前历史。")
    doc["limit"] = new_limit
    doc["extensions"].append(
        {
            "id": "ext-" + os.urandom(4).hex(),
            "time": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
            "fromLimit": old_limit,
            "toLimit": new_limit,
            "reason": reason,
        }
    )
    return save_history(root, doc)


def detect_repeat_failure(entries, workspace=""):
    """Explainable repeated-failure detection for one criterion's chronological entries.

    Only compares consecutive entries with identical (title, kind). Never merges distinct
    failed test cases into a single confirmed root cause.
    """
    if len(entries) < 2:
        return {
            "level": "none",
            "kind": "none",
            "consecutiveFailures": 1 if entries and entries[-1]["evidenceStatus"] in ("failed", "incomplete") else 0,
            "consecutiveReworks": 1 if entries and entries[-1]["decision"] == "rework" else 0,
            "detail": "",
        }

    latest = entries[-1]
    # Walk backwards while definition (title, kind) stays identical.
    same_def = [latest]
    for prev in reversed(entries[:-1]):
        if prev["title"] == latest["title"] and prev["kind"] == latest["kind"]:
            same_def.append(prev)
        else:
            break
    same_def.reverse()

    consecutive_reworks = 0
    for item in reversed(same_def):
        if item["decision"] == "rework":
            consecutive_reworks += 1
        else:
            break

    consecutive_failures = 0
    for item in reversed(same_def):
        if item["evidenceStatus"] in ("failed", "incomplete"):
            consecutive_failures += 1
        else:
            break

    if len(same_def) < 2:
        return {
            "level": "none",
            "kind": "none",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": "",
        }

    prev = same_def[-2]
    prev_cases = set(prev.get("failedCases") or prev.get("unmet") or [])
    curr_cases = set(latest.get("failedCases") or latest.get("unmet") or [])
    shared_cases = sorted(prev_cases & curr_cases)
    keys_valid = valid_evidence_key(prev.get("evidenceKey"), workspace) and valid_evidence_key(
        latest.get("evidenceKey"), workspace
    )
    same_key = keys_valid and prev["evidenceKey"] == latest["evidenceKey"]

    # 1. Same unittest case failing consecutively -> confirmed
    if consecutive_failures >= 2 and shared_cases:
        return {
            "level": "confirmed",
            "kind": "same_test_failed",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": f"同一用例连续 {consecutive_failures} 轮失败：" + "、".join(shared_cases[:5]),
        }

    # 2. Unchanged tracked files/evidence resubmitted while previous round was rejected or failing -> confirmed
    prev_unresolved = prev["decision"] == "rework" or prev["evidenceStatus"] in (
        "failed",
        "incomplete",
        "stale",
        "missing",
    )
    curr_unresolved = latest["decision"] == "rework" or latest["evidenceStatus"] in (
        "failed",
        "incomplete",
        "stale",
        "missing",
    )
    if same_key and prev_unresolved and latest["decision"] != "accepted":
        return {
            "level": "confirmed",
            "kind": "unchanged_resubmit",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": "跟踪文件、条目定义与执行记录均未变化（证据键一致），却重复提交复验。",
        }

    # 3. Same command exit code failing consecutively with unchanged command -> confirmed if same non-zero code & same status
    if (
        latest["kind"] == "command"
        and consecutive_failures >= 2
        and prev.get("exitCode") is not None
        and prev.get("exitCode") == latest.get("exitCode")
        and prev["evidenceStatus"] == latest["evidenceStatus"]
    ):
        return {
            "level": "suspected",
            "kind": "same_command_exit",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": f"命令检查连续 {consecutive_failures} 轮以相同退出码（{latest['exitCode']}）失败，仅凭退出码无法确认根因完全一致。",
        }

    # 4. Different failed test cases -> explicitly do NOT merge as confirmed same root cause!
    if consecutive_failures >= 2 and prev_cases and curr_cases and not shared_cases:
        return {
            "level": "suspected",
            "kind": "different_test_failed",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": "同编号连续失败，但失败用例不同（不能判定为同一根因）。",
        }

    # 5. Consecutive manual/human rejections with changed evidence -> suspected (cannot prove same root cause from notes alone)
    if consecutive_reworks >= 2:
        return {
            "level": "suspected",
            "kind": "consecutive_rework",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": f"同一验收项连续 {consecutive_reworks} 轮被人工退回，但证据已变化或缺少细粒度证据，仅凭退回说明无法断定根因完全一致。",
        }

    # 6. Missing historical details on unresolved item -> unknown
    if curr_unresolved and (not keys_valid or prev["evidenceStatus"] == "unknown"):
        return {
            "level": "unknown",
            "kind": "insufficient_history",
            "consecutiveFailures": consecutive_failures,
            "consecutiveReworks": consecutive_reworks,
            "detail": "历史记录缺少完整证据键或执行状态（可能来自旧版记录），无法判断是否为重复失败。",
        }

    return {
        "level": "none",
        "kind": "none",
        "consecutiveFailures": consecutive_failures,
        "consecutiveReworks": consecutive_reworks,
        "detail": "",
    }


def analyze(history_doc, report):
    """Combine persisted multi-round history with LIVE workspace evidence.

    History never overrides live evidence or produces implicit acceptance.
    """
    workspace = report["workspace"]
    rounds = history_doc.get("rounds", [])
    limit = history_doc.get("limit", DEFAULT_LIMIT)
    extensions = history_doc.get("extensions", [])
    rework_used, total_rework_rounds = rework_cycle_stats(rounds)
    current_round = len(rounds) if rounds else 1

    # Build per-criterion history from saved rounds
    per_id = {}
    for rnd in rounds:
        for item in rnd.get("criteria", []):
            per_id.setdefault(item["id"], []).append((rnd, item))

    current_by_id = {row["id"]: row for row in report.get("criteria", [])}
    criteria_summary = []
    repeated_failures = []
    unresolved = []

    # Current criteria
    for row in report.get("criteria", []):
        cid = row["id"]
        past = per_id.get(cid, [])
        failed_cases, unmet = _failed_cases_for(row)
        live_entry = {
            "id": cid,
            "title": row["title"],
            "kind": row["kind"],
            "defDigest": definition_digest(row["title"], row["kind"]),
            "evidenceKey": row.get("evidenceKey"),
            "evidenceStatus": row["status"],
            "decision": "pending",
            "reason": "",
            "unmet": unmet,
            "failedCases": failed_cases,
            "exitCode": (row.get("result") or {}).get("code"),
            "failureSummary": _failure_summary(row, failed_cases, unmet),
        }
        # Avoid double-counting if the latest saved round already corresponds to the exact current revision
        entries = [item for _, item in past]
        latest_saved_round = past[-1][0] if past else None
        same_as_latest = (
            latest_saved_round is not None
            and latest_saved_round.get("revision") == report.get("revision")
            and latest_saved_round.get("revision") != ""
        )
        if same_as_latest:
            # Preserve recorded decision for display, but NEVER trust saved evidence over live evidence.
            live_entry["decision"] = entries[-1]["decision"]
            live_entry["reason"] = entries[-1]["reason"]
            if live_entry["decision"] == "accepted" and row["status"] not in ("manual", "ready"):
                live_entry["decision"] = "pending"
            eval_entries = entries[:-1] + [live_entry]
        else:
            eval_entries = entries + [live_entry]

        repeat = detect_repeat_failure(eval_entries, workspace)
        prev_item = entries[-1] if (entries and not same_as_latest) else (entries[-2] if len(entries) >= 2 else None)

        def_changed = (
            prev_item is not None
            and (prev_item["title"] != row["title"] or prev_item["kind"] != row["kind"])
        )
        prev_unresolved = prev_item is not None and (
            prev_item["decision"] == "rework"
            or prev_item["evidenceStatus"] in ("failed", "incomplete", "stale")
        )
        ev_changed = (
            prev_item is not None
            and not def_changed
            and valid_evidence_key(prev_item.get("evidenceKey"), workspace)
            and valid_evidence_key(row.get("evidenceKey"), workspace)
            and prev_item["evidenceKey"] != row["evidenceKey"]
        )

        # Lifecycle determination (strictly separate from evidence_status and decision)
        ev = row["status"]
        dec = live_entry["decision"]
        repeat_detail = repeat["detail"]
        if def_changed and prev_unresolved:
            lifecycle = "removed_or_changed"
            if not repeat_detail:
                repeat_detail = "该验收项上轮检查未通过或已被退回，本轮名称或验证方式已变化，不能自动视为已修复。"
        elif dec == "accepted" and ev in ("manual", "ready"):
            lifecycle = "accepted"
        elif repeat["level"] == "confirmed":
            lifecycle = "repeat_failed"
        elif dec == "rework":
            lifecycle = "rework_returned"
        elif ev == "ready":
            lifecycle = "passed_awaiting_human"
        elif ev_changed and ev in ("stale", "missing", "incomplete", "manual"):
            lifecycle = "changed_awaiting_reverify"
        elif ev in ("failed", "incomplete", "stale", "missing"):
            lifecycle = "blocked" if entries or ev != "missing" else "unverified"
        else:
            lifecycle = "unverified"

        if lifecycle != "accepted":
            unresolved.append(cid)
        if repeat["level"] in ("confirmed", "suspected"):
            repeated_failures.append(
                {
                    "id": cid,
                    "level": repeat["level"],
                    "kind": repeat["kind"],
                    "consecutive_failures": repeat["consecutiveFailures"],
                    "consecutive_reworks": repeat["consecutiveReworks"],
                    "detail": repeat_detail,
                }
            )
        criteria_summary.append(
            {
                "id": cid,
                "title": row["title"],
                "kind": row["kind"],
                "evidence_status": ev,
                "last_decision": dec,
                "lifecycle": lifecycle,
                "consecutive_failures": repeat["consecutiveFailures"],
                "consecutive_reworks": repeat["consecutiveReworks"],
                "repeat_level": repeat["level"],
                "repeat_detail": repeat_detail,
            }
        )

    # Removed criteria that existed in prior rounds
    for cid, past in per_id.items():
        if cid in current_by_id:
            continue
        last_item = past[-1][1]
        removed_consec = 0
        for _, hist_item in reversed(past):
            if hist_item["decision"] == "rework":
                removed_consec += 1
            else:
                break
        if last_item["decision"] == "rework" or last_item["evidenceStatus"] in ("failed", "incomplete", "stale"):
            unresolved.append(cid)
        criteria_summary.append(
            {
                "id": cid,
                "title": last_item["title"],
                "kind": last_item["kind"],
                "evidence_status": "removed",
                "last_decision": last_item["decision"],
                "lifecycle": "removed_or_changed",
                "consecutive_failures": 0,
                "consecutive_reworks": removed_consec,
                "repeat_level": "none",
                "repeat_detail": "已从本轮清单移除，不能视为已解决。",
            }
        )

    confirmed_repeats = [r for r in repeated_failures if r["level"] == "confirmed"]
    stop_reasons = []
    if rework_used >= limit and unresolved:
        stop_reasons.append(f"已达到连续返工上限（{rework_used} / {limit} 轮），默认暂停继续返工，等待人工决定。")
    if confirmed_repeats:
        stop_reasons.append(
            "检测到确认重复失败项（" + "、".join(r["id"] for r in confirmed_repeats) + "），建议暂停自动返工并由人工介入排查。"
        )
    paused = bool(stop_reasons)

    return {
        "current_round": current_round,
        "rework_used": rework_used,
        "total_rework_rounds": total_rework_rounds,
        "rework_limit": limit,
        "paused": paused,
        "needs_intervention": paused,
        "stop_reasons": stop_reasons,
        "repeated_failures": repeated_failures,
        "unresolved": unresolved,
        "criteria": criteria_summary,
        "rounds": [
            {
                "id": r["id"],
                "seq": r["seq"],
                "rework": r["rework"],
                "parent_id": r["parentId"],
                "created_at": r["createdAt"],
                "source": r["source"],
                "outcome": r["outcome"],
                "pending_issues": r["pendingIssues"],
            }
            for r in rounds
        ],
        "extensions": extensions,
    }
