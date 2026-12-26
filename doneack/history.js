// Private report only. Multi-round history, lifecycle, repeat-failure detection, and bounded rework policy.
// Never exported to the customer acceptance page. History never overrides live workspace evidence.

const HISTORY_SCHEMA = "doneack-history/1";
const DEFAULT_REWORK_LIMIT = 3;
const MIN_REWORK_LIMIT = 1;
const MAX_REWORK_LIMIT = 20;
const MAX_HISTORY_ROUNDS = 50;
const MAX_HISTORY_EXTENSIONS = 20;
const MAX_HISTORY_BYTES = 2 * 1024 * 1024;

const historyEvidenceStates = {
  manual: "人工验收",
  ready: "证据就绪",
  missing: "缺少记录",
  failed: "执行失败",
  incomplete: "证据不足",
  stale: "需重新验证",
  removed: "本轮已移除",
  unknown: "未知",
};
const historyDecisionStates = {
  pending: "待确认",
  accepted: "人工接受",
  rework: "人工退回",
  unknown: "未知",
  none: "无",
};
const historyOutcomeLabels = {
  in_progress: "进行中",
  rework_requested: "已退回待返工",
  blocked: "证据阻塞",
  awaiting_human: "待人工确认",
  accepted: "已人工签收",
  paused: "已暂停待介入",
  unknown: "状态未知",
};
const lifecycleLabels = {
  unverified: "尚未验证",
  blocked: "证据阻塞",
  rework_returned: "人工退回",
  changed_awaiting_reverify: "证据已变化，等待复验",
  passed_awaiting_human: "测试通过，等待人工确认",
  accepted: "人工接受",
  repeat_failed: "重复失败",
  removed_or_changed: "已移除或定义变化",
};
const repeatLevelLabels = {
  confirmed: "确认重复失败",
  suspected: "疑似重复失败",
  unknown: "无法判断",
  none: "未见重复失败",
};
const historySources = new Set(["report", "doneack-round/1", "doneack-review/1", "cli"]);
const safeHistoryId = /^[A-Za-z0-9._:-]{1,64}$/;
const historyKinds = { manual: "人工检查", command: "命令检查", unittest: "Python 测试" };
const isoTzPattern = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|([+-])(\d{2}):(\d{2}))$/;

function parseIsoTime(value) {
  if (typeof value !== "string") return null;
  const m = isoTzPattern.exec(value);
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const hour = Number(m[4]);
  const minute = Number(m[5]);
  const second = Number(m[6]);
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59)
    return null;
  const cal = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
  if (
    cal.getUTCFullYear() !== year ||
    cal.getUTCMonth() !== month - 1 ||
    cal.getUTCDate() !== day
  )
    return null;
  let offsetMinutes = 0;
  if (m[8] !== "Z") {
    const oh = Number(m[10]);
    const om = Number(m[11]);
    if (oh > 23 || om > 59) return null;
    offsetMinutes = (m[9] === "+" ? 1 : -1) * (oh * 60 + om);
  }
  const fracMs = m[7] ? Number(m[7].slice(0, 3).padEnd(3, "0")) : 0;
  return cal.getTime() + fracMs - offsetMinutes * 60000;
}

function roundIsClosedCycle(rnd) {
  const criteria = Array.isArray(rnd?.criteria) ? rnd.criteria : [];
  return (
    rnd?.outcome === "accepted" &&
    criteria.length > 0 &&
    criteria.every(
      (c) => c.decision === "accepted" && ["manual", "ready"].includes(c.evidenceStatus),
    )
  );
}

function reworkCycleStats(rounds) {
  let total = 0;
  let consecutive = 0;
  for (const rnd of rounds || []) {
    if (rnd.rework) {
      total++;
      consecutive++;
    }
    if (roundIsClosedCycle(rnd)) consecutive = 0;
  }
  return { reworkUsed: consecutive, totalReworkRounds: total };
}

function historyKeyFor(workspace) {
  return "doneack.history.1." + workspace;
}

function historyValidEvidenceKey(value, workspace) {
  return (
    typeof value === "string" &&
    (/^[0-9a-f]{64}$/.test(value) ||
      (workspace === "demo" && /^demo-evidence-\d+$/.test(value)))
  );
}

function historyShortHash(textValue) {
  // Deterministic non-cryptographic digest for stable lightweight client IDs (not for security).
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  const str = String(textValue ?? "");
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 0x01000193) >>> 0;
    h2 = Math.imul(h2 ^ (ch + i), 0x85ebca6b) >>> 0;
  }
  return h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0");
}

function emptyHistory(workspace, project = "", limit = DEFAULT_REWORK_LIMIT) {
  return {
    schema: HISTORY_SCHEMA,
    workspace: workspace || "",
    project: project || "",
    limit,
    extensions: [],
    rounds: [],
  };
}

function validSingleLine(value, maxLen, allowEmpty = true) {
  if (typeof value !== "string") return false;
  if (!allowEmpty && !value.trim()) return false;
  if ([...value].length > maxLen) return false;
  return !/[\x00-\x1f\x7f]/.test(value);
}

function validIdArray(list, maxItems = 100, maxLen = 300) {
  return (
    Array.isArray(list) &&
    list.length <= maxItems &&
    list.every((v) => validSingleLine(v, maxLen, false))
  );
}

function validateHistory(payload, workspace) {
  if (
    !payload ||
    typeof payload !== "object" ||
    Array.isArray(payload) ||
    payload.schema !== HISTORY_SCHEMA ||
    typeof workspace !== "string" ||
    !workspace ||
    payload.workspace !== workspace
  ) {
    throw Error("请选择本仓库对应的复验历史文件（doneack-history/1）。");
  }
  const project = payload.project ?? "";
  if (!validSingleLine(project, 200, true)) throw Error("复验历史格式无效（project）。");
  const limit = payload.limit ?? DEFAULT_REWORK_LIMIT;
  if (!Number.isInteger(limit) || limit < MIN_REWORK_LIMIT || limit > MAX_REWORK_LIMIT)
    throw Error("返工轮次上限须为 1 至 20 的整数。");

  const rawExt = payload.extensions ?? [];
  if (!Array.isArray(rawExt) || rawExt.length > MAX_HISTORY_EXTENSIONS)
    throw Error("复验历史格式无效（extensions）。");
  const extensions = [];
  const seenExt = new Set();
  for (const ext of rawExt) {
    if (!ext || typeof ext !== "object" || Array.isArray(ext))
      throw Error("复验历史延长记录无效。");
    const { id, time = "", fromLimit, toLimit, reason = "" } = ext;
    if (
      typeof id !== "string" ||
      !safeHistoryId.test(id) ||
      seenExt.has(id) ||
      !Number.isInteger(fromLimit) ||
      !Number.isInteger(toLimit) ||
      fromLimit < MIN_REWORK_LIMIT ||
      fromLimit > MAX_REWORK_LIMIT ||
      toLimit < MIN_REWORK_LIMIT ||
      toLimit > MAX_REWORK_LIMIT ||
      typeof reason !== "string" ||
      !reason.trim() ||
      [...reason.trim()].length > 300 ||
      !validSingleLine(time, 64, true)
    )
      throw Error("复验历史延长记录字段无效。");
    seenExt.add(id);
    extensions.push({ id, time, fromLimit, toLimit, reason: reason.trim() });
  }

  const rawRounds = payload.rounds ?? [];
  if (!Array.isArray(rawRounds) || rawRounds.length > MAX_HISTORY_ROUNDS)
    throw Error("复验历史轮次数量无效。");
  const rounds = [];
  const seenRounds = new Set();
  for (const [idx, rnd] of rawRounds.entries()) {
    if (!rnd || typeof rnd !== "object" || Array.isArray(rnd))
      throw Error("复验历史轮次格式无效。");
    const rid = rnd.id;
    if (typeof rid !== "string" || !safeHistoryId.test(rid) || seenRounds.has(rid))
      throw Error("复验历史包含无效或重复的轮次编号。");
    seenRounds.add(rid);
    const rework = rnd.rework ?? false;
    if (typeof rework !== "boolean") throw Error("复验历史轮次 rework 字段无效。");
    const parentId = rnd.parentId ?? null;
    if (parentId !== null && (typeof parentId !== "string" || !safeHistoryId.test(parentId)))
      throw Error("复验历史轮次 parentId 无效。");
    const source = rnd.source ?? "report";
    if (!historySources.has(source)) throw Error("复验历史轮次 source 无效。");
    const outcome = rnd.outcome ?? "unknown";
    if (!Object.hasOwn(historyOutcomeLabels, outcome))
      throw Error("复验历史轮次 outcome 无效。");
    const createdAt = rnd.createdAt ?? "";
    const revision = rnd.revision ?? "";
    const head = rnd.head ?? "";
    const branch = rnd.branch ?? "";
    const fingerprint = rnd.fingerprint ?? "";
    const planDigest = rnd.planDigest ?? "";
    const planTitle = rnd.planTitle ?? "";
    if (
      !validSingleLine(createdAt, 64, true) ||
      !validSingleLine(revision, 128, true) ||
      !validSingleLine(head, 64, true) ||
      !validSingleLine(branch, 200, true) ||
      !validSingleLine(fingerprint, 128, true) ||
      !validSingleLine(planDigest, 128, true) ||
      !validSingleLine(planTitle, 200, true)
    )
      throw Error("复验历史轮次元数据无效。");

    const rawDiff = rnd.diff && typeof rnd.diff === "object" && !Array.isArray(rnd.diff) ? rnd.diff : {};
    const diff = {};
    for (const key of ["added", "removed", "changed", "evidenceChanged", "reusable"]) {
      const list = rawDiff[key] ?? [];
      if (!validIdArray(list, 80, 32)) throw Error("复验历史 diff." + key + " 无效。");
      diff[key] = [...list];
    }

    const rawCriteria = rnd.criteria;
    if (!Array.isArray(rawCriteria) || rawCriteria.length > 80)
      throw Error("复验历史验收项列表无效。");
    const criteria = [];
    const seenCids = new Set();
    for (const item of rawCriteria) {
      if (!item || typeof item !== "object" || Array.isArray(item))
        throw Error("复验历史验收项格式无效。");
      const cid = item.id;
      if (typeof cid !== "string" || !/^[A-Z][A-Z0-9_-]{0,31}$/.test(cid) || seenCids.has(cid))
        throw Error("复验历史包含无效或重复的验收编号。");
      seenCids.add(cid);
      const title = item.title ?? "";
      const kind = item.kind ?? "";
      if (
        typeof title !== "string" ||
        !title.trim() ||
        [...title.trim()].length > 300 ||
        /[\x00-\x1f\x7f]/.test(title) ||
        !Object.hasOwn(historyKinds, kind)
      )
        throw Error("复验历史 " + cid + " 的标题或类型无效。");
      const rawKey = item.evidenceKey;
      if (rawKey != null && rawKey !== "" && !historyValidEvidenceKey(rawKey, workspace))
        throw Error("复验历史 " + cid + " 的证据键无效。");
      const evidenceKey = historyValidEvidenceKey(rawKey, workspace) ? rawKey : null;
      const evidenceStatus = item.evidenceStatus ?? "unknown";
      const decision = item.decision ?? "unknown";
      const reason = item.reason ?? "";
      const failureSummary = item.failureSummary ?? "";
      if (
        !Object.hasOwn(historyEvidenceStates, evidenceStatus) ||
        !Object.hasOwn(historyDecisionStates, decision) ||
        typeof reason !== "string" ||
        [...reason].length > 1600 ||
        typeof failureSummary !== "string" ||
        [...failureSummary].length > 300
      )
        throw Error("复验历史 " + cid + " 的状态或说明无效。");
      const unmet = item.unmet ?? [];
      const failedCases = item.failedCases ?? [];
      if (!validIdArray(unmet) || !validIdArray(failedCases))
        throw Error("复验历史 " + cid + " 的用例列表无效。");
      const exitCode = item.exitCode ?? null;
      if (exitCode !== null && !Number.isInteger(exitCode))
        throw Error("复验历史 " + cid + " 的退出码无效。");
      criteria.push({
        id: cid,
        title,
        kind,
        defDigest: historyShortHash(title + "\u0000" + kind),
        evidenceKey,
        evidenceStatus,
        decision,
        reason: reason.trim() ? reason : "",
        unmet: [...new Set(unmet)],
        failedCases: [...new Set(failedCases)],
        exitCode,
        failureSummary,
      });
    }
    const pendingIssues = criteria.filter(
      (c) =>
        c.decision === "rework" ||
        ["missing", "failed", "incomplete", "stale"].includes(c.evidenceStatus),
    ).length;
    rounds.push({
      id: rid,
      seq: idx + 1,
      rework,
      parentId,
      createdAt,
      source,
      revision,
      head,
      branch,
      fingerprint,
      planDigest,
      planTitle,
      outcome,
      pendingIssues,
      diff,
      criteria,
    });
  }

  return {
    schema: HISTORY_SCHEMA,
    workspace,
    project,
    limit,
    extensions,
    rounds,
  };
}

function mergeHistory(existing, incoming, workspace) {
  const base = validateHistory(existing, workspace);
  const inc = validateHistory(incoming, workspace);
  const rounds = base.rounds.map((r) => ({ ...r }));
  const seenIds = new Set(rounds.map((r) => r.id));
  const seenReworkKeys = new Set(
    rounds.filter((r) => r.rework && r.revision).map((r) => (r.parentId || "") + "|" + r.revision),
  );
  for (const rnd of inc.rounds) {
    const rk = (rnd.parentId || "") + "|" + rnd.revision;
    if (seenIds.has(rnd.id)) continue;
    if (rnd.rework && rnd.revision && seenReworkKeys.has(rk)) continue;
    if (rounds.length >= MAX_HISTORY_ROUNDS) {
      throw Error(
        "合并后超过 " + MAX_HISTORY_ROUNDS + " 轮，未写入历史。请先备份全部历史并归档旧记录。",
      );
    }
    rounds.push({ ...rnd });
    seenIds.add(rnd.id);
    if (rnd.rework && rnd.revision) seenReworkKeys.add(rk);
  }
  const extensions = base.extensions.map((e) => ({ ...e }));
  const seenExt = new Set(extensions.map((e) => e.id));
  for (const ext of inc.extensions) {
    if (seenExt.has(ext.id)) continue;
    if (extensions.length >= MAX_HISTORY_EXTENSIONS) {
      throw Error(
        "合并后超过 " +
          MAX_HISTORY_EXTENSIONS +
          " 条调整记录，未写入历史。请先备份全部历史并归档。",
      );
    }
    extensions.push({ ...ext });
    seenExt.add(ext.id);
  }
  const validTimed = [];
  const untimed = [];
  for (const ext of extensions) {
    const epoch = parseIsoTime(ext.time || "");
    if (epoch !== null) validTimed.push({ epoch, id: ext.id, ext });
    else untimed.push(ext);
  }
  validTimed.sort((a, b) => (a.epoch !== b.epoch ? a.epoch - b.epoch : a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  const sortedExtensions = validTimed.map((entry) => entry.ext).concat(untimed);
  let limit = base.limit;
  if (validTimed.length) {
    limit = validTimed[validTimed.length - 1].ext.toLimit;
  } else if (!base.rounds.length && !base.extensions.length && !inc.extensions.length) {
    limit = Math.min(base.limit, inc.limit);
  }
  rounds.forEach((r, i) => (r.seq = i + 1));
  return validateHistory(
    {
      schema: HISTORY_SCHEMA,
      workspace,
      project: base.project || inc.project,
      limit,
      extensions: sortedExtensions,
      rounds,
    },
    workspace,
  );
}

function legacyRoundToHistoryRound(saved, workspace) {
  const oldRows = validateRound(saved, workspace);
  const criteria = oldRows.map((row) => ({
    id: row.id,
    title: row.title,
    kind: row.kind,
    defDigest: historyShortHash(row.title + "\u0000" + row.kind),
    evidenceKey: historyValidEvidenceKey(row.key, workspace) ? row.key : null,
    evidenceStatus: "unknown",
    decision: row.previous ? "rework" : "unknown",
    reason: row.previous,
    unmet: [],
    failedCases: [],
    exitCode: null,
    failureSummary: "",
  }));
  const digest = historyShortHash(JSON.stringify(criteria));
  return {
    id: "legacy-" + digest,
    seq: 1,
    rework: false,
    parentId: null,
    createdAt: "",
    source: "doneack-round/1",
    revision: "",
    head: "",
    branch: "",
    fingerprint: "",
    planDigest: "",
    planTitle: "",
    outcome: criteria.some((c) => c.reason) ? "rework_requested" : "unknown",
    pendingIssues: criteria.filter((c) => c.decision === "rework").length,
    diff: { added: [], removed: [], changed: [], evidenceChanged: [], reusable: [] },
    criteria,
  };
}

function extractFailedCases(row) {
  const cases = row.result?.cases || {};
  const failed = Object.entries(cases)
    .filter(([, st]) => ["failed", "error", "unexpected", "unverified"].includes(st))
    .map(([name]) => name)
    .sort();
  const unmet = Array.isArray(row.unmet) ? [...row.unmet] : [];
  return { failed, unmet };
}

function buildFailureSummary(row, failed, unmet) {
  if (["ready", "manual"].includes(row.status)) return "";
  const parts = [row.status];
  if (Number.isInteger(row.result?.code)) parts.push("退出码 " + row.result.code);
  const focus = failed.length ? failed : unmet;
  if (focus.length) parts.push("用例 " + focus.slice(0, 3).join("、"));
  return parts.join(" · ").slice(0, 300);
}

function buildRoundSnapshot(reportData, annotations, options = {}) {
  const rework = Boolean(options.rework);
  const parentId = options.parentId ?? null;
  const source = options.source || "report";
  const anns = annotations || {};
  const criteria = (reportData.criteria || []).map((row) => {
    const a = anns[row.id] || {};
    let decision = a.decision || "pending";
    if (!["pending", "accepted", "rework"].includes(decision)) decision = "pending";
    if (decision === "accepted" && !["manual", "ready"].includes(row.status))
      decision = "pending";
    const reason = typeof a.note === "string" && a.note.trim() ? a.note : "";
    const { failed, unmet } = extractFailedCases(row);
    const evKey = historyValidEvidenceKey(row.evidenceKey, reportData.workspace)
      ? row.evidenceKey
      : null;
    return {
      id: row.id,
      title: row.title,
      kind: row.kind,
      defDigest: historyShortHash(row.title + "\u0000" + row.kind),
      evidenceKey: evKey,
      evidenceStatus: row.status,
      decision,
      reason,
      unmet,
      failedCases: failed,
      exitCode: Number.isInteger(row.result?.code) ? row.result.code : null,
      failureSummary: buildFailureSummary(row, failed, unmet),
    };
  });
  const hasRework = criteria.some((c) => c.decision === "rework");
  const hasBlocked = criteria.some((c) =>
    ["missing", "failed", "incomplete", "stale"].includes(c.evidenceStatus),
  );
  const allAccepted =
    criteria.length > 0 &&
    criteria.every(
      (c) => c.decision === "accepted" && ["manual", "ready"].includes(c.evidenceStatus),
    );
  const outcome = allAccepted
    ? "accepted"
    : hasRework
      ? "rework_requested"
      : hasBlocked
        ? "blocked"
        : "awaiting_human";
  const diff = options.diff || {
    added: [],
    removed: [],
    changed: [],
    evidenceChanged: [],
    reusable: [],
  };
  const revision = reportData.revision || "";
  const id =
    options.id ||
    (rework
      ? "rw-" + historyShortHash((parentId || "") + "|" + revision)
      : "rnd-" + historyShortHash(revision || JSON.stringify(criteria)));
  return {
    id,
    seq: 1,
    rework,
    parentId,
    createdAt: reportData.time || "",
    source,
    revision,
    head: reportData.head || "",
    branch: reportData.branch || "",
    fingerprint: reportData.fingerprint || "",
    planDigest: reportData.planDigest || "",
    planTitle: reportData.title || "",
    outcome,
    pendingIssues: criteria.filter(
      (c) =>
        c.decision === "rework" ||
        ["missing", "failed", "incomplete", "stale"].includes(c.evidenceStatus),
    ).length,
    diff,
    criteria,
  };
}

function detectRepeatFailure(entries, workspace = "") {
  if (!entries.length) {
    return {
      level: "none",
      kind: "none",
      consecutiveFailures: 0,
      consecutiveReworks: 0,
      detail: "",
    };
  }
  const latest = entries[entries.length - 1];
  const sameDef = [latest];
  for (let i = entries.length - 2; i >= 0; i--) {
    const prev = entries[i];
    if (prev.title === latest.title && prev.kind === latest.kind) sameDef.push(prev);
    else break;
  }
  sameDef.reverse();

  let consecutiveReworks = 0;
  for (let i = sameDef.length - 1; i >= 0; i--) {
    if (sameDef[i].decision === "rework") consecutiveReworks++;
    else break;
  }
  let consecutiveFailures = 0;
  for (let i = sameDef.length - 1; i >= 0; i--) {
    if (["failed", "incomplete"].includes(sameDef[i].evidenceStatus)) consecutiveFailures++;
    else break;
  }
  if (sameDef.length < 2) {
    return {
      level: "none",
      kind: "none",
      consecutiveFailures,
      consecutiveReworks,
      detail: "",
    };
  }

  const prev = sameDef[sameDef.length - 2];
  const prevCases = new Set(
    prev.failedCases?.length ? prev.failedCases : prev.unmet || [],
  );
  const currCases = new Set(
    latest.failedCases?.length ? latest.failedCases : latest.unmet || [],
  );
  const sharedCases = [...currCases].filter((c) => prevCases.has(c)).sort();
  const keysValid =
    historyValidEvidenceKey(prev.evidenceKey, workspace) &&
    historyValidEvidenceKey(latest.evidenceKey, workspace);
  const sameKey = keysValid && prev.evidenceKey === latest.evidenceKey;

  if (consecutiveFailures >= 2 && sharedCases.length) {
    return {
      level: "confirmed",
      kind: "same_test_failed",
      consecutiveFailures,
      consecutiveReworks,
      detail: "同一用例连续 " + consecutiveFailures + " 轮失败：" + sharedCases.slice(0, 5).join("、"),
    };
  }

  const prevUnresolved =
    prev.decision === "rework" ||
    ["failed", "incomplete", "stale", "missing"].includes(prev.evidenceStatus);
  const currUnresolved =
    latest.decision === "rework" ||
    ["failed", "incomplete", "stale", "missing"].includes(latest.evidenceStatus);

  if (sameKey && prevUnresolved && latest.decision !== "accepted") {
    return {
      level: "confirmed",
      kind: "unchanged_resubmit",
      consecutiveFailures,
      consecutiveReworks,
      detail: "跟踪文件、验收要求和检查结果均未变化，却重复提交复验。",
    };
  }

  if (
    latest.kind === "command" &&
    consecutiveFailures >= 2 &&
    Number.isInteger(prev.exitCode) &&
    prev.exitCode === latest.exitCode &&
    prev.evidenceStatus === latest.evidenceStatus
  ) {
    return {
      level: "suspected",
      kind: "same_command_exit",
      consecutiveFailures,
      consecutiveReworks,
      detail:
        "命令检查连续 " +
        consecutiveFailures +
        " 轮以相同退出码（" +
        latest.exitCode +
        "）失败，仅凭退出码无法确认根因完全一致。",
    };
  }

  if (consecutiveFailures >= 2 && prevCases.size && currCases.size && !sharedCases.length) {
    return {
      level: "suspected",
      kind: "different_test_failed",
      consecutiveFailures,
      consecutiveReworks,
      detail: "同编号连续失败，但失败用例不同（不能判定为同一根因）。",
    };
  }

  if (consecutiveReworks >= 2) {
    return {
      level: "suspected",
      kind: "consecutive_rework",
      consecutiveFailures,
      consecutiveReworks,
      detail:
        "同一验收项连续 " +
        consecutiveReworks +
        " 轮被人工退回，但证据已变化或缺少细粒度证据，仅凭退回说明无法断定根因完全一致。",
    };
  }

  if (currUnresolved && (!keysValid || prev.evidenceStatus === "unknown")) {
    return {
      level: "unknown",
      kind: "insufficient_history",
      consecutiveFailures,
      consecutiveReworks,
      detail: "历史记录缺少完整证据键或执行状态（可能来自旧版记录），无法判断是否为重复失败。",
    };
  }

  return {
    level: "none",
    kind: "none",
    consecutiveFailures,
    consecutiveReworks,
    detail: "",
  };
}

function analyzeHistory(historyDoc, currentData, currentAnnotations) {
  const workspace = currentData.workspace || historyDoc?.workspace || "";
  const rounds = Array.isArray(historyDoc?.rounds) ? historyDoc.rounds : [];
  const limit = Number.isInteger(historyDoc?.limit) ? historyDoc.limit : DEFAULT_REWORK_LIMIT;
  const extensions = Array.isArray(historyDoc?.extensions) ? historyDoc.extensions : [];
  const { reworkUsed, totalReworkRounds } = reworkCycleStats(rounds);
  const currentRound = rounds.length || 1;
  const anns = currentAnnotations || {};

  const perId = new Map();
  for (const rnd of rounds) {
    for (const item of rnd.criteria || []) {
      if (!perId.has(item.id)) perId.set(item.id, []);
      perId.get(item.id).push({ round: rnd, item });
    }
  }

  const currentCriteria = currentData.criteria || [];
  const currentById = new Map(currentCriteria.map((r, i) => [r.id, { row: r, index: i }]));
  const criteriaList = [];
  const repeatedFailures = [];
  const unresolvedIds = [];

  currentCriteria.forEach((row, idx) => {
    const cid = row.id;
    const past = perId.get(cid) || [];
    const a = anns[cid] || {};
    let decision = a.decision || "pending";
    if (!["pending", "accepted", "rework"].includes(decision)) decision = "pending";
    if (decision === "accepted" && !["manual", "ready"].includes(row.status))
      decision = "pending";
    const reason = typeof a.note === "string" && a.note.trim() ? a.note : "";
    const { failed, unmet } = extractFailedCases(row);
    const liveEntry = {
      id: cid,
      title: row.title,
      kind: row.kind,
      defDigest: historyShortHash(row.title + "\u0000" + row.kind),
      evidenceKey: historyValidEvidenceKey(row.evidenceKey, workspace) ? row.evidenceKey : null,
      evidenceStatus: row.status,
      decision,
      reason,
      unmet,
      failedCases: failed,
      exitCode: Number.isInteger(row.result?.code) ? row.result.code : null,
      failureSummary: buildFailureSummary(row, failed, unmet),
    };

    const entries = past.map((p) => p.item);
    const latestSaved = past.length ? past[past.length - 1].round : null;
    const sameAsLatest =
      Boolean(latestSaved) &&
      Boolean(currentData.revision) &&
      latestSaved.revision === currentData.revision;
    const evalEntries = sameAsLatest
      ? [...entries.slice(0, -1), liveEntry]
      : [...entries, liveEntry];

    const prevRecord = sameAsLatest
      ? past.length >= 2
        ? past[past.length - 2].item
        : null
      : past.length
        ? past[past.length - 1].item
        : null;

    const repeat = detectRepeatFailure(evalEntries, workspace);
    const defChanged =
      Boolean(prevRecord) &&
      (prevRecord.title !== row.title || prevRecord.kind !== row.kind);
    const prevUnresolved =
      Boolean(prevRecord) &&
      (prevRecord.decision === "rework" ||
        ["failed", "incomplete", "stale"].includes(prevRecord.evidenceStatus));
    const evChanged =
      Boolean(prevRecord) &&
      !defChanged &&
      historyValidEvidenceKey(prevRecord.evidenceKey, workspace) &&
      historyValidEvidenceKey(row.evidenceKey, workspace) &&
      prevRecord.evidenceKey !== row.evidenceKey;

    const ev = row.status;
    let lifecycle;
    let repeatDetail = repeat.detail;
    if (defChanged && prevUnresolved) {
      lifecycle = "removed_or_changed";
      if (!repeatDetail) {
        repeatDetail =
          "该验收项上轮检查未通过或已被退回，本轮名称或验证方式已变化，不能自动视为已修复。";
      }
    } else if (decision === "accepted" && ["manual", "ready"].includes(ev))
      lifecycle = "accepted";
    else if (repeat.level === "confirmed") lifecycle = "repeat_failed";
    else if (decision === "rework") lifecycle = "rework_returned";
    else if (ev === "ready") lifecycle = "passed_awaiting_human";
    else if (evChanged && ["stale", "missing", "incomplete", "manual"].includes(ev))
      lifecycle = "changed_awaiting_reverify";
    else if (["failed", "incomplete", "stale", "missing"].includes(ev))
      lifecycle = entries.length || ev !== "missing" ? "blocked" : "unverified";
    else lifecycle = "unverified";

    if (lifecycle !== "accepted") unresolvedIds.push(cid);
    if (repeat.level === "confirmed" || repeat.level === "suspected") {
      repeatedFailures.push({
        id: cid,
        level: repeat.level,
        kind: repeat.kind,
        consecutiveFailures: repeat.consecutiveFailures,
        consecutiveReworks: repeat.consecutiveReworks,
        detail: repeatDetail,
      });
    }

    const itemHistory = [
      ...past.slice(0, sameAsLatest ? -1 : past.length).map((p) => ({
        roundSeq: p.round.seq,
        roundLabel: p.round.rework ? "第 " + p.round.seq + " 轮（返工）" : "第 " + p.round.seq + " 轮（首验）",
        createdAt: p.round.createdAt,
        source: p.round.source,
        ...p.item,
      })),
      {
        roundSeq: sameAsLatest ? latestSaved.seq : rounds.length + (rounds.length ? 1 : 1),
        roundLabel: "当前轮（实时工作区）",
        createdAt: currentData.time || "",
        source: "report",
        ...liveEntry,
      },
    ];

    criteriaList.push({
      id: cid,
      title: row.title,
      kind: row.kind,
      currentIndex: idx,
      evidenceStatus: ev,
      decisionStatus: decision,
      lifecycle,
      repeatLevel: repeat.level,
      repeatKind: repeat.kind,
      repeatDetail,
      consecutiveFailures: repeat.consecutiveFailures,
      consecutiveReworks: repeat.consecutiveReworks,
      history: itemHistory,
    });
  });

  for (const [cid, past] of perId.entries()) {
    if (currentById.has(cid)) continue;
    const last = past[past.length - 1].item;
    let removedConsecutiveReworks = 0;
    for (let i = past.length - 1; i >= 0; i--) {
      if (past[i].item.decision === "rework") removedConsecutiveReworks++;
      else break;
    }
    if (last.decision === "rework" || ["failed", "incomplete", "stale"].includes(last.evidenceStatus))
      unresolvedIds.push(cid);
    criteriaList.push({
      id: cid,
      title: last.title,
      kind: last.kind,
      currentIndex: -1,
      evidenceStatus: "removed",
      decisionStatus: last.decision,
      lifecycle: "removed_or_changed",
      repeatLevel: "none",
      repeatKind: "none",
      repeatDetail: "已从本轮清单移除，不能视为已解决。",
      consecutiveFailures: 0,
      consecutiveReworks: removedConsecutiveReworks,
      history: past.map((p) => ({
        roundSeq: p.round.seq,
        roundLabel: p.round.rework ? "第 " + p.round.seq + " 轮（返工）" : "第 " + p.round.seq + " 轮（首验）",
        createdAt: p.round.createdAt,
        source: p.round.source,
        ...p.item,
      })),
    });
  }

  const confirmedRepeats = repeatedFailures.filter((r) => r.level === "confirmed");
  const stopReasons = [];
  if (reworkUsed >= limit && unresolvedIds.length) {
    stopReasons.push(
      "已达到连续返工上限（" + reworkUsed + " / " + limit + " 轮），默认暂停继续返工，等待人工决定。",
    );
  }
  if (confirmedRepeats.length) {
    stopReasons.push(
      "检测到确认重复失败项（" +
        confirmedRepeats.map((r) => r.id).join("、") +
        "），建议暂停继续返工并由人工介入排查。",
    );
  }
  const paused = stopReasons.length > 0;
  const totalRejections =
    rounds.reduce(
      (sum, r) => sum + (r.criteria || []).filter((c) => c.decision === "rework").length,
      0,
    ) +
    (rounds.some((r) => currentData.revision && r.revision === currentData.revision)
      ? 0
      : criteriaList.filter((c) => c.currentIndex >= 0 && c.decisionStatus === "rework").length);

  const pendingReverifyCount = criteriaList.filter((c) =>
    ["blocked", "rework_returned", "changed_awaiting_reverify", "repeat_failed"].includes(
      c.lifecycle,
    ),
  ).length;
  const awaitingHumanCount = criteriaList.filter(
    (c) =>
      c.lifecycle === "passed_awaiting_human" ||
      (c.evidenceStatus === "manual" && c.decisionStatus === "pending" && c.currentIndex >= 0),
  ).length;
  const acceptedCount = criteriaList.filter((c) => c.lifecycle === "accepted").length;

  return {
    currentRound,
    reworkUsed,
    totalReworkRounds,
    reworkLimit: limit,
    totalRejections,
    pendingReverifyCount,
    repeatCount: repeatedFailures.length,
    confirmedRepeatCount: confirmedRepeats.length,
    suspectedRepeatCount: repeatedFailures.length - confirmedRepeats.length,
    awaitingHumanCount,
    acceptedCount,
    unresolvedIds,
    paused,
    needsIntervention: paused,
    stopReasons,
    repeatedFailures,
    criteria: criteriaList,
    rounds,
    extensions,
  };
}

function filterHistoryCriteria(criteriaList, filter) {
  if (filter === "unresolved") return criteriaList.filter((c) => c.lifecycle !== "accepted");
  if (filter === "repeat_failed")
    return criteriaList.filter(
      (c) => c.lifecycle === "repeat_failed" || c.repeatLevel === "confirmed" || c.repeatLevel === "suspected",
    );
  if (filter === "awaiting_reverify")
    return criteriaList.filter((c) =>
      ["blocked", "rework_returned", "changed_awaiting_reverify", "repeat_failed", "unverified"].includes(
        c.lifecycle,
      ),
    );
  if (filter === "awaiting_human")
    return criteriaList.filter(
      (c) =>
        c.lifecycle === "passed_awaiting_human" ||
        (c.evidenceStatus === "manual" && c.decisionStatus === "pending" && c.currentIndex >= 0),
    );
  if (filter === "accepted") return criteriaList.filter((c) => c.lifecycle === "accepted");
  if (filter === "removed_or_changed")
    return criteriaList.filter((c) => c.lifecycle === "removed_or_changed");
  return criteriaList;
}

function roundMatchesLegacy(roundEntry, legacyRound) {
  if (!roundEntry || !legacyRound) return false;
  if (roundEntry.id === legacyRound.id) return true;
  const a = roundEntry.criteria || [];
  const b = legacyRound.criteria || [];
  if (a.length !== b.length) return false;
  return a.every((item, i) => {
    const other = b[i];
    if (
      item.id !== other.id ||
      item.title !== other.title ||
      item.kind !== other.kind ||
      (item.evidenceKey || null) !== (other.evidenceKey || null)
    )
      return false;
    if (other.reason) return item.decision === "rework" && item.reason === other.reason;
    return item.decision !== "rework";
  });
}

function resolveParentRound(historyDoc, savedLegacy, workspace) {
  const legacyRound = legacyRoundToHistoryRound(savedLegacy, workspace);
  const rounds = Array.isArray(historyDoc?.rounds) ? historyDoc.rounds : [];
  for (let i = rounds.length - 1; i >= 0; i--) {
    if (roundMatchesLegacy(rounds[i], legacyRound)) {
      return { id: rounds[i].id, round: rounds[i], existing: true };
    }
  }
  return { id: legacyRound.id, round: legacyRound, existing: false };
}

function canStartReworkRound(historyDoc, parentId, currentRevision, analysis = null) {
  const rounds = historyDoc?.rounds || [];
  const limit = Number.isInteger(historyDoc?.limit) ? historyDoc.limit : DEFAULT_REWORK_LIMIT;
  const duplicate = Boolean(
    currentRevision &&
      rounds.some(
        (r) => r.rework && (r.parentId || null) === (parentId || null) && r.revision === currentRevision,
      ),
  );
  if (duplicate)
    return { allowed: true, duplicate: true, paused: false, requiresConfirm: false, reason: "" };
  const { reworkUsed } = reworkCycleStats(rounds);
  if (reworkUsed >= limit) {
    return {
      allowed: false,
      duplicate: false,
      paused: true,
      requiresConfirm: false,
      reason:
        "已达到连续返工上限（" +
        reworkUsed +
        " / " +
        limit +
        " 轮），默认暂停继续返工。请先在「复验历史」中由人工授权延长上限。",
    };
  }
  const confirmed = (analysis?.repeatedFailures || []).filter((r) => r.level === "confirmed");
  if (confirmed.length) {
    return {
      allowed: true,
      duplicate: false,
      paused: true,
      requiresConfirm: true,
      reason:
        "检测到确认重复失败项（" +
        confirmed.map((r) => r.id).join("、") +
        "）。虽然未达到返工轮次上限，但建议先排查原因；如确认继续，请勾选下方确认框。",
    };
  }
  return { allowed: true, duplicate: false, paused: false, requiresConfirm: false, reason: "" };
}

function applyHistoryExtension(historyDoc, newLimit, reason, workspace, nowIso = "") {
  const doc = validateHistory(historyDoc, workspace);
  if (!Number.isInteger(newLimit) || newLimit < MIN_REWORK_LIMIT || newLimit > MAX_REWORK_LIMIT)
    throw Error("返工轮次上限须为 1 至 20 的整数。");
  if (newLimit === doc.limit)
    throw Error("新上限与当前上限相同，请输入不同的轮次数。");
  const cleanReason = typeof reason === "string" ? reason.trim() : "";
  if (!cleanReason || [...cleanReason].length > 300)
    throw Error("请填写 1 至 300 字的调整/延长说明。");
  if (doc.extensions.length >= MAX_HISTORY_EXTENSIONS)
    throw Error("延长记录已达上限（" + MAX_HISTORY_EXTENSIONS + " 条），请先备份全部历史并归档。");
  const timeStr = nowIso || new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  if (parseIsoTime(timeStr) === null)
    throw Error("时间格式无效，请使用包含时区的 ISO 8601 时间。");
  const ext = {
    id:
      "ext-" +
      historyShortHash(
        String(doc.extensions.length) + "|" + newLimit + "|" + cleanReason + "|" + timeStr,
      ),
    time: timeStr,
    fromLimit: doc.limit,
    toLimit: newLimit,
    reason: cleanReason,
  };
  return validateHistory(
    {
      ...doc,
      limit: newLimit,
      extensions: [...doc.extensions, ext],
    },
    workspace,
  );
}

// Runtime workspace history store (private to Git mode; never touches custom mode or clientPacket)
// Cache states: "empty" | "ok" | "corrupt" | "conflict" | "quota" | "unavailable" | "incompatible"
let workspaceHistory = null;
let historyCacheState = "empty";
let historyCorruptRaw = "";
let historyCorruptDeferred = false;
let lastWrittenHistoryRaw = null;
let historyNotice = "";
let historyExportedBackup = false;

function currentSyncStatus() {
  const embeddedRounds = Array.isArray(data.history?.rounds) ? data.history.rounds.length : 0;
  const localRounds = Array.isArray(workspaceHistory?.rounds) ? workspaceHistory.rounds.length : 0;
  const embeddedIds = new Set((data.history?.rounds || []).map((r) => r.id));
  const localUnsynced = (workspaceHistory?.rounds || []).some((r) => !embeddedIds.has(r.id));
  return describeSyncStatus({
    isCustom: Boolean(custom),
    cacheState: historyCacheState,
    exportedBackup: historyExportedBackup,
    embeddedRoundCount: embeddedRounds,
    localRoundCount: localRounds,
    embeddedMatchesLocal: !localUnsynced && embeddedRounds === localRounds && localRounds > 0,
    hasLocalUnsyncedChanges: localUnsynced,
  });
}
let historyFilter = "all";
let historySelectedId = "";
let historyFileBusy = false;

function historyUtf8Bytes(text) {
  const s = String(text ?? "");
  if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(s).length;
  let bytes = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c < 0x80) bytes += 1;
    else if (c < 0x800) bytes += 2;
    else if (c >= 0xd800 && c < 0xdc00 && i + 1 < s.length) {
      bytes += 4;
      i++;
    } else bytes += 3;
  }
  return bytes;
}

function inspectHistoryImport(existing, incoming, workspace) {
  const base = validateHistory(existing, workspace);
  const inc = validateHistory(incoming, workspace);
  const seenIds = new Set(base.rounds.map((r) => r.id));
  const seenReworkKeys = new Set(
    base.rounds.filter((r) => r.rework && r.revision).map((r) => (r.parentId || "") + "|" + r.revision),
  );
  let newRounds = 0;
  let duplicateRounds = 0;
  for (const rnd of inc.rounds) {
    const rk = (rnd.parentId || "") + "|" + rnd.revision;
    if (seenIds.has(rnd.id) || (rnd.rework && rnd.revision && seenReworkKeys.has(rk))) {
      duplicateRounds++;
    } else {
      newRounds++;
      seenIds.add(rnd.id);
      if (rnd.rework && rnd.revision) seenReworkKeys.add(rk);
    }
  }
  const seenExt = new Set(base.extensions.map((e) => e.id));
  const newExtensions = inc.extensions.filter((e) => !seenExt.has(e.id));
  const mergedFull = mergeHistory(base, inc, workspace);
  const raisesLimit = mergedFull.limit > base.limit;
  const raisingExtensions = raisesLimit ? newExtensions.filter((e) => e.toLimit > base.limit) : [];
  const mergedPreserveLimit = raisesLimit
    ? validateHistory(
        {
          ...mergedFull,
          limit: base.limit,
          extensions: base.extensions.map((e) => ({ ...e })),
        },
        workspace,
      )
    : mergedFull;
  return {
    newRounds,
    duplicateRounds,
    newExtensionsCount: newExtensions.length,
    currentLimit: base.limit,
    incomingLimit: mergedFull.limit,
    raisesLimit,
    raisingExtensions,
    mergedFull,
    mergedPreserveLimit,
  };
}

function classifyHistoryCache(rawText, workspace) {
  if (rawText === null || rawText === undefined) {
    return { state: "empty", doc: null, message: "" };
  }
  let parsed;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    return {
      state: "corrupt",
      doc: null,
      message: "检测到本机复验历史损坏，当前验收内容已保留，历史记录暂时无法读取。",
    };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return {
      state: "corrupt",
      doc: null,
      message: "检测到本机复验历史损坏，当前验收内容已保留，历史记录暂时无法读取。",
    };
  }
  if (typeof parsed.schema === "string" && parsed.schema !== HISTORY_SCHEMA) {
    return {
      state: "incompatible",
      doc: null,
      message:
        "本机缓存的复验历史版本不兼容（" +
        parsed.schema +
        "），当前验收内容已保留，未自动覆盖原始记录。",
    };
  }
  try {
    return { state: "ok", doc: validateHistory(parsed, workspace), message: "" };
  } catch {
    return {
      state: "corrupt",
      doc: null,
      message: "检测到本机复验历史损坏，当前验收内容已保留，历史记录暂时无法读取。",
    };
  }
}

function saveWorkspaceHistory(nextDoc = null) {
  const target = nextDoc || workspaceHistory;
  const ws = data.workspace;
  if (!target || !ws) return { ok: false, state: "unavailable", message: "当前项目缺少工作区标识。" };
  if (historyCacheState === "corrupt" || historyCacheState === "incompatible") {
    const msg =
      historyCacheState === "incompatible"
        ? "历史版本不兼容，请先备份或确认重建历史，未覆盖原始记录。"
        : "检测到本机复验历史损坏，请先备份、恢复或确认重建历史，未覆盖原始记录。";
    return { ok: false, state: historyCacheState, message: msg };
  }
  if (historyCacheState === "unavailable") {
    return {
      ok: false,
      state: "unavailable",
      message: "浏览器禁止使用本地存储，历史仅保留在当前页面，请及时备份全部历史。",
    };
  }
  let clean;
  try {
    clean = validateHistory(target, ws);
  } catch (err) {
    return { ok: false, state: "invalid", message: err.message };
  }
  const serialized = JSON.stringify(clean);
  if (historyUtf8Bytes(serialized) > MAX_HISTORY_BYTES) {
    return {
      ok: false,
      state: "quota",
      message: "复验历史超过 2 MiB，未写入。请先备份全部历史并归档旧记录。",
    };
  }
  const key = historyKeyFor(ws);
  let currentRaw = null;
  try {
    currentRaw = localStorage.getItem(key);
  } catch {
    historyCacheState = "unavailable";
    return {
      ok: false,
      state: "unavailable",
      message: "浏览器禁止使用本地存储，历史仅保留在当前页面，请及时备份全部历史。",
    };
  }
  if (currentRaw !== lastWrittenHistoryRaw) {
    if (currentRaw !== null) {
      const check = classifyHistoryCache(currentRaw, ws);
      if (check.state === "corrupt" || check.state === "incompatible") {
        historyCacheState = check.state;
        historyCorruptRaw = currentRaw;
        historyCorruptDeferred = false;
        historyNotice = check.message;
        return { ok: false, state: check.state, message: check.message };
      }
    }
    historyCacheState = "conflict";
    const msg = "其他窗口已更新历史，请保留草稿并刷新后重试。";
    historyNotice = msg;
    return { ok: false, state: "conflict", message: msg };
  }
  try {
    localStorage.setItem(key, serialized);
    workspaceHistory = clean;
    lastWrittenHistoryRaw = serialized;
    historyCacheState = "ok";
    return { ok: true, state: "ok", message: "" };
  } catch {
    historyCacheState = "quota";
    return {
      ok: false,
      state: "quota",
      message: "浏览器存储空间不足，未能保存历史记录。当前验收草稿已保留，请先备份全部历史。",
    };
  }
}

function initHistory() {
  const ws = data.workspace || "";
  let base = emptyHistory(ws, data.project || "");
  historyCacheState = "empty";
  historyCorruptRaw = "";
  historyCorruptDeferred = false;
  lastWrittenHistoryRaw = null;
  historyNotice = "";
  if (data.historyWarning) historyNotice = data.historyWarning;
  if (data.history) {
    try {
      base = validateHistory(data.history, ws);
    } catch {
      historyNotice = "嵌入的历史摘要格式异常，已忽略。";
    }
  }
  let raw = null;
  let storageReadable = true;
  try {
    raw = localStorage.getItem(historyKeyFor(ws));
  } catch {
    storageReadable = false;
    historyCacheState = "unavailable";
    historyNotice =
      historyNotice || "浏览器禁止使用本地存储，复验历史仅在当前页面有效，关闭前请备份全部历史。";
  }
  if (storageReadable && raw !== null) {
    const check = classifyHistoryCache(raw, ws);
    if (check.state === "ok") {
      try {
        base = mergeHistory(base, check.doc, ws);
        historyCacheState = "ok";
        lastWrittenHistoryRaw = raw;
      } catch (err) {
        historyCacheState = "conflict";
        historyNotice = "合并本机缓存历史时出错，已保留原始缓存：" + err.message;
      }
    } else if (check.state === "corrupt" || check.state === "incompatible") {
      historyCacheState = check.state;
      historyCorruptRaw = raw;
      historyNotice = check.message;
    }
  }
  workspaceHistory = base;
  updateHistoryTabBadge();
  $("historyTab").onclick = () => openHistory();
  if (typeof window !== "undefined" && window.addEventListener) {
    window.addEventListener("storage", (ev) => {
      if (custom || !data.workspace || ev.key !== historyKeyFor(data.workspace)) return;
      if (ev.newValue === null || ev.newValue === lastWrittenHistoryRaw) return;
      const check = classifyHistoryCache(ev.newValue, data.workspace);
      if (check.state === "ok") {
        try {
          workspaceHistory = mergeHistory(workspaceHistory, check.doc, data.workspace);
          lastWrittenHistoryRaw = ev.newValue;
          historyCacheState = "ok";
          updateHistoryTabBadge();
          if ($("historyView") && !$("historyView").hidden) renderHistory();
        } catch (err) {
          historyCacheState = "conflict";
          historyNotice = "其他窗口已更新历史，请备份当前历史并刷新页面：" + err.message;
        }
      } else {
        historyCacheState = check.state;
        historyCorruptRaw = ev.newValue;
        historyNotice = check.message;
      }
    });
  }
  $("historyFile").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    const trigger = $("historyView") && !$("historyView").hidden ? $("historyView") : $("saveRound");
    if (!file || custom || historyFileBusy) return;
    historyFileBusy = true;
    try {
      if (file.size > MAX_HISTORY_BYTES) throw Error("历史文件超过 2 MiB 上限，请先拆分或归档旧记录。");
      let parsed;
      try {
        parsed = JSON.parse(await file.text());
      } catch {
        throw Error("无法读取这份历史记录。文件可能不是有效的 JSON，请选择当前项目导出的备份。");
      }
      if (custom || !trigger?.isConnected ||
          (trigger === $("historyView") ? trigger.hidden : !modal.open)) return;
      let incomingDoc;
      if (parsed && typeof parsed === "object" && parsed.schema === "doneack-round/1") {
        const resolved = resolveParentRound(workspaceHistory, parsed, data.workspace);
        incomingDoc = resolved.existing
          ? workspaceHistory
          : {
              ...emptyHistory(data.workspace, data.project, workspaceHistory.limit),
              rounds: [resolved.round],
            };
      } else {
        incomingDoc = parsed;
      }
      const plan = inspectHistoryImport(workspaceHistory, incomingDoc, data.workspace);
      const summaryLine =
        "新增 " + plan.newRounds + " 轮 · 跳过重复 " + plan.duplicateRounds + " 轮 · 新增调整 " + plan.newExtensionsCount + " 条";
      const commitDoc = (docToSave, forceReplaceCache, extraMsg = "") => {
        if (forceReplaceCache) {
          const serialized = JSON.stringify(docToSave);
          if (historyUtf8Bytes(serialized) > MAX_HISTORY_BYTES) {
            toast("复验历史超过 2 MiB，未能恢复。");
            return false;
          }
          try {
            localStorage.setItem(historyKeyFor(data.workspace), serialized);
          } catch {
            historyCacheState = "quota";
            toast("浏览器存储空间不足，未能写入恢复后的历史。");
            return false;
          }
          workspaceHistory = docToSave;
          lastWrittenHistoryRaw = serialized;
          historyCacheState = "ok";
          historyCorruptRaw = "";
          historyCorruptDeferred = false;
          historyNotice = "";
        } else {
          const saved = saveWorkspaceHistory(docToSave);
          if (!saved.ok) {
            if ($("importStatus")) text("importStatus", saved.message);
            else toast(saved.message);
            if (!$("historyView").hidden) renderHistory();
            return false;
          }
        }
        updateHistoryTabBadge();
        if (!$("historyView").hidden) renderHistory();
        renderBoard();
        const msg = "已恢复历史备份（" + summaryLine + (extraMsg ? "；" + extraMsg : "") + "）";
        if ($("importStatus")) text("importStatus", msg);
        toast(msg);
        return true;
      };

      const isCorruptRecovery = historyCacheState === "corrupt" || historyCacheState === "incompatible";
      if (isCorruptRecovery || plan.raisesLimit) {
        const limitNotice = plan.raisesLimit
          ? '<div class="alert"><b>注意：该历史备份包含更高的返工上限（当前 ' +
            esc(plan.currentLimit) +
            " 轮 → 文件 " +
            esc(plan.incomingLimit) +
            " 轮）</b><p>导入历史默认不会静默提高本机返工权限。请核对以下调整记录后由你决定是否采用：</p><ul>" +
            plan.raisingExtensions
              .map(
                (ex) =>
                  "<li>" +
                  esc(ex.fromLimit + " → " + ex.toLimit + " 轮") +
                  "（" +
                  esc(ex.time ? when(ex.time) : "时间未知") +
                  "）：" +
                  esc(ex.reason) +
                  "</li>",
              )
              .join("") +
            "</ul></div>"
          : "";
        const body =
          "<p>已校验该备份属于当前项目（" +
          esc(summaryLine) +
          "）。当前验收草稿、观察与人工决定不会被清空。</p>" +
          (isCorruptRecovery
            ? "<p>建议先点击「备份原始记录」保留损坏数据，再确认恢复。</p>"
            : "") +
          limitNotice;
        const buttons = [["取消", () => modal.close()]];
        if (plan.raisesLimit) {
          buttons.push([
            "仅合并轮次（保持上限 " + plan.currentLimit + "）",
            () => {
              modal.close();
              commitDoc(plan.mergedPreserveLimit, isCorruptRecovery, "已保留本机上限 " + plan.currentLimit + " 轮");
            },
          ]);
          buttons.push([
            "确认并应用新上限 " + plan.incomingLimit,
            () => {
              modal.close();
              commitDoc(plan.mergedFull, isCorruptRecovery, "已人工确认上限至 " + plan.incomingLimit + " 轮");
            },
            "primary",
          ]);
        } else {
          buttons.push([
            "确认恢复历史",
            () => {
              modal.close();
              commitDoc(plan.mergedFull, isCorruptRecovery);
            },
            "primary",
          ]);
        }
        dialog(
          isCorruptRecovery ? "预览并确认恢复历史备份" : "确认导入历史权限变更",
          body,
          buttons,
        );
        return;
      }
      commitDoc(plan.mergedFull, false);
    } catch (err) {
      if ($("importStatus")) text("importStatus", err.message);
      else toast(err.message);
    } finally {
      historyFileBusy = false;
    }
  };
}

function backupCorruptHistory() {
  if (!historyCorruptRaw) return toast("没有可备份的原始缓存记录。");
  download(
    "DoneAck.history.corrupt-backup.txt",
    historyCorruptRaw,
    "text/plain;charset=utf-8",
  );
  toast("已下载原始损坏记录备份");
}

function confirmRebuildHistory() {
  if (custom || !data.workspace) return;
  dialog(
    "确认重新建立复验历史",
    "<p>将用空白历史替换当前浏览器中损坏或版本不兼容的历史缓存。<b>当前的观察记录、截图、验收说明和人工决定都会保留。</b></p>" +
      '<div class="alert">如尚未保存损坏记录，建议先点击「备份原始记录」。重建后无法自动还原损坏缓存中的旧轮次。</div>',
    [
      ["取消", () => modal.close()],
      [
        "备份原始记录",
        () => backupCorruptHistory(),
      ],
      [
        "确认重建历史",
        () => {
          const fresh = emptyHistory(data.workspace, data.project || "");
          let serialized;
          try {
            serialized = JSON.stringify(fresh);
            localStorage.setItem(historyKeyFor(data.workspace), serialized);
          } catch {
            historyCacheState = "quota";
            modal.close();
            toast("浏览器存储空间不足，未能重建历史，请先清理浏览器空间。");
            return;
          }
          workspaceHistory = fresh;
          lastWrittenHistoryRaw = serialized;
          historyCacheState = "ok";
          historyCorruptRaw = "";
          historyCorruptDeferred = false;
          historyNotice = "";
          modal.close();
          updateHistoryTabBadge();
          if (!$("historyView").hidden) renderHistory();
          renderBoard();
          toast("已重新建立复验历史，当前验收内容已保留");
        },
        "primary",
      ],
    ],
  );
}

function historyAnalysis() {
  if (!workspaceHistory) return null;
  return analyzeHistory(workspaceHistory, data, state.annotations);
}

function updateHistoryTabBadge() {
  if (!$("nHistory") || !workspaceHistory) return;
  const info = historyAnalysis();
  text("nHistory", info ? info.reworkUsed + "/" + info.reworkLimit : "0/3");
}

function recordCurrentRoundSnapshot(source = "report") {
  if (custom || !workspaceHistory)
    return { ok: false, state: "unavailable", message: "独立验收模式不记录项目历史。" };
  const snap = buildRoundSnapshot(data, state.annotations, { rework: false, source });
  let candidate;
  const existingIdx = workspaceHistory.rounds.findIndex(
    (r) => r.revision && snap.revision && r.revision === snap.revision,
  );
  if (existingIdx >= 0) {
    const prev = workspaceHistory.rounds[existingIdx];
    const rounds = workspaceHistory.rounds.slice();
    rounds[existingIdx] = {
      ...snap,
      id: prev.id,
      seq: prev.seq,
      rework: prev.rework,
      parentId: prev.parentId,
      diff: prev.diff,
    };
    candidate = { ...workspaceHistory, rounds };
  } else {
    try {
      candidate = mergeHistory(
        workspaceHistory,
        { ...emptyHistory(data.workspace, data.project, workspaceHistory.limit), rounds: [snap] },
        data.workspace,
      );
    } catch (err) {
      return { ok: false, state: "capacity", message: err.message };
    }
  }
  const saved = saveWorkspaceHistory(candidate);
  if (saved.ok) updateHistoryTabBadge();
  return saved;
}

function recordReworkTransition(savedLegacy, comparison, baseOverride = null) {
  if (custom || !workspaceHistory)
    return { ok: false, state: "unavailable", message: "独立验收模式不记录项目历史。" };
  let candidate = baseOverride || workspaceHistory;
  const parent = resolveParentRound(candidate, savedLegacy, data.workspace);
  try {
    if (!parent.existing) {
      candidate = mergeHistory(
        candidate,
        { ...emptyHistory(data.workspace, data.project, candidate.limit), rounds: [parent.round] },
        data.workspace,
      );
    }
    const diff = {
      added: comparison.rows.filter((r) => r.change === "added").map((r) => r.id),
      removed: comparison.rows.filter((r) => r.change === "removed").map((r) => r.id),
      changed: comparison.rows.filter((r) => r.change === "changed").map((r) => r.id),
      evidenceChanged: comparison.rows.filter((r) => r.change === "evidence_changed").map((r) => r.id),
      reusable: comparison.rows.filter((r) => r.change === "reusable").map((r) => r.id),
    };
    const newRound = buildRoundSnapshot(data, comparison.annotations, {
      rework: true,
      parentId: parent.id,
      diff,
      source: "report",
    });
    candidate = mergeHistory(
      candidate,
      { ...emptyHistory(data.workspace, data.project, candidate.limit), rounds: [newRound] },
      data.workspace,
    );
  } catch (err) {
    return { ok: false, state: "capacity", message: err.message };
  }
  const saved = saveWorkspaceHistory(candidate);
  if (saved.ok) updateHistoryTabBadge();
  return saved;
}

function exportHistoryFile() {
  if (custom || !workspaceHistory) return;
  const saved = recordCurrentRoundSnapshot("report");
  if (!saved.ok) {
    toast(saved.message + " 仅导出当前已有历史。");
  }
  download(
    "DoneAck.history.json",
    JSON.stringify(workspaceHistory, null, 2),
    "application/json",
  );
  historyExportedBackup = true;
  if (!$("historyView").hidden) renderHistory();
}

function openExtendLimitDialog() {
  if (custom || !workspaceHistory) return;
  const current = workspaceHistory.limit;
  dialog(
    "调整 / 延长返工轮次上限",
    "<p>当前连续返工上限为 <b>" +
      esc(current) +
      "</b> 轮（范围 " +
      MIN_REWORK_LIMIT +
      "–" +
      MAX_REWORK_LIMIT +
      "）。本次操作将记入可追溯的历史调整记录，不会自动通过任何验收项。</p>" +
      '<label for="newLimit">新的返工上限</label>' +
      '<input id="newLimit" type="number" min="' +
      MIN_REWORK_LIMIT +
      '" max="' +
      MAX_REWORK_LIMIT +
      '" value="' +
      esc(Math.min(MAX_REWORK_LIMIT, current + 1)) +
      '">' +
      '<label for="extendReason">调整说明（必填，记入历史审计）</label>' +
      '<textarea id="extendReason" rows="3" maxlength="300" placeholder="例如：已定位边界条件缺陷，人工授权追加 1 轮复验"></textarea>' +
      '<p id="extendError" role="alert"></p>',
    [
      ["取消", () => modal.close()],
      [
        "确认调整",
        () => {
          const val = Number($("newLimit").value);
          const reason = $("extendReason").value;
          try {
            const candidate = applyHistoryExtension(
              workspaceHistory,
              val,
              reason,
              data.workspace,
            );
            const saved = saveWorkspaceHistory(candidate);
            if (!saved.ok) {
              text("extendError", saved.message);
              return;
            }
            updateHistoryTabBadge();
            modal.close();
            if (!$("historyView").hidden) renderHistory();
            renderBoard();
            toast("已更新返工上限至 " + val + " 轮并记入历史");
          } catch (err) {
            text("extendError", err.message);
          }
        },
        "primary",
      ],
    ],
  );
  const limitInput = $("newLimit");
  modal.addEventListener(
    "close",
    () => {
      if (limitInput && limitInput.isConnected) {
        $("body").replaceChildren();
        $("actions").replaceChildren();
      }
    },
    { once: true },
  );
}

function openHistory(focusId = "") {
  if (custom || fileBusy) return;
  if (focusId) historySelectedId = focusId;
  changeTab(false, false, false, true);
  renderHistory();
}

function roundLineSummary(rnd) {
  const total = rnd.criteria.length;
  const reworks = rnd.criteria.filter((c) => c.decision === "rework").length;
  const failed = rnd.criteria.filter((c) => ["failed", "incomplete"].includes(c.evidenceStatus)).length;
  const accepted = rnd.criteria.filter((c) => c.decision === "accepted").length;
  const parts = [total + " 项验收"];
  if (reworks) parts.push(reworks + " 项退回");
  if (failed) parts.push(failed + " 项检查失败");
  if (accepted) parts.push(accepted + " 项已接受");
  if (!reworks && !failed && !accepted) parts.push(historyOutcomeLabels[rnd.outcome] || "待确认");
  return parts.join("，");
}

function renderHistory() {
  if (custom || !workspaceHistory) return;
  const info = historyAnalysis();
  const filtered = filterHistoryCriteria(info.criteria, historyFilter);
  if (!filtered.some((c) => c.id === historySelectedId)) {
    historySelectedId = filtered[0]?.id || "";
  }
  const active = filtered.find((c) => c.id === historySelectedId) || null;

  const interventionHtml = info.paused
    ? '<section class="historyAlert" id="historyPauseBanner">' +
      "<h3>需要人工介入 · 已暂停继续返工</h3>" +
      info.stopReasons.map((r) => "<p>" + esc(r) + "</p>").join("") +
      (info.repeatedFailures.length
        ? '<ul class="historyAlertList">' +
          info.repeatedFailures
            .map(
              (r) =>
                "<li><b>" +
                esc(r.id) +
                "</b>（" +
                esc(repeatLevelLabels[r.level]) +
                "）：" +
                esc(r.detail) +
                "</li>",
            )
            .join("") +
          "</ul>"
        : "") +
      '<div class="historyActions">' +
      '<button id="histExtend" class="primary">授权延长轮次</button>' +
      '<button id="histRework" class="basic">导出返工任务</button>' +
      '<button id="histExportAlert" class="basic">导出复验历史</button>' +
      "</div></section>"
    : "";

  const showRecoveryBanner =
    (historyCacheState === "corrupt" || historyCacheState === "incompatible") &&
    !historyCorruptDeferred;
  const recoveryHtml = showRecoveryBanner
    ? '<section class="historyAlert" id="historyRecoveryBanner">' +
      "<h3>" +
      esc(
        historyCacheState === "incompatible"
          ? "检测到本机复验历史版本不兼容"
          : "检测到本机复验历史损坏",
      ) +
      "</h3>" +
      "<p>当前验收内容已保留，历史记录暂时无法读取。你可以先备份原始记录，再从备份恢复或重新建立历史。</p>" +
      '<div class="historyActions">' +
      '<button id="histBackupRaw" class="basic">备份原始记录</button>' +
      '<button id="histRestoreBackup" class="basic">从备份恢复</button>' +
      '<button id="histRebuild" class="basic">重新建立历史</button>' +
      '<button id="histDeferRecovery" class="linkBtn">暂不处理</button>' +
      "</div></section>"
    : "";

  const noticeHtml =
    historyNotice && !showRecoveryBanner
      ? '<div class="alert" id="historyNotice">' + esc(historyNotice) + "</div>"
      : "";

  const overviewHtml =
    '<section class="historyOverview">' +
    [
      ["当前验收轮次", "第 " + info.currentRound + " 轮"],
      [
        "当前连续返工 / 上限",
        info.reworkUsed +
          " / " +
          info.reworkLimit +
          (info.totalReworkRounds !== info.reworkUsed
            ? "（累计 " + info.totalReworkRounds + "）"
            : ""),
      ],
      ["累计退回次数", String(info.totalRejections)],
      ["本轮待复验", String(info.pendingReverifyCount)],
      [
        "重复失败",
        info.confirmedRepeatCount +
          " 确认" +
          (info.suspectedRepeatCount ? " · " + info.suspectedRepeatCount + " 疑似" : ""),
      ],
      ["等待人工确认", String(info.awaitingHumanCount)],
      ["人工介入状态", info.needsIntervention ? "需人工介入" : "正常"],
    ]
      .map(
        ([label, val]) =>
          '<div class="historyCard"><small>' + esc(label) + "</small><b>" + esc(val) + "</b></div>",
      )
      .join("") +
    "</section>";

  const syncInfo = currentSyncStatus();
  const toolbarHtml =
    '<div class="historyBar">' +
    '<button id="histSave" class="basic">保存当前轮次摘要</button>' +
    '<button id="histExport" class="basic">备份全部历史</button>' +
    '<button id="histImport" class="basic">恢复历史备份</button>' +
    '<button id="histLimit" class="basic">调整返工上限</button>' +
    '<span class="push"></span>' +
    '<span id="historySyncBadge" class="syncBadge ' +
    esc(syncInfo.code) +
    '" title="' +
    esc(syncInfo.detail) +
    '">' +
    esc(syncInfo.label) +
    "</span>" +
    '<small>' +
    esc(syncInfo.detail) +
    "</small>" +
    "</div>";

  const timelineHtml =
    '<section class="historyPanel"><h3>验收时间线</h3>' +
    (info.rounds.length
      ? info.rounds
          .map(
            (rnd) =>
              '<details class="timelineItem"' +
              (rnd.seq === info.rounds.length ? " open" : "") +
              "><summary><b>第 " +
              esc(rnd.seq) +
              " 轮" +
              (rnd.rework ? "（返工复验）" : "（首次验收）") +
              "</b><span>" +
              esc(roundLineSummary(rnd)) +
              "</span><small>" +
              esc(rnd.createdAt ? when(rnd.createdAt) : "时间未知（旧版记录）") +
              "</small></summary>" +
              '<div class="timelineMeta">' +
              "<span>" +
              esc(plainSourceLabel(rnd.source)) +
              "</span>" +
              (rnd.head ? "<span>最近一次提交：" + esc(rnd.head) + "</span>" : "") +
              (rnd.branch ? "<span>分支：" + esc(rnd.branch) + "</span>" : "") +
              "<span>状态：" +
              esc(historyOutcomeLabels[rnd.outcome] || rnd.outcome) +
              "</span></div>" +
              techDetailsHtml([
                ["轮次标识", rnd.id],
                ["数据来源", rnd.source],
                ["HEAD", rnd.head || ""],
                ["分支", rnd.branch || ""],
                ["格式版本", HISTORY_SCHEMA],
              ]) +
              (rnd.diff &&
              ["added", "removed", "changed", "evidenceChanged", "reusable"].some(
                (k) => rnd.diff[k]?.length,
              )
                ? '<p class="timelineDiff">变化：' +
                  [
                    rnd.diff.added?.length ? "新增 " + rnd.diff.added.join("、") : "",
                    rnd.diff.removed?.length ? "移除 " + rnd.diff.removed.join("、") : "",
                    rnd.diff.changed?.length ? "定义变化 " + rnd.diff.changed.join("、") : "",
                    rnd.diff.evidenceChanged?.length
                      ? "证据变化 " + rnd.diff.evidenceChanged.join("、")
                      : "",
                    rnd.diff.reusable?.length ? "可沿用 " + rnd.diff.reusable.join("、") : "",
                  ]
                    .filter(Boolean)
                    .map(esc)
                    .join(" · ") +
                  "</p>"
                : "") +
              '<div class="timelineCriteria">' +
              rnd.criteria
                .map(
                  (c) =>
                    '<div class="timelineRow"><code>' +
                    esc(c.id) +
                    "</code><span>" +
                    esc(c.title) +
                    '</span><span class="pill ' +
                    esc(c.evidenceStatus) +
                    '">' +
                    esc(historyEvidenceStates[c.evidenceStatus] || c.evidenceStatus) +
                    '</span><span class="pill ' +
                    esc(c.decision) +
                    '">' +
                    esc(historyDecisionStates[c.decision] || c.decision) +
                    "</span>" +
                    (c.reason
                      ? '<p class="observedText">说明：' + esc(c.reason) + "</p>"
                      : "") +
                    "</div>",
                )
                .join("") +
              "</div></details>",
          )
          .join("")
      : '<p class="mapHint">尚无已保存的历史轮次。点击「保存当前轮次摘要」、导入复验历史，或完成一次「开始复验」后将自动记录时间线。</p>') +
    (info.extensions.length
      ? '<details class="timelineItem" open><summary><b>返工上限调整记录（' +
        info.extensions.length +
        " 条）</b></summary>" +
        info.extensions
          .map(
            (e) =>
              '<div class="timelineRow"><span>' +
              esc(e.fromLimit) +
              " → " +
              esc(e.toLimit) +
              " 轮</span><small>" +
              esc(e.time ? when(e.time) : "时间未知") +
              "</small><p>" +
              esc(e.reason) +
              "</p></div>",
          )
          .join("") +
        "</details>"
      : "") +
    "</section>";

  const filterButtons = [
    ["all", "全部历史"],
    ["unresolved", "尚未解决"],
    ["repeat_failed", "重复失败"],
    ["awaiting_reverify", "等待复验"],
    ["awaiting_human", "等待人工确认"],
    ["accepted", "已接受"],
    ["removed_or_changed", "已移除或定义变化"],
  ];

  const listHtml = filtered.length
    ? filtered
        .map(
          (c) =>
            '<button class="historyItem' +
            (c.id === historySelectedId ? " current" : "") +
            '" data-hid="' +
            esc(c.id) +
            '"><div><span class="roundId">' +
            esc(c.id) +
            '</span><span class="pill lc-' +
            esc(c.lifecycle) +
            '">' +
            esc(lifecycleLabels[c.lifecycle] || c.lifecycle) +
            "</span></div><b>" +
            esc(c.title) +
            "</b><small>证据：" +
            esc(historyEvidenceStates[c.evidenceStatus] || c.evidenceStatus) +
            " · 决定：" +
            esc(historyDecisionStates[c.decisionStatus] || c.decisionStatus) +
            (c.consecutiveFailures >= 2 ? " · 连续失败 " + c.consecutiveFailures + " 轮" : "") +
            (c.consecutiveReworks >= 2 ? " · 连续退回 " + c.consecutiveReworks + " 轮" : "") +
            "</small></button>",
        )
        .join("")
    : '<div class="blank">当前筛选下没有历史条目。</div>';

  const detailHtml = active
    ? '<div class="historyDetailHead"><span class="roundId">' +
      esc(active.id) +
      '</span><span class="pill ' +
      esc(active.evidenceStatus) +
      '">证据：' +
      esc(historyEvidenceStates[active.evidenceStatus] || active.evidenceStatus) +
      '</span><span class="pill ' +
      esc(active.decisionStatus) +
      '">决定：' +
      esc(historyDecisionStates[active.decisionStatus] || active.decisionStatus) +
      '</span><span class="pill lc-' +
      esc(active.lifecycle) +
      '">' +
      esc(lifecycleLabels[active.lifecycle] || active.lifecycle) +
      '</span><span class="push"></span>' +
      (active.currentIndex >= 0
        ? '<button class="linkBtn" data-jump="' + esc(active.currentIndex) + '">定位到验收项 →</button>'
        : '<span class="roundRemovedTag">已从本轮移除</span>') +
      "</div><h4>" +
      esc(active.title) +
      "</h4>" +
      (active.repeatLevel !== "none"
        ? '<div class="roundPrev"><b>' +
          esc(repeatLevelLabels[active.repeatLevel]) +
          "</b><span>" +
          esc(active.repeatDetail) +
          "</span></div>"
        : "") +
      '<p class="roundMeta">连续检查失败：<b>' +
      esc(active.consecutiveFailures) +
      "</b> 轮 · 连续人工退回：<b>" +
      esc(active.consecutiveReworks) +
      "</b> 轮</p>" +
      '<div class="historyTrack">' +
      active.history
        .map((h, i) => {
          const prev = i > 0 ? active.history[i - 1] : null;
          const evDelta = plainEvidenceDelta(prev, h, data.workspace);
          return (
            '<article class="trackRow"><div class="roundRowHead"><b>' +
            esc(h.roundLabel) +
            '</b><span class="pill ' +
            esc(h.evidenceStatus) +
            '">' +
            esc(historyEvidenceStates[h.evidenceStatus] || h.evidenceStatus) +
            '</span><span class="pill ' +
            esc(h.decision) +
            '">' +
            esc(historyDecisionStates[h.decision] || h.decision) +
            "</span><small>" +
            esc(evDelta.label) +
            "</small></div>" +
            '<p class="roundMeta"><b>要求：</b>' +
            esc(h.title) +
            "（" +
            esc(historyKinds[h.kind] || h.kind) +
            "）</p>" +
            (h.reason
              ? '<p class="roundMeta observedText"><b>退回/说明：</b>' + esc(h.reason) + "</p>"
              : "") +
            (h.failureSummary
              ? '<p class="roundMeta"><b>失败摘要：</b>' + esc(h.failureSummary) + "</p>"
              : "") +
            techDetailsHtml([
              ["原始状态", h.evidenceStatus],
              ["退出码", Number.isInteger(h.exitCode) ? h.exitCode : ""],
              ["evidenceKey", h.evidenceKey ? String(h.evidenceKey).slice(0, 16) + "…" : ""],
              ["失败用例", (h.failedCases || []).join("、")],
              ["来源", h.source],
            ]) +
            "</article>"
          );
        })
        .join("") +
      "</div>"
    : '<div class="blank">请选择左侧验收项查看单项历史。</div>';

  $("historyView").innerHTML =
    recoveryHtml +
    noticeHtml +
    interventionHtml +
    overviewHtml +
    toolbarHtml +
    timelineHtml +
    '<section class="historyPanel"><h3>按验收编号追踪</h3>' +
    '<div class="switches" id="historyFilters">' +
    filterButtons
      .map(
        ([k, label]) =>
          '<button class="' +
          (historyFilter === k ? "active" : "") +
          '" data-hfilter="' +
          k +
          '">' +
          esc(label) +
          "</button>",
      )
      .join("") +
    '</div><div class="historyGrid"><div id="historyList">' +
    listHtml +
    '</div><div id="historyDetail">' +
    detailHtml +
    "</div></div></section>";

  if ($("histBackupRaw")) $("histBackupRaw").onclick = backupCorruptHistory;
  if ($("histRestoreBackup")) $("histRestoreBackup").onclick = () => $("historyFile").click();
  if ($("histRebuild")) $("histRebuild").onclick = confirmRebuildHistory;
  if ($("histDeferRecovery"))
    $("histDeferRecovery").onclick = () => {
      historyCorruptDeferred = true;
      renderHistory();
    };
  if ($("histSave"))
    $("histSave").onclick = () => {
      const saved = recordCurrentRoundSnapshot("report");
      renderHistory();
      if (saved.ok) toast("已保存本轮摘要到复验历史");
      else toast(saved.message);
    };
  if ($("histExport")) $("histExport").onclick = exportHistoryFile;
  if ($("histExportAlert")) $("histExportAlert").onclick = exportHistoryFile;
  if ($("histImport")) $("histImport").onclick = () => $("historyFile").click();
  if ($("histLimit")) $("histLimit").onclick = openExtendLimitDialog;
  if ($("histExtend")) $("histExtend").onclick = openExtendLimitDialog;
  if ($("histRework"))
    $("histRework").onclick = () => {
      $("handoff").click();
      if ($("tabRework")) $("tabRework").click();
    };
  $("historyFilters").onclick = (event) => {
    const btn = event.target.closest("[data-hfilter]");
    if (!btn) return;
    historyFilter = btn.dataset.hfilter;
    renderHistory();
  };
  $("historyList").onclick = (event) => {
    const btn = event.target.closest("[data-hid]");
    if (!btn) return;
    historySelectedId = btn.dataset.hid;
    renderHistory();
  };
  $("historyDetail").onclick = (event) => {
    const btn = event.target.closest("[data-jump]");
    if (!btn) return;
    const target = Number(btn.dataset.jump);
    if (!Number.isInteger(target) || target < 0 || target >= items().length) return;
    index = target;
    view = "all";
    changeTab(true);
    renderBoard();
  };
}
