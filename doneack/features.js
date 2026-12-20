// Private report only. A plan describes intent. Only the board handles decisions.
const explanations = {
  failed: "本次检查失败。先查看失败记录，修复后用同一项重新验证。",
  missing: "还没有执行记录。请先运行这项检查，再生成报告。",
  incomplete: "本次执行成功，但证据不足。请展开检查记录核对命令或必需用例。",
  stale: "原有记录已不能证明当前版本。请重新检查。",
  ready: "本次检查通过了。请核对检查内容是否覆盖这里的预期，再决定是否接受。",
  manual: "需要你亲自操作，核对实际结果并记录所见。",
};
const fileNumbers = new Map(), incoming = new Map();
let featureGroups, currentItem, focusFile, architectureOpen = false;

function initFeatures() {
  const positions = new Map(data.criteria.map((r, i) => [r.id, i]));
  featureGroups = (data.features || data.criteria.map(r => ({name:r.title, ids:[r.id]})))
    .map(f => ({name:f.name, items:f.ids.map(id => positions.get(id))}));
  mapRows.forEach((row, i) => {
    fileNumbers.set(row.path, i);
    for (const ref of row.imports || []) {
      if (!incoming.has(ref.path)) incoming.set(ref.path, []);
      incoming.get(ref.path).push({path:row.path, line:ref.line});
    }
  });
  $("featureTab").onclick = () => openFeature(architectureOpen ? -1 : currentItem);
  $("architecture").onclick = () => openFeature(-1);
  $("featureMap").onclick = event => {
    const b = event.target.closest("button");
    if (!b) return;
    const d = b.dataset;
    if (d.scenario !== undefined) openFeature(Number(d.scenario));
    if (d.node !== undefined) {
      focusFile = Number(d.node);
      openFeature(-1);
    }
    if (d.structure !== undefined) openStructure(0, mapRows[Number(d.structure)].path);
    if (d.links !== undefined) openStructure(3 + Number(d.links));
    if (d.acceptance !== undefined) {
      index = Number(d.acceptance);
      view = "all";
      changeTab(true);
      renderBoard();
    }
    if (d.browse !== undefined) openStructure(0);
  };
}

function needsAttention(i) {
  const r = data.criteria[i];
  return !allowed(r) || verdict(r) === "rework";
}

function firstScenario(group) {
  return group.items.find(needsAttention) ?? group.items.find(i =>
    verdict(data.criteria[i]) !== "accepted") ?? group.items[0];
}

function openFeature(item) {
  if (custom || fileBusy) return;
  changeTab(false, false, true);
  architectureOpen = item === -1 || !featureGroups.length;
  if (!architectureOpen) currentItem = item ?? firstScenario(featureGroups[0]);
  $("architecture").setAttribute("aria-pressed", architectureOpen);
  $("featureList").innerHTML = featureGroups.map(f => {
    const count = f.items.filter(needsAttention).length;
    const active = !architectureOpen && f.items.includes(currentItem);
    return '<button data-scenario="' + firstScenario(f) + '" aria-pressed="' + active + '"><b>' +
      esc(f.name) + '</b><small>' + f.items.length + ' 个场景' +
      (count ? ' · <strong>' + count + ' 项需处理</strong>' : '') + '</small></button>';
  }).join("") || '<p>还没有清单。在工作台导入原始需求，填写功能名和预期步骤后重新生成。</p>';
  if (architectureOpen) drawArchitecture();
  else drawFeature(featureGroups.find(f => f.items.includes(currentItem)));
  for (const list of [$("featureList"), $("featureBody").querySelector(".scenarios")]) {
    const selected = list?.querySelector('[aria-pressed="true"]');
    if (selected) {
      const delta = selected.getBoundingClientRect().top - list.getBoundingClientRect().top;
      if (delta < 0 || delta + selected.offsetHeight > list.clientHeight) list.scrollTop += delta;
    }
  }
}

function featureSummary(group) {
  const rows = group.items.map(i => data.criteria[i]);
  const checked = rows.filter(r => r.status === "ready").length;
  const blocked = rows.filter(r => !allowed(r)).length;
  const manual = rows.length - checked - blocked;
  const accepted = rows.filter(r => verdict(r) === "accepted").length;
  return [
    checked && checked + " 项检查通过",
    blocked && blocked + " 项证据有问题",
    manual && manual + " 项靠人工检查",
    "已接受 " + accepted + " / " + rows.length,
  ].filter(Boolean).join(" · ");
}

// Show a concrete reason for each suggested connection. Only consider implementation files.
function relatedFeatures(group, row) {
  const reasons = new Map();
  function connect(path, reason) {
    if (mapPaths.get(path)?.role !== "实现" || mapPaths.get(path).deleted) return;
    for (const i of associations.get(path) || []) {
      const other = featureGroups.find(f => f.items.includes(i));
      if (other !== group && !reasons.has(other)) reasons.set(other, {i, reason});
    }
  }
  for (const path of row.links || []) {
    const file = mapPaths.get(path);
    if (file?.role !== "实现" || file.deleted) continue;
    connect(path, "共同关联 " + path);
    for (const ref of file.imports || []) connect(ref.path, path + " 引用 " + ref.path);
    for (const ref of incoming.get(path) || []) connect(ref.path, ref.path + " 引用 " + path);
  }
  if (!reasons.size) return "";
  return '<details class="related"><summary>可能相关的功能 · ' + reasons.size +
    '</summary><p>若改动这部分代码，建议同时核对下面的场景。</p>' +
    Array.from(reasons, ([f, {i, reason}]) =>
      '<button data-scenario="' + i + '"><b>' + esc(f.name) + ' →</b><small>' +
      esc(reason) + '</small></button>').join("") + '</details>';
}

function drawFeature(group) {
  const r = data.criteria[currentItem];
  const steps = r.steps || [];
  const linkedFiles = (r.links || []).map(path => {
    const row = mapPaths.get(path);
    if (!row || row.deleted) return '<span class="lost">' + esc(path) +
      (row ? " · 已删除" : " · 未找到或已过滤") + '</span>';
    const flags = row.findings?.length || 0;
    return '<button data-node="' + fileNumbers.get(path) + '"><small>' + esc(row.role) +
      '</small>' + esc(path) + (flags ? '<strong>' + flags + ' 条疑点</strong>' : '') + ' →</button>';
  }).join("");
  const decision = verdict(r);
  const note = decision === "accepted" ? "已人工接受。" :
    decision === "rework" ? "已退回，请先核对返工意见。" : "";
  $("featureBody").innerHTML =
    '<div class="featureHeading"><h2>' + esc(group.name) +
    '</h2><small>' + featureSummary(group) + '</small></div>' +
    '<div class="scenarios">' + group.items.map(i => {
      const item = data.criteria[i];
      return '<button data-scenario="' + i + '" aria-pressed="' + (i === currentItem) + '">' +
        '<small>' + esc(item.id) + '</small><span>' + esc(item.title) + '</span>' + badge(item) + '</button>';
    }).join("") + '</div>' +
    '<div class="scenarioDetail"><div class="featureHeading"><h3>预期流程</h3><small>来源 · ' +
    esc(r.source || "验收清单 " + r.id) + '（清单声明）</small></div>' +
    (steps.length ? '<ol class="flow' + (steps.length > 3 ? ' longFlow' : '') + '">' + steps.map((s,i) =>
      '<li><b>' + (i+1) + '</b>' + esc(s) + '</li>').join("") + '</ol>' :
      '<p>清单未提供具体步骤。请按原始需求核对「' + esc(r.title) + '」。</p>') +
    (r.how ? '<p class="how"><b>实现说明</b>　' + esc(r.how) + '</p>' : '') +
    '<div class="evidenceBox' + (needsAttention(currentItem) ? ' blocked' : '') +
    '"><b>' + esc(note || explanations[r.status]) + '</b>' +
    (note && !allowed(r) ? '<p>' + esc(explanations[r.status]) + '</p>' : '') +
    (r.kind === "manual" ? "" : '<details><summary>查看检查记录' +
      (r.kind === "unittest" ? '与测试用例' : '') + '</summary><p>' + esc(detailText(r)) +
      '</p>' + caseDetails(r) + '</details>') +
    '</div><div class="featureHeading"><h3>关联文件</h3>' +
    '<button class="linkBtn" data-links="' + currentItem + '">查看实现与变更 →</button></div>' +
    '<div class="featureFiles">' + (linkedFiles || '清单未关联文件，无法定位实现。') + '</div>' +
    relatedFeatures(group, r) +
    '<div class="featureActions"><small>文件关联和静态疑点仅供复查。流程未自动执行。</small>' +
    '<button class="primary" data-acceptance="' + currentItem + '">进入验收项 →</button></div></div>';
}

function drawArchitecture() {
  const rows = mapRows.filter(r => !r.deleted);
  const active = mapRows[focusFile] || rows.find(r => incoming.has(r.path)) ||
    rows.find(r => r.role === "实现") || rows[0];
  const body = $("featureBody");
  body.innerHTML = '<div class="featureHeading"><h2>项目架构</h2>' +
    '<button class="linkBtn" data-browse>浏览全部文件 →</button></div>';
  if (!active) {
    body.innerHTML += '<p>没有可展示的当前文件。请核对工作区和忽略规则。</p>';
    return;
  }
  focusFile = fileNumbers.get(active.path);
  const refs = (edges, before) => {
    if (!edges?.length) return '<p>未识别到本地引用</p>';
    return edges.slice(0, 24).map(ref =>
      '<button data-node="' + fileNumbers.get(ref.path) + '">' + esc(ref.path) +
      '<small>' + (before ? "该文件" : "中心文件") + ' L' + ref.line + '</small></button>').join("") +
      (edges.length > 24 ? '<small>仅展示前 24 个文件</small>' : '');
  };
  const related = associations.get(active.path) || [];
  const description = {
    "实现": "这里通常放实际处理业务或展示页面的代码。",
    "测试": "这里通常用来检查程序行为。文件存在并不能说明测试已运行。",
    "配置与数据": "这里可能保存运行设置或数据。需核实程序是否读取了它。",
    "文档": "这里通常记录使用说明或需求。请对照实际操作核实。",
    "其他": "仅凭文件名还无法确定它的用途。",
  }[active.role];
  const links = related.map(i => '<button data-scenario="' + i + '">' +
    esc(data.criteria[i].id + " · " + data.criteria[i].title) + '</button>').join("");
  body.innerHTML += '<p>箭头从引用方指向被引用的文件。点选任一文件，可继续查看上下游。</p>' +
    '<div class="filePicker"><input type="search" id="nodeQuery" placeholder="按路径查找文件" aria-label="按路径查找文件">' +
    '<select id="nodeSelect" aria-label="选择中心文件"></select></div>' +
    '<div class="importGraph"><div class="' + (incoming.has(active.path) ? "connected" : "") +
    '"><h3>哪些文件引用它</h3>' + refs(incoming.get(active.path), true) +
    '</div><div class="' + (active.imports?.length ? "connected" : "") +
    '"><h3>当前文件</h3><div class="focusNode"><small>' +
    esc(active.role) + '</small><b>' + esc(active.path) +
    '</b><button data-structure="' + focusFile + '">查看代码位置 →</button></div></div>' +
    '<div><h3>它引用哪些文件</h3>' + refs(active.imports, false) + '</div></div>' +
    '<p>' + esc(description) + ' 当前文件关联 ' + related.length + ' 个验收场景。</p>' +
    '<small>仅按可读的 Python 和 JS / TS 单行导入推测，可能误报或遗漏。箭头不表示运行顺序或测试覆盖。</small>' +
    '<h3>这个文件关联哪些功能？</h3><div class="featureFiles">' + (links || "没有清单关联。") + '</div>' +
    '<h3>项目由哪些文件组成？</h3><div class="roleChart"></div>';
  const counts = new Map();
  for (const row of rows) counts.set(row.role, (counts.get(row.role) || 0) + 1);
  body.querySelector(".roleChart").innerHTML = Array.from(counts, ([role, n]) =>
    '<div>' + esc(role) + '<progress max="' + rows.length + '" value="' + n +
    '"></progress><b>' + n + '</b></div>').join("");
  const select = $("nodeSelect");
  function filterFiles() {
    const q = $("nodeQuery").value.trim().toLowerCase();
    const matches = rows.filter(r => r.path.toLowerCase().includes(q));
    const shown = matches.slice(0, 100);
    if (!q && !shown.includes(active)) shown.unshift(active);
    select.innerHTML = '<option value="" disabled>' + (matches.length > 100 ?
      "仅列前 100 项，请缩小范围" : matches.length ? "选择文件" : "没有匹配项") + '</option>' +
      shown.map(r => '<option value="' + fileNumbers.get(r.path) + '">' + esc(r.path) + '</option>').join("");
    select.value = shown.includes(active) ? String(focusFile) : "";
  }
  $("nodeQuery").oninput = filterFiles;
  select.onchange = () => {
    focusFile = Number(select.value);
    drawArchitecture();
  };
  filterFiles();
}
