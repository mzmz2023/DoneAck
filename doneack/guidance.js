// Plain-language Chinese labels, deterministic 9-scenario next-step guidance,
// first-time inline onboarding, 3-part error formatting, and honest sync status.
// Display-only layer: never modifies underlying JSON schemas, CLI/MCP identifiers, or approval rules.

const ONBOARDING_KEY = "doneack.onboarding.dismissed.1";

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
  report: "审查报告",
  "round-legacy": "上一次验收记录",
  review: "客户验收结果",
  import: "导入的历史备份",
  manual: "人工记录",
};

const PLAIN_STATUS_LABELS = {
  manual: "需要人工确认",
  missing: "尚未完成检查",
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

function isOnboardingDismissed() {
  try {
    return localStorage.getItem(ONBOARDING_KEY) === "1";
  } catch {
    return false;
  }
}

function setOnboardingDismissed(dismissed) {
  try {
    if (dismissed) localStorage.setItem(ONBOARDING_KEY, "1");
    else if (typeof localStorage.removeItem === "function") localStorage.removeItem(ONBOARDING_KEY);
    else localStorage.setItem(ONBOARDING_KEY, "0");
  } catch {}
}

function renderOnboardingGuide(isCustom) {
  if (isOnboardingDismissed()) return "";
  const steps = [
    ["1", "选择项目或体验演示", "可直接在离线演示中体验，或用桌面工作台打开本地 Git 项目"],
    ["2", "建立验收标准", "把你的需求逐条列成可以核对的结果"],
    ["3", "查看项目功能及实现", "从「功能地图」和「项目拆解」看懂 AI 改了什么"],
    ["4", "确认结果或退回问题", "逐项写一句说明；有问题就退回并生成 AI 返工任务"],
    ["5", "复验并完成签收", "核对修改后的新结果，全部确认后再生成客户验收页"],
  ];
  return (
    '<section class="onboardingCard" id="onboardingGuide" aria-label="首次使用引导">' +
    '<div class="onboardingHead"><b>首次使用 · 5 步完成交付验收</b>' +
    '<span class="push"></span>' +
    (!isCustom ? '<button type="button" class="linkBtn" data-onboard="features">先看功能地图 →</button>' : "") +
    '<button type="button" class="linkBtn" id="skipOnboarding" data-onboard="skip">跳过引导</button></div>' +
    '<ol class="onboardingSteps">' +
    steps
      .map(
        ([n, title, desc]) =>
          '<li><span>' + esc(n) + "</span><div><b>" + esc(title) + "</b><small>" + esc(desc) + "</small></div></li>",
      )
      .join("") +
    "</ol></section>"
  );
}

function describeSyncStatus(ctx) {
  const info = ctx || {};
  if (info.isCustom) {
    return {
      code: "browser_only",
      label: "当前仅保存在浏览器",
      detail: "独立人工验收没有关联本地仓库，请及时「保存验收进度」或生成客户验收页。",
    };
  }
  if (info.cacheState === "corrupt" || info.cacheState === "incompatible" || info.cacheState === "unavailable") {
    return {
      code: "unknown",
      label: "当前无法确认同步状态",
      detail: "当前浏览器本地历史异常或不可用，无法确认与桌面端是否一致。请先备份当前记录。",
    };
  }
  if (info.exportedBackup) {
    return {
      code: "backup_exported",
      label: "已生成本地备份 · 等待桌面端导入",
      detail: "已下载备份文件。若要在桌面工作台或 CLI 中查看最新轮次，请在桌面「回执复核 → 恢复历史备份」中选择该文件。",
    };
  }
  if (info.embeddedMatchesLocal && info.embeddedRoundCount > 0) {
    return {
      code: "desktop_imported",
      label: "已由桌面端读取",
      detail: "生成本报告时，本机私有历史已包含当前已保存的历史轮次。",
    };
  }
  if (info.localRoundCount > info.embeddedRoundCount || info.hasLocalUnsyncedChanges) {
    return {
      code: "manual_needed",
      label: "需要手动同步",
      detail: "你在当前浏览器中有桌面尚未记录的新轮次或调整。请先点击「备份全部历史」或「保存本次验收」，再回到桌面导入。",
    };
  }
  return {
    code: "browser_only",
    label: "当前仅保存在浏览器",
    detail: "浏览器记录与桌面私有目录不会自动同步；需要跨窗口或命令行核对时，请导出备份后手动导入。",
  };
}

function computeNextStep(ctx) {
  const items = Array.isArray(ctx?.criteria) ? ctx.criteria : [];
  const total = items.length;
  const isCustom = Boolean(ctx?.isCustom);
  const hist = ctx?.history || null;
  const verdicts = ctx?.verdicts || {};
  const cacheState = ctx?.cacheState || "ok";
  const hasDataError =
    !isCustom && ["corrupt", "incompatible", "quota", "unavailable"].includes(cacheState);
  const snapshotNote = isCustom
    ? "说明：当前为独立人工验收，仅保存在本浏览器，不读取本地代码。"
    : "说明：当前页面基于生成时的项目快照；若代码有新改动，请重新生成报告后再确认。";

  let accepted = 0;
  let failed = 0;
  let rework = 0;
  let stale = 0;
  let missingOrIncomplete = 0;
  let awaitingHuman = 0;
  let firstFailed = null;
  let firstStale = null;
  let firstRework = null;

  for (const r of items) {
    const v = verdicts[r.id] || "pending";
    const status = r.status || "manual";
    const canAccept = status === "manual" || status === "ready";
    if (v === "accepted" && canAccept) {
      accepted++;
      continue;
    }
    if (v === "rework") {
      rework++;
      if (!firstRework) firstRework = r;
    }
    if (status === "failed") {
      failed++;
      if (!firstFailed) firstFailed = r;
    } else if (status === "stale") {
      stale++;
      if (!firstStale) firstStale = r;
    } else if (status === "missing" || status === "incomplete") {
      missingOrIncomplete++;
    } else {
      awaitingHuman++;
    }
  }

  const fixNeeded = new Set(
    items
      .filter((r) => verdicts[r.id] === "rework" || r.status === "failed")
      .map((r) => r.id),
  ).size;
  const reverifyNeeded = items.filter((r) => r.status === "stale" || r.status === "missing" || r.status === "incomplete").length;
  const pct = total ? Math.round((100 * accepted) / total) : 0;
  const readyForFinal = total > 0 && accepted === total && !hist?.paused && !hasDataError;

  const base = {
    total,
    accepted,
    pct,
    fixNeeded,
    reverifyNeeded,
    awaitingHuman,
    readyForFinal,
    round: hist?.currentRound || 1,
    reworkUsed: hist?.reworkUsed || 0,
    reworkLimit: hist?.reworkLimit || 3,
    paused: Boolean(hist?.paused),
    riskSummary: "",
    snapshotNote,
  };

  // Priority: data_error > no_plan > limit_paused > failed > stale > rework > missing > awaiting_human > all_accepted
  if (hasDataError) {
    return {
      ...base,
      code: "data_error",
      tone: "warn",
      title: "部分验收记录无法读取，当前内容已保留。",
      detail:
        cacheState === "quota"
          ? "浏览器存储空间不足，部分历史未能写入。请先备份已有记录并清理空间。"
          : cacheState === "unavailable"
            ? "当前浏览器禁止使用本地存储，请及时保存备份以免关闭页面后丢失。"
            : "本机缓存的复验历史损坏或版本不兼容，请进入复验历史备份原始数据并选择恢复方式。",
      riskSummary: "存在本机历史记录读取或写入异常，请先处理以免后续轮次无法保存。",
      primary: { id: "recover_history", label: "检查并恢复记录" },
      secondary: null,
    };
  }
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
          ? "已达到本次返工上限（" + hist.reworkUsed + "/" + hist.reworkLimit + " 轮），需要你决定是否继续。"
          : "检测到重复失败，已暂停继续返工，需要你决定是否继续。",
      detail: hist.stopReasons?.[0] || "请先查看历史原因，再决定继续排查、延长轮次或人工处理。",
      riskSummary: hist.stopReasons?.[0] || "",
      primary: { id: "history", label: "查看返工历史" },
      secondary: { id: "extend", label: "人工决定下一步" },
    };
  }
  if (failed > 0) {
    return {
      ...base,
      code: "failed",
      tone: "warn",
      title: "有 " + failed + " 项检查未通过，当前不能完成验收。",
      detail: firstFailed
        ? "优先处理「" + firstFailed.id + " · " + firstFailed.title + "」，修复后重新运行相关检查。"
        : "请先查看失败项详情，或导出返工任务让 AI 修复后再重新检查。",
      riskSummary: firstFailed ? firstFailed.id + " · " + firstFailed.title : "",
      primary: { id: "filter_issue", label: "查看问题" },
      secondary: { id: "rework_task", label: "生成 AI 返工任务" },
    };
  }
  if (stale > 0) {
    return {
      ...base,
      code: "stale",
      tone: "info",
      title: "项目已经修改，之前的验证结果需要重新检查。",
      detail: firstStale
        ? "有 " + stale + " 项（如 " + firstStale.id + "）的文件或验收要求已变化，需重新运行检查并生成新报告。"
        : "有 " + stale + " 项的文件或验收要求发生变化，需重新运行检查并生成新报告。",
      riskSummary: firstStale ? firstStale.id + " · " + firstStale.title : "",
      primary: { id: "filter_reverify", label: "查看需要复验的功能" },
      secondary: null,
    };
  }
  if (rework > 0) {
    return {
      ...base,
      code: "rework",
      tone: "warn",
      title: "有 " + rework + " 项问题需要修改。",
      detail: firstRework
        ? "已标记「" + firstRework.id + " · " + firstRework.title + "」等需要修改，可整理成返工任务交给 AI。"
        : "可以把退回说明和复现步骤整理成返工任务交给 AI，修改完成后重新验收。",
      riskSummary: firstRework ? firstRework.id + " · " + firstRework.title : "",
      primary: { id: "rework_task", label: "生成 AI 返工任务" },
      secondary: { id: "filter_issue", label: "查看退回项目" },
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
      title: "自动检查已经通过，还有 " + awaitingHuman + " 项等待人工确认。",
      detail: "请亲自核对实际效果，填写验收说明后点击「接受此项」或「退回修改」。",
      primary: { id: "filter_pending", label: "继续验收" },
      secondary: null,
    };
  }
  return {
    ...base,
    code: "all_accepted",
    tone: "done",
    title: "当前报告中的验收项已经全部确认。",
    detail: isCustom
      ? "你可以生成客户验收页或下载验收结果留存。"
      : "你可以导出验收结果；若需核对磁盘最新代码，请在桌面工作台或命令行运行最终验收检查。",
    primary: { id: "export", label: "导出验收结果" },
    secondary: null,
  };
}
