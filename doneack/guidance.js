// Plain-language Chinese labels, deterministic next-step guidance, and honest sync status.
// Display-only layer: never modifies underlying JSON schemas, CLI/MCP identifiers, or approval rules.

const PLAIN_TERMS = {
  HEAD: "最近一次提交",
  Workspace: "当前项目",
  Evidence: "验证依据",
  evidenceKey: "验证依据标识",
  "doneack-round/1": "上一次验收记录",
  "doneack-history/1": "复验历史备份",
  "doneack-session/1": "统一验收存档",
  "doneack-review/1": "客户验收结果",
  "doneack-draft/1": "独立人工验收草稿",
  Gate: "最终验收检查",
};

const PLAIN_SOURCE_LABELS = {
  report: "本次审查报告",
  "round-legacy": "上一次验收记录",
  review: "客户验收结果",
  import: "导入的历史备份",
  manual: "人工记录",
};

const PLAIN_STATUS_LABELS = {
  manual: "需要人工确认",
  missing: "尚未检查",
  failed: "检查未通过",
  incomplete: "验证不完整",
  stale: "项目已变化，需要重新检查",
  ready: "检查通过，等待人工确认",
  unknown: "状态未知",
};

function plainSourceLabel(source) {
  return "来源：" + (PLAIN_SOURCE_LABELS[source] || (source ? String(source) : "未知来源"));
}

function plainStatusLabel(status) {
  return PLAIN_STATUS_LABELS[status] || PLAIN_STATUS_LABELS.unknown;
}

function plainEvidenceDelta(prev, curr, workspace) {
  if (!prev) return { label: "首次出现", raw: "first" };
  if (prev.title !== curr.title || prev.kind !== curr.kind)
    return { label: "验收要求已变化", raw: "definition_changed" };
  const prevValid =
    typeof historyValidEvidenceKey === "function"
      ? historyValidEvidenceKey(prev.evidenceKey, workspace)
      : Boolean(prev.evidenceKey);
  const currValid =
    typeof historyValidEvidenceKey === "function"
      ? historyValidEvidenceKey(curr.evidenceKey, workspace)
      : Boolean(curr.evidenceKey);
  if (prevValid && currValid) {
    return prev.evidenceKey === curr.evidenceKey
      ? { label: "文件和检查结果未变化", raw: "evidenceKey_unchanged" }
      : { label: "文件或检查结果已变化", raw: "evidenceKey_changed" };
  }
  return { label: "暂无法判断变化（缺少历史标识）", raw: "evidenceKey_unknown" };
}

function plainExitHint(code) {
  if (code === 0) return "检查正常完成";
  if (Number.isInteger(code)) return "检查未通过，查看技术详情";
  return "未记录执行结果";
}

function formatUserError(what, why, nextStep) {
  return [
    what || "无法完成操作。",
    why ? "原因：" + why : "",
    nextStep ? "建议：" + nextStep : "",
  ]
    .filter(Boolean)
    .join(" ");
}

function techDetailsHtml(rows, summaryText = "查看技术详情") {
  const valid = (rows || []).filter(([, value]) => value !== undefined && value !== null && String(value) !== "");
  if (!valid.length) return "";
  return (
    '<details class="techDetails"><summary>' +
    esc(summaryText) +
    '</summary><dl class="techList">' +
    valid
      .map(
        ([label, value]) =>
          "<dt>" + esc(label) + "</dt><dd><code>" + esc(value) + "</code></dd>",
      )
      .join("") +
    "</dl></details>"
  );
}

function describeSyncStatus(ctx) {
  const info = ctx || {};
  if (info.isCustom) {
    return {
      code: "browser_only",
      label: "仅保存在当前浏览器",
      detail: "独立人工验收没有关联本地仓库，请及时「保存本次验收」或导出客户验收页。",
    };
  }
  if (info.cacheState === "corrupt" || info.cacheState === "incompatible" || info.cacheState === "unavailable") {
    return {
      code: "unknown",
      label: "无法确认同步状态",
      detail: "当前浏览器本地历史异常或不可用，无法确认与桌面工作台是否一致。请先备份当前记录。",
    };
  }
  if (info.exportedBackup) {
    return {
      code: "backup_exported",
      label: "已生成可供桌面导入的备份",
      detail: "已下载备份文件。若要在桌面工作台或 CLI 中查看最新轮次，请在桌面「回执复核 → 恢复历史备份」中选择该文件。",
    };
  }
  if (info.embeddedMatchesLocal && info.embeddedRoundCount > 0) {
    return {
      code: "desktop_imported",
      label: "已导入桌面工作台",
      detail: "生成本报告时，本机记录已包含当前已保存的历史轮次。",
    };
  }
  if (info.localRoundCount > info.embeddedRoundCount || info.hasLocalUnsyncedChanges) {
    return {
      code: "manual_needed",
      label: "需要手动同步",
      detail: "你在当前浏览器中有桌面尚未记录的新轮次或调整。请先点击「备份全部历史」，再回到桌面导入。",
    };
  }
  return {
    code: "browser_only",
    label: "仅保存在当前浏览器",
    detail: "浏览器记录与桌面私有目录不会自动同步；需要跨窗口或命令行核对时，请导出备份后手动导入。",
  };
}

function computeNextStep(ctx) {
  const items = Array.isArray(ctx?.criteria) ? ctx.criteria : [];
  const total = items.length;
  const isCustom = Boolean(ctx?.isCustom);
  const hist = ctx?.history || null;
  const verdicts = ctx?.verdicts || {};
  const snapshotNote = isCustom
    ? "说明：当前为独立人工验收，仅保存在本浏览器，不读取本地代码。"
    : "说明：当前页面基于生成时的项目快照；若代码有新改动，请重新生成报告后再确认。";

  let accepted = 0;
  let failed = 0;
  let rework = 0;
  let stale = 0;
  let missingOrIncomplete = 0;
  let awaitingHuman = 0;

  for (const r of items) {
    const v = verdicts[r.id] || "pending";
    const status = r.status || "manual";
    const canAccept = status === "manual" || status === "ready";
    if (v === "accepted" && canAccept) {
      accepted++;
      continue;
    }
    if (v === "rework") rework++;
    if (status === "failed") failed++;
    else if (status === "stale") stale++;
    else if (status === "missing" || status === "incomplete") missingOrIncomplete++;
    else awaitingHuman++;
  }

  const fixNeeded = new Set(
    items
      .filter((r) => verdicts[r.id] === "rework" || r.status === "failed")
      .map((r) => r.id),
  ).size;
  const reverifyNeeded = items.filter((r) => r.status === "stale" || r.status === "missing" || r.status === "incomplete").length;
  const readyForFinal = total > 0 && accepted === total && !hist?.paused;

  const base = {
    total,
    accepted,
    fixNeeded,
    reverifyNeeded,
    awaitingHuman,
    readyForFinal,
    round: hist?.currentRound || 1,
    reworkUsed: hist?.reworkUsed || 0,
    reworkLimit: hist?.reworkLimit || 3,
    paused: Boolean(hist?.paused),
    snapshotNote,
  };

  if (!total) {
    return {
      ...base,
      code: "no_plan",
      tone: "info",
      title: "这个项目还没有验收标准。",
      detail: "先列出 3–5 条可以验证的结果，DoneAck 才能帮你逐项核对。",
      primary: { id: "setup", label: "创建验收清单" },
      secondary: null,
    };
  }
  if (hist?.paused) {
    return {
      ...base,
      code: "limit_paused",
      tone: "warn",
      title:
        hist.reworkUsed >= hist.reworkLimit
          ? "已连续返工 " + hist.reworkUsed + " 轮，需要你决定是否继续。"
          : "检测到重复失败，已暂停自动返工，需要你决定是否继续。",
      detail: hist.stopReasons?.[0] || "请先查看历史原因，再决定继续排查、延长轮次或人工处理。",
      primary: { id: "history", label: "查看返工历史" },
      secondary: { id: "extend", label: "人工决定下一步" },
    };
  }
  if (failed > 0) {
    return {
      ...base,
      code: "failed",
      tone: "warn",
      title: "有 " + failed + " 项功能未通过检查，暂时不能交付。",
      detail: "请先查看失败项详情，或导出返工任务让 AI 修复后再重新检查。",
      primary: { id: "filter_issue", label: "查看问题" },
      secondary: { id: "rework_task", label: "生成返工任务" },
    };
  }
  if (rework > 0) {
    return {
      ...base,
      code: "rework",
      tone: "warn",
      title: "有 " + rework + " 项问题需要修改。",
      detail: "可以把退回说明和复现步骤整理成返工任务交给 AI，修改完成后重新验收。",
      primary: { id: "rework_task", label: "生成 AI 返工任务" },
      secondary: { id: "filter_issue", label: "查看退回项目" },
    };
  }
  if (stale > 0) {
    return {
      ...base,
      code: "stale",
      tone: "info",
      title: "项目已经修改，之前的检查结果需要重新验证。",
      detail: "有 " + stale + " 项的文件或验收要求发生变化，需重新运行检查并生成新报告。",
      primary: { id: "filter_reverify", label: "查看需要重新检查的项目" },
      secondary: null,
    };
  }
  if (missingOrIncomplete > 0) {
    return {
      ...base,
      code: "missing",
      tone: "info",
      title: "还有 " + missingOrIncomplete + " 项功能没有完成验证。",
      detail: "缺少检查记录或验证不完整的项目暂时无法签收，请先补齐对应验证。",
      primary: { id: "filter_issue", label: "查看待检查项目" },
      secondary: null,
    };
  }
  if (awaitingHuman > 0) {
    return {
      ...base,
      code: "awaiting_human",
      tone: "ready",
      title: "自动检查已通过，还有 " + awaitingHuman + " 项等待你确认。",
      detail: "请亲自核对实际效果，填写验收说明后点击「接受此项」或「退回修改」。",
      primary: { id: "filter_pending", label: "继续验收" },
      secondary: null,
    };
  }
  return {
    ...base,
    code: "all_accepted",
    tone: "done",
    title: "当前报告中的验收项已全部确认。",
    detail: isCustom
      ? "你可以导出客户验收页或下载验收结果留存。"
      : "你可以导出客户验收结果；若需核对最新代码，请在桌面工作台或 CLI 运行最终验收检查。",
    primary: { id: "export", label: "导出验收结果" },
    secondary: null,
  };
}
