// Unified session archive (doneack-session/1) and content-based import auto-recognition.
// Uses pure synchronous SHA-256 for accidental-corruption integrity checks ONLY
// (NOT digital signatures, authentication, or tamper-proof proof).
// Strictly internal: never usable as a customer receipt and never exported to client pages.

const SESSION_SCHEMA = "doneack-session/1";
const SESSION_MAX_BYTES = 5 * 1024 * 1024;
const SESSION_MAX_PHOTO_TOTAL = 2800000;

const IMPORT_TYPE_LABELS = {
  "doneack-session/1": "统一验收存档（内部）",
  "doneack-round/1": "上一次验收记录（内部）",
  "doneack-history/1": "复验历史备份（内部）",
  "doneack-review/1": "客户验收结果（回执）",
  "doneack-draft/1": "独立人工验收草稿（内部）",
};

const SHA256_K = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

function utf8Bytes(str) {
  if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(str);
  const out = [];
  for (let i = 0; i < str.length; i++) {
    let c = str.charCodeAt(i);
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
    else if (c >= 0xd800 && c < 0xdc00 && i + 1 < str.length) {
      const c2 = str.charCodeAt(++i);
      const cp = 0x10000 + (((c & 0x3ff) << 10) | (c2 & 0x3ff));
      out.push(0xf0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3f), 0x80 | ((cp >> 6) & 0x3f), 0x80 | (cp & 0x3f));
    } else out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
  }
  return Uint8Array.from(out);
}

function sha256Hex(text) {
  const bytes = utf8Bytes(String(text ?? ""));
  const bitLen = bytes.length * 8;
  const padLen = ((bytes.length + 9 + 63) & ~63);
  const padded = new Uint8Array(padLen);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const view = new DataView(padded.buffer);
  const hi = Math.floor(bitLen / 0x100000000);
  const lo = bitLen >>> 0;
  view.setUint32(padLen - 8, hi, false);
  view.setUint32(padLen - 4, lo, false);

  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = new Uint32Array(64);
  const rrot = (x, n) => (x >>> n) | (x << (32 - n));

  for (let offset = 0; offset < padLen; offset += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4, false);
    for (let i = 16; i < 64; i++) {
      const s0 = rrot(w[i - 15], 7) ^ rrot(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rrot(w[i - 2], 17) ^ rrot(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let i = 0; i < 64; i++) {
      const S1 = rrot(e, 6) ^ rrot(e, 11) ^ rrot(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
      const S0 = rrot(a, 2) ^ rrot(a, 13) ^ rrot(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + temp1) >>> 0;
      d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((n) => n.toString(16).padStart(8, "0"))
    .join("");
}

function canonicalSessionBody(session) {
  return JSON.stringify({
    schema: session.schema,
    workspace: session.workspace,
    project: session.project,
    title: session.title,
    revision: session.revision,
    savedAt: session.savedAt,
    progress: session.progress,
    roundSnapshot: session.roundSnapshot,
    annotations: session.annotations,
    historySummary: session.historySummary,
  });
}

function buildSessionArchive(input) {
  const criteria = input.criteria || [];
  const anns = input.annotations || {};
  const roundRows = criteria.map((r) => {
    const a = anns[r.id] || {};
    const v =
      a.decision === "rework"
        ? "rework"
        : a.decision === "accepted" && (r.status === "manual" || r.status === "ready")
          ? "accepted"
          : "pending";
    return {
      id: r.id,
      title: r.title,
      kind: r.kind,
      key: r.evidenceKey ?? null,
      evidence: typeof a.evidence === "string" ? a.evidence : "",
      photo: typeof a.photo === "string" ? a.photo : "",
      previous: v === "rework" && typeof a.note === "string" ? a.note : "",
    };
  });
  const savedAnnotations = {};
  for (const r of criteria) {
    const a = anns[r.id] || {};
    savedAnnotations[r.id] = {
      evidence: typeof a.evidence === "string" ? a.evidence : "",
      photo: typeof a.photo === "string" ? a.photo : "",
      note: typeof a.note === "string" ? a.note : "",
      decision: ["pending", "accepted", "rework"].includes(a.decision) ? a.decision : "pending",
      previous: typeof a.previous === "string" ? a.previous : "",
    };
  }
  const progress = {
    total: criteria.length,
    accepted: roundRows.filter((_, i) => savedAnnotations[criteria[i].id].decision === "accepted" && (criteria[i].status === "manual" || criteria[i].status === "ready")).length,
    rework: roundRows.filter((_, i) => savedAnnotations[criteria[i].id].decision === "rework").length,
  };
  progress.pending = progress.total - progress.accepted - progress.rework;
  const body = {
    schema: SESSION_SCHEMA,
    workspace: input.workspace || "",
    project: input.project || "",
    title: input.title || "",
    revision: input.revision || "",
    savedAt: input.savedAt || new Date().toISOString(),
    progress,
    roundSnapshot: {
      schema: "doneack-round/1",
      workspace: input.workspace || "",
      rows: roundRows,
    },
    annotations: savedAnnotations,
    historySummary: input.historyDoc || null,
  };
  return {
    ...body,
    integrity: {
      algorithm: "sha256",
      digest: sha256Hex(canonicalSessionBody(body)),
      note: "用于检测文件意外损坏，非数字签名或身份验证。",
    },
  };
}

function validateSessionArchive(payload, workspace) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw Error(formatUserError("无法读取存档文件。", "文件结构不是有效的 JSON 对象。", "请选择 DoneAck 导出的 .session.json 存档。"));
  }
  if (payload.schema !== SESSION_SCHEMA) {
    throw Error(formatUserError("存档格式不兼容。", "这不是 doneack-session/1 统一验收存档。", "请确认文件来源后重新导入。"));
  }
  if (typeof workspace !== "string" || !workspace || payload.workspace !== workspace) {
    throw Error(formatUserError("无法恢复其他项目的存档。", "存档所属工作区与当前项目不一致。", "请切换到对应项目后再恢复。"));
  }
  if (typeof payload.revision !== "string" || !payload.revision) {
    throw Error(formatUserError("存档缺少版本标识。", "文件可能已损坏或不完整。", "请重新导出当前项目存档。"));
  }
  if (
    !payload.integrity ||
    payload.integrity.algorithm !== "sha256" ||
    typeof payload.integrity.digest !== "string" ||
    !/^[0-9a-f]{64}$/.test(payload.integrity.digest)
  ) {
    throw Error(formatUserError("存档缺少完整性校验摘要。", "文件可能已被截断或手动修改。", "请选择完整的原始存档文件。"));
  }
  const actualDigest = sha256Hex(canonicalSessionBody(payload));
  if (actualDigest !== payload.integrity.digest) {
    throw Error(formatUserError("存档完整性校验未通过。", "文件内容与校验摘要不一致，可能已损坏或被修改。", "请勿继续使用该文件，改用其他完整备份。"));
  }
  const roundRows = validateRound(payload.roundSnapshot, workspace);
  let histDoc = null;
  if (payload.historySummary !== null && payload.historySummary !== undefined) {
    histDoc = validateHistory(payload.historySummary, workspace);
  }
  let photoSize = 0;
  const cleanAnns = {};
  if (payload.annotations && typeof payload.annotations === "object" && !Array.isArray(payload.annotations)) {
    for (const row of roundRows) {
      const a = payload.annotations[row.id];
      if (!a || typeof a !== "object" || Array.isArray(a)) continue;
      const evidence = typeof a.evidence === "string" && a.evidence.length <= 1600 ? a.evidence : "";
      const note = typeof a.note === "string" && a.note.length <= 1600 ? a.note : "";
      const previous = typeof a.previous === "string" && a.previous.length <= 1600 ? a.previous : "";
      const photo = typeof a.photo === "string" && a.photo && validPhoto(a.photo) ? a.photo : "";
      if ((photoSize += photo.length) > SESSION_MAX_PHOTO_TOTAL) {
        throw Error(formatUserError("存档内截图总体积超限。", "文件超出安全导入限制。", "请清理旧截图后重新保存。"));
      }
      const decision = ["pending", "accepted", "rework"].includes(a.decision) ? a.decision : "pending";
      cleanAnns[row.id] = { evidence, note, previous, photo, decision };
    }
  }
  return {
    schema: SESSION_SCHEMA,
    workspace: payload.workspace,
    project: typeof payload.project === "string" ? payload.project : "",
    title: typeof payload.title === "string" ? payload.title : "",
    revision: payload.revision,
    savedAt: typeof payload.savedAt === "string" ? payload.savedAt : "",
    roundSnapshot: { schema: "doneack-round/1", workspace, rows: roundRows },
    annotations: cleanAnns,
    historySummary: histDoc,
  };
}

function detectImportType(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return "unknown";
  if (payload.schema === "doneack-session/1") return "doneack-session/1";
  if (payload.schema === "doneack-round/1") return "doneack-round/1";
  if (payload.schema === "doneack-history/1") return "doneack-history/1";
  if (payload.schema === "doneack-review/1") return "doneack-review/1";
  if (payload.schema === "doneack-draft/1") return "doneack-draft/1";
  return "unknown";
}

function buildImportPreview(payload, ctx) {
  const type = detectImportType(payload);
  if (type === "unknown") {
    throw Error(
      formatUserError(
        "无法识别这份文件。",
        "内容不是受支持的 DoneAck 验收存档、历史备份、上一次验收记录、客户回执或草稿。",
        "请确认是否选择了正确的 JSON 文件。",
      ),
    );
  }
  const isCustom = Boolean(ctx.isCustom);
  const currentCriteria = ctx.criteria || [];
  const workspace = ctx.workspace || "";
  const hasDraft = Boolean(ctx.hasDraft);

  if (type === "doneack-session/1") {
    if (isCustom) {
      throw Error(formatUserError("当前为独立人工验收模式。", "统一验收存档包含 Git 项目状态，不能导入独立模式。", "请先切回原 Git 报告再恢复。"));
    }
    const clean = validateSessionArchive(payload, workspace);
    const sameRevision = clean.revision === ctx.revision;
    const comparison = compareRounds(clean.roundSnapshot, currentCriteria, workspace);
    return {
      type,
      typeLabel: IMPORT_TYPE_LABELS[type],
      title: clean.title || clean.project || "当前项目",
      workspace: clean.workspace,
      savedAt: clean.savedAt,
      recoverable: sameRevision ? currentCriteria.length : comparison.counts.matched,
      unrecoverable: sameRevision ? 0 : Math.max(0, comparison.rows.length - comparison.counts.matched),
      invalidatedCount: sameRevision ? 0 : comparison.counts.evidenceChanged + comparison.counts.changed + comparison.counts.removed,
      replacesDraft: hasDraft,
      sameRevision,
      boundaryNote: sameRevision
        ? "与当前报告版本一致，可恢复观察、截图和说明；存档不能充当客户回执。"
        : "代码或报告版本已变化：所有决定将重置为「待确认」，旧观察和截图仅在文件与检查结果未变时沿用，存档不能充当客户回执。",
      parsed: clean,
      comparison,
    };
  }

  if (type === "doneack-round/1") {
    if (isCustom) {
      throw Error(formatUserError("当前为独立人工验收模式。", "上一次验收记录仅用于 Git 报告。", "请先切回原 Git 报告再继续验收。"));
    }
    const comparison = compareRounds(payload, currentCriteria, workspace);
    return {
      type,
      typeLabel: IMPORT_TYPE_LABELS[type],
      title: ctx.title || "当前项目",
      workspace: payload.workspace || "",
      savedAt: "",
      recoverable: comparison.counts.reusable,
      unrecoverable: comparison.counts.evidenceChanged + comparison.counts.changed + comparison.counts.removed + comparison.counts.unknown,
      invalidatedCount: comparison.counts.evidenceChanged + comparison.counts.changed + comparison.counts.removed,
      replacesDraft: hasDraft,
      boundaryNote: "将进入复验对照预览；取消不会修改当前内容。确认开始复验后，所有决定将重置为「待确认」。",
      parsed: payload,
      comparison,
    };
  }

  if (type === "doneack-history/1") {
    if (isCustom) {
      throw Error(formatUserError("当前为独立人工验收模式。", "复验历史备份仅用于 Git 报告。", "请先切回原 Git 报告再恢复历史。"));
    }
    const incoming = validateHistory(payload, workspace);
    return {
      type,
      typeLabel: IMPORT_TYPE_LABELS[type],
      title: incoming.project || ctx.title || "当前项目",
      workspace: incoming.workspace,
      savedAt: incoming.rounds.length ? incoming.rounds[incoming.rounds.length - 1].createdAt || "" : "",
      recoverable: incoming.rounds.length,
      unrecoverable: 0,
      invalidatedCount: 0,
      replacesDraft: false,
      boundaryNote: "仅幂等合并复验历史与调整记录，不会覆盖当前观察、截图或人工决定，也不能替代实时工作区检查。",
      parsed: incoming,
    };
  }

  if (type === "doneack-review/1") {
    const votes = ctx.validateReplyFn(payload);
    return {
      type,
      typeLabel: IMPORT_TYPE_LABELS[type],
      title: payload.title || ctx.title || "当前项目",
      workspace: workspace || "（独立模式无工作区标识）",
      savedAt: "",
      recoverable: Object.keys(votes).length,
      unrecoverable: 0,
      invalidatedCount: 0,
      replacesDraft: true,
      boundaryNote: "回执只会更新本版本的验收说明和决定，保留现有观察记录与截图；不会导入或绕过复验历史。",
      parsed: votes,
    };
  }

  // doneack-draft/1
  const draft = ctx.restoreDraftFn(payload.draft);
  return {
    type,
    typeLabel: IMPORT_TYPE_LABELS[type],
    title: draft.title,
    workspace: "独立人工验收（无仓库绑定）",
    savedAt: "",
    recoverable: draft.criteria.length,
    unrecoverable: 0,
    invalidatedCount: 0,
    replacesDraft: true,
    boundaryNote: "将载入独立人工验收草稿，不会影响 Git 报告，也不能作为已签收回执使用。",
    parsed: draft,
  };
}
