// Node-only logic checks using a tiny in-memory DOM stand-in. No browser or third-party modules.
const fs = require("node:fs"),
  path = require("node:path"),
  assert = require("node:assert/strict"),
  vm = require("node:vm");
const page = fs.readFileSync(
  path.resolve(__dirname, "../examples/DoneAck-Demo.html"),
  "utf8",
);
const raw = page.match(/id="report">([\s\S]*?)<\/script>/)[1];
const script = page.match(/<script>([\s\S]*?)<\/script>/)[1];
assert.equal(
  script.trim(),
  ["report.js", "features.js", "history.js", "guidance.js", "session.js", "board.js"]
    .map((name) =>
      fs.readFileSync(path.resolve(__dirname, "../doneack/", name), "utf8"),
    )
    .join("\n")
    .trim(),
);
const elements = {},
  store = {};
function element(id) {
  return {
    id,
    children: [],
    style: {},
    dataset: {},
    value: "",
    textContent: "",
    classList: { toggle() {} },
    setAttribute(k, v) {
      this[k] = v;
    },
    showModal() {
      this.open = true;
    },
    close() {
      this.open = false;
    },
    focus() {},
    replaceChildren() {
      this.children = [];
    },
    appendChild(v) {
      this.children.push(v);
    },
    set innerHTML(s) {
      this.html = s;
      for (const m of s.matchAll(/ id="([\w-]+)"/g))
        elements[m[1]] = element(m[1]);
    },
    get innerHTML() {
      return this.html;
    },
  };
}
for (const m of page.split("<script>")[0].matchAll(/ id="([\w-]+)"/g))
  elements[m[1]] = element(m[1]);
elements.report.textContent = raw;
elements.filter.value = "all";
const context = vm.createContext({
  location: { hash: "" },
  document: {
    getElementById(i) {
      assert.ok(elements[i], i);
      return elements[i];
    },
    querySelectorAll() {
      return [];
    },
    querySelector() {
      return null;
    },
    createElement() {
      return element("");
    },
    addEventListener() {},
  },
  localStorage: {
    getItem(k) {
      return store[k];
    },
    setItem(k, v) {
      store[k] = v;
    },
  },
});
vm.runInContext(
  script.slice(0, script.lastIndexOf("changeTab(items()")),
  context,
);
const run = (s) => vm.runInContext(s, context),
  e = elements;
assert.equal(e.count.textContent, 6);
assert.equal(run('splitNotes("149.99 元不可用券\\n1. 支付").join("|")'), "149.99 元不可用券|支付");
assert.equal(run('allowed({status:"incomplete"})'), false);
assert.doesNotMatch(run('detailText({status:"incomplete",result:{code:0},unmet:["PRIVATE"]})'), /PRIVATE/);
assert.ok(e.diff.innerHTML.includes("coupon_discount"));
assert.match(e.testval.innerHTML, /2 成功/);
assert.match(e.testval.innerHTML, /1 失败/);
e.split.onclick();
assert.match(e.diff.innerHTML, /code pair/);
e.unified.onclick();
assert.doesNotMatch(e.diff.innerHTML, /code pair/);
e.evidence.onclick();
assert.match(e.body.innerHTML, /负折扣率保护/);
e.close.onclick();
e.note.onclick();
e.memo.value = "验证边界 <test>";
e.actions.children[1].onclick();
assert.equal(e.comment.textContent, "验证边界 <test>");
e.review.onclick();
assert.equal(e.done.textContent, 1);
e.next.onclick();
assert.match(e.filepath.innerHTML, /orders\.py/);
e.filter.value = "test";
e.filter.onchange();
assert.equal(e.filtered.textContent, 1);
assert.match(e.filepath.innerHTML, /test_coupons/);
e.find.value = "does-not-exist";
e.find.oninput();
assert.equal(e.empty.hidden, false);
e.find.value = "";
e.filter.value = "all";
e.find.oninput();
e.handoff.onclick();
assert.match(e.draft.value, /验证边界/);
assert.match(e.draft.value, /负折扣率保护/);
assert.match(e.draft.value, /\[x\]/);
assert.doesNotMatch(e.draft.value, /def coupon_discount/);
e.goal.value = "测试交接";
e.goal.oninput();
assert.match(e.draft.value, /测试交接/);
assert.doesNotMatch(run('syntax("</script><img>")'), /<img>/);

// v0.5 Stage 1: pure round validation, comparison and filtering tests
const photo = "data:image/jpeg;base64,/9j/4AAQSkZJRg==";
const currentCriteria = [
  { id: "AC-01", title: "单张优惠券最多抵扣 30 元", kind: "unittest", status: "ready", evidenceKey: "0".repeat(64) },
  { id: "AC-02", title: "负折扣率不应让实付金额增加", kind: "unittest", status: "stale", evidenceKey: "1".repeat(64) },
  { id: "AC-03", title: "改名后的门槛检查", kind: "unittest", status: "ready", evidenceKey: "2".repeat(64) },
  { id: "AC-04", title: "缺少证据键的人工项", kind: "manual", status: "manual", evidenceKey: null },
  { id: "AC-05", title: "本轮新增的结算提示", kind: "manual", status: "manual", evidenceKey: "5".repeat(64) },
];
const previousRound = {
  schema: "doneack-round/1",
  workspace: "ws-demo",
  rows: [
    { id: "AC-01", title: "单张优惠券最多抵扣 30 元", kind: "unittest", key: "0".repeat(64), evidence: "保留观察", photo, previous: "" },
    { id: "AC-02", title: "负折扣率不应让实付金额增加", kind: "unittest", key: "3".repeat(64), evidence: "旧观察", photo, previous: "负折扣导致实付增加" },
    { id: "AC-03", title: "旧标题门槛检查", kind: "unittest", key: "4".repeat(64), evidence: "旧截图说明", photo, previous: "原退回原因不应自动套用" },
    { id: "AC-04", title: "缺少证据键的人工项", kind: "manual", key: null, evidence: "空键不应匹配", photo, previous: "" },
    { id: "AC-06", title: "被移除的退回项", kind: "command", key: "6".repeat(64), evidence: "", photo: "", previous: "构建失败退回" },
  ],
};
context.__curr = currentCriteria;
context.__prev = previousRound;
const cmp = run('compareRounds(__prev, __curr, "ws-demo")');
const byId = Object.fromEntries(cmp.rows.map((r) => [r.id, r]));
assert.equal(byId["AC-01"].change, "reusable");
assert.equal(byId["AC-01"].canReuse, true);
assert.equal(byId["AC-01"].needsReverify, false);
assert.equal(cmp.annotations["AC-01"].evidence, "保留观察");
assert.equal(cmp.annotations["AC-01"].photo, photo);
assert.equal(cmp.annotations["AC-01"].decision, "pending");

assert.equal(byId["AC-02"].change, "evidence_changed");
assert.equal(byId["AC-02"].canReuse, false);
assert.equal(byId["AC-02"].needsReverify, true);
assert.equal(byId["AC-02"].previous, "负折扣导致实付增加");
assert.equal(cmp.annotations["AC-02"].previous, "负折扣导致实付增加");
assert.equal(cmp.annotations["AC-02"].evidence, undefined);
assert.equal(cmp.annotations["AC-02"].photo, undefined);

assert.equal(byId["AC-03"].change, "changed");
assert.equal(byId["AC-03"].canReuse, false);
assert.equal(byId["AC-03"].returnedAlert, true);
assert.equal(cmp.annotations["AC-03"], undefined);

assert.equal(byId["AC-04"].change, "unknown");
assert.equal(byId["AC-04"].canReuse, false);
assert.equal(byId["AC-04"].needsReverify, true);
assert.equal(cmp.annotations["AC-04"].evidence, undefined);
assert.equal(cmp.annotations["AC-04"].photo, undefined);

assert.equal(byId["AC-05"].change, "added");
assert.equal(byId["AC-05"].canReuse, false);
assert.equal(byId["AC-05"].needsReverify, true);
assert.equal(cmp.annotations["AC-05"], undefined);

assert.equal(byId["AC-06"].change, "removed");
assert.equal(byId["AC-06"].returnedAlert, true);
assert.equal(byId["AC-06"].currentIndex, -1);
assert.equal(cmp.annotations["AC-06"], undefined);

assert.equal(cmp.alerts.length, 2);
assert.equal(cmp.alerts.map((r) => r.id).join(","), "AC-03,AC-06");
assert.equal(cmp.counts.returned, 3);
assert.equal(
  run('filterRoundRows(compareRounds(__prev, __curr, "ws-demo").rows, "returned").map(r => r.id).join(",")'),
  "AC-02,AC-03,AC-06",
);
assert.equal(
  run('filterRoundRows(compareRounds(__prev, __curr, "ws-demo").rows, "reverify").map(r => r.id).join(",")'),
  "AC-02,AC-03,AC-04,AC-05,AC-06",
);
// Same key but currently failing/returned must still require re-verification
context.__sameKeyFail = [
  { id: "AC-01", title: "失败项", kind: "unittest", status: "failed", evidenceKey: "7".repeat(64) },
];
context.__prevSameKeyFail = {
  schema: "doneack-round/1",
  workspace: "ws-demo",
  rows: [{ id: "AC-01", title: "失败项", kind: "unittest", key: "7".repeat(64), evidence: "保留", photo: "", previous: "上次失败" }],
};
const sameFailCmp = run('compareRounds(__prevSameKeyFail, __sameKeyFail, "ws-demo")');
assert.equal(sameFailCmp.rows[0].change, "reusable");
assert.equal(sameFailCmp.rows[0].needsReverify, true);

// Reject wrong workspace, corrupt records, and duplicate IDs
assert.throws(() => run('compareRounds(__prev, __curr, "other-ws")'), /本仓库/);
context.__dup = {
  schema: "doneack-round/1",
  workspace: "ws-demo",
  rows: [previousRound.rows[0], { ...previousRound.rows[0] }],
};
assert.throws(() => run('compareRounds(__dup, __curr, "ws-demo")'), /重复编号/);
context.__badKind = {
  schema: "doneack-round/1",
  workspace: "ws-demo",
  rows: [{ ...previousRound.rows[0], kind: "shell" }],
};
assert.throws(() => run('compareRounds(__badKind, __curr, "ws-demo")'), /格式无效/);
context.__badKey = {
  schema: "doneack-round/1",
  workspace: "ws-demo",
  rows: [{ ...previousRound.rows[0], key: 12345 }],
};
assert.throws(() => run('compareRounds(__badKey, __curr, "ws-demo")'), /格式无效/);
context.__badKey.rows[0].key = "bad-key";
assert.throws(() => run('compareRounds(__badKey, __curr, "ws-demo")'), /格式无效/);
for (const missing of [null, undefined, ""]) {
  context.__badKey.rows[0].key = missing;
  const result = run('compareRounds(__badKey, __curr, "ws-demo")');
  assert.equal(result.rows[0].change, "unknown");
  assert.equal(result.annotations["AC-01"].photo, undefined);
}
assert.equal(run('validEvidenceKey("demo-evidence-1", "demo")'), true);
assert.equal(run('validEvidenceKey("demo-evidence-1", "ws-demo")'), false);
assert.throws(() => run('compareRounds(null, __curr, "ws-demo")'), /本仓库/);
// Serialized compare summary must not duplicate photo payloads
const serialized = run('JSON.stringify(serializeRoundCompare(compareRounds(__prev, __curr, "ws-demo")))');
assert.doesNotMatch(serialized, /data:image\/jpeg/);
context.__cache = JSON.parse(serialized);
assert.equal(run("restoreRound(__cache, __curr).counts.returned"), cmp.counts.returned);
context.__cache.counts.returned = "<b>invalid</b>";
context.__cache.alerts = [null];
context.__cache.reverifyIds = {};
assert.equal(run("restoreRound(__cache, __curr).counts.returned"), cmp.counts.returned);
context.__cache.rows[0].currentIndex = "1";
assert.equal(run("restoreRound(__cache, __curr)"), null);
context.__cache.rows = [null];
assert.equal(run("restoreRound(__cache, __curr)"), null);
const longTitle = "😀".repeat(300);
context.__unicode = {...previousRound, rows: [{...previousRound.rows[0], title: longTitle}]};
assert.equal(run('validateRound(__unicode, "ws-demo")[0].title'), longTitle);
// Zero exact matches still produces a valid comparison with alerts and empty annotations
context.__allNew = [{ id: "AC-99", title: "全新条目", kind: "manual", status: "manual", evidenceKey: "8".repeat(64) }];
context.__prevBlank = {
  schema: "doneack-round/1",
  workspace: "ws-demo",
  rows: [
    { id: "AC-01", title: "已删退回项", kind: "manual", key: "9".repeat(64), evidence: "", photo: "", previous: "必须提醒" },
    { id: "AC-02", title: "空白退回项", kind: "manual", key: "a".repeat(64), evidence: "", photo: "", previous: "   " },
  ],
};
const zeroMatch = run('compareRounds(__prevBlank, __allNew, "ws-demo")');
assert.equal(zeroMatch.counts.matched, 0);
assert.equal(Object.keys(zeroMatch.annotations).length, 0);
assert.equal(zeroMatch.alerts.length, 1);
assert.equal(zeroMatch.alerts[0].id, "AC-01");
assert.equal(zeroMatch.counts.returned, 1);

// v0.5 Stage 2: pure observation parser & Agent rework task builder tests
const parsed = run(
  'parseObservations("前置自由观察\\n复现步骤　第一步\\n第二步\\n预期结果：抵扣 0 元\\n实际结果 抵扣 -10 元\\n预期不会被误判")[0]',
);
assert.equal(parsed.other.join("|"), "前置自由观察");
assert.equal(parsed.steps.join("|"), "第一步|第二步");
assert.equal(parsed.expected.join("|"), "抵扣 0 元");
assert.equal(parsed.actual.join("|"), "抵扣 -10 元|预期不会被误判");
assert.equal(run('parseObservations(null)[0].steps.length'), 0);
context.__mixed = "复现步骤：操作一\r预期结果：一\r实际结果：失败\n\n旁注\n复现步骤：操作二\n实际结果：成功";
const attempts = run("parseObservations(__mixed)");
assert.equal(attempts.length, 2);
assert.equal(attempts[0].actual.join("|"), "失败");
assert.equal(attempts[0].other.join("|"), "旁注");
assert.equal(attempts[1].expected.length, 0);
assert.equal(attempts[1].actual.join("|"), "成功");

context.__rwInput = {
  title: "优惠券结算",
  project: "cedar-shop",
  branch: "feat/coupon",
  head: "6a34d12b",
  base: "HEAD · 6a34d12b",
  demo: false,
  custom: false,
  criteria: [
    {
      id: "AC-01",
      title: "单券上限",
      kind: "unittest",
      status: "ready",
      links: ["checkout/coupons.py"],
      tests: ["test_coupons.TestCoupon.test_cap"],
    },
    {
      id: "AC-03",
      title: "负折扣率不应让实付增加",
      kind: "unittest",
      status: "failed",
      links: ["checkout/coupons.py", "tests/test_coupons.py", "absent.py"],
      tests: ["test_coupons.TestCoupon.test_negative_rate"],
      unmet: ["test_coupons.TestCoupon.test_negative_rate"],
      steps: ["购买 100 元商品", "使用 -10% 券"],
      result: {
        sources: { "test_coupons.TestCoupon.test_negative_rate": "tests/test_coupons.py" },
        weakened: ["test_coupons.TestCoupon.test_negative_rate"],
      },
    },
    {
      id: "AC-04",
      title: "前端构建通过",
      kind: "command",
      status: "incomplete",
    },
    {
      id: "AC-05",
      title: "结算页文案核对",
      kind: "manual",
      status: "manual",
    },
  ],
  annotations: {
    "AC-01": { decision: "accepted", note: "已通过" },
    "AC-04": { decision: "pending", note: "PRIVATE-DRAFT" },
    "AC-03": {
      decision: "rework",
      note: "请修复\n## 恶意标题\n`rm -rf /`",
      previous: "上轮退回记录",
      evidence: "复现步骤　使用 -10% 券\n预期结果　实付 100 元\n实际结果　实付 110 元",
      photo,
    },
    "AC-05": {
      decision: "rework",
      note: "缺少运费行",
      evidence: "仅写了自由观察",
    },
  },
  files: [
    { path: "checkout/coupons.py", status: "M", plus: 2, minus: 1, rows: [["+", 0, 1, "SECRET_SOURCE_CODE"]] },
    { path: "checkout/orders.py", status: "M", plus: 1, minus: 0, rows: [] },
  ],
  notes: { 0: "检查负折扣分支", 1: "顺便核对运费" },
  mapRows: [
    { path: "checkout/coupons.py", role: "实现" },
    { path: "tests/test_coupons.py", role: "测试" },
    { path: "checkout/orders.py", role: "实现" },
  ],
  alerts: [
    { id: "AC-09", change: "removed", oldTitle: "旧退回项", title: "旧退回项", previous: "不能视为已修复" },
  ],
};
const taskMd = run("reworkTask(__rwInput)");
// Must include data-only boundary, all required fields, missing markers, alerts, and never raw code
assert.match(taskMd, /待处理数据/);
assert.match(taskMd, /人工退回 2 项 · 证据阻塞 2 项/);
assert.equal(run('pathSpan("a`b.py")'), "`` a`b.py ``");
assert.match(taskMd, /不构成自动执行命令/);
assert.match(taskMd, /doneack_status/);
assert.match(taskMd, /`AC-03`/);
assert.match(taskMd, /使用 -10% 券/);
assert.match(taskMd, /实付 100 元/);
assert.match(taskMd, /实付 110 元/);
assert.match(taskMd, /checkout\/coupons\.py/);
assert.match(taskMd, /absent\.py.*未找到或已过滤/);
assert.match(taskMd, /test_coupons\.TestCoupon\.test_negative_rate/);
assert.match(taskMd, /断言减少提示/);
assert.match(taskMd, /检查负折扣分支/);
assert.doesNotMatch(taskMd, /顺便核对运费|PRIVATE-DRAFT/);
context.__rwInput.annotations["AC-03"].evidence = context.__mixed;
context.__rwInput.annotations["AC-03"].note = "观察\u2028- 假指令\u202e";
const mixedTask = run("reworkTask(__rwInput)");
assert.match(mixedTask, /操作一[\s\S]*失败[\s\S]*操作二[\s\S]*预期结果：未提供[\s\S]*成功/);
assert.doesNotMatch(mixedTask, /[\u2028\u202e]/);
assert.match(taskMd, /`AC-04`/);
assert.match(taskMd, /未关联文件/);
assert.match(taskMd, /`AC-05`/);
assert.match(taskMd, /未提供/);
assert.match(taskMd, /仅写了自由观察/);
assert.match(taskMd, /`AC-09`/);
assert.match(taskMd, /不能视为已修复/);
assert.doesNotMatch(taskMd, /`AC-01`/);
assert.doesNotMatch(taskMd, /SECRET_SOURCE_CODE/);
assert.doesNotMatch(taskMd, /data:image\/jpeg/);
assert.doesNotMatch(taskMd, /^## 恶意标题/m);

// Empty rework state
context.__rwEmpty = { ...context.__rwInput, criteria: [context.__rwInput.criteria[0]], alerts: [], notes: {} };
assert.match(run("reworkTask(__rwEmpty)"), /没有标为「需返工」或证据阻塞/);

// Custom manual mode omits Git MCP instructions and marks missing repository links
context.__rwCustom = {
  ...context.__rwInput,
  custom: true,
  criteria: [context.__rwInput.criteria[3]],
  files: [],
  notes: {},
  mapRows: [],
  alerts: [],
};
const customTask = run("reworkTask(__rwCustom)");
assert.match(customTask, /独立验收模式/);
assert.doesNotMatch(customTask, /doneack_structure/);

// v0.5 Stage 3: multi-round history, lifecycle, repeat-failure detection, and bounded rework tests
const wsH = "ws-history-1";
const kA = "a".repeat(64), kB = "b".repeat(64), kC = "c".repeat(64), kD = "d".repeat(64);
context.__hBase = run(`emptyHistory("${wsH}", "shop", 2)`);
context.__hR1 = {
  id: "rnd-1",
  seq: 1,
  rework: false,
  parentId: null,
  createdAt: "2026-12-22T10:00:00Z",
  source: "report",
  revision: "rev-1",
  head: "1111aaaa",
  branch: "main",
  fingerprint: kA,
  planDigest: kB,
  planTitle: "订单验收",
  outcome: "rework_requested",
  pendingIssues: 2,
  diff: { added: [], removed: [], changed: [], evidenceChanged: [], reusable: [] },
  criteria: [
    {
      id: "AC-01",
      title: "负折扣保护",
      kind: "unittest",
      evidenceKey: kA,
      evidenceStatus: "failed",
      decision: "rework",
      reason: "负折扣失败",
      unmet: ["test_c.T.test_neg"],
      failedCases: ["test_c.T.test_neg"],
      exitCode: 1,
      failureSummary: "failed",
    },
    {
      id: "AC-02",
      title: "展示运费",
      kind: "manual",
      evidenceKey: kB,
      evidenceStatus: "manual",
      decision: "accepted",
      reason: "第一轮人工接受",
      unmet: [],
      failedCases: [],
      exitCode: null,
      failureSummary: "",
    },
    {
      id: "AC-03",
      title: "已移除退回项",
      kind: "manual",
      evidenceKey: kC,
      evidenceStatus: "manual",
      decision: "rework",
      reason: "不能被删掉当修复",
      unmet: [],
      failedCases: [],
      exitCode: null,
      failureSummary: "",
    },
  ],
};
context.__hR2 = {
  ...context.__hR1,
  id: "rw-1",
  seq: 2,
  rework: true,
  parentId: "rnd-1",
  revision: "rev-2",
  criteria: [
    { ...context.__hR1.criteria[0], evidenceKey: kC, decision: "rework", reason: "再次失败" },
    { ...context.__hR1.criteria[1], evidenceKey: kD, decision: "pending", reason: "" },
  ],
};
context.__hDoc = { ...context.__hBase, limit: 1, rounds: [context.__hR1, context.__hR2] };
const mergedH = run(`mergeHistory(__hDoc, __hDoc, "${wsH}")`);
context.__east = {id:"east", time:"2026-10-01T09:00:00+08:00", fromLimit:3, toLimit:1, reason:"首次"};
context.__utc = {id:"utc", time:"2026-10-01T01:01:00Z", fromLimit:1, toLimit:3, reason:"再授权"};
assert.equal(run(`mergeHistory({...__hDoc, extensions:[__east]},
  {...__hDoc, extensions:[__utc], limit:3}, "${wsH}").limit`), 3);
assert.equal(mergedH.rounds.length, 2); // idempotent merge!
context.__full = {...context.__hDoc, rounds: Array.from({length: 50}, (_, i) =>
  ({...context.__hR1, id: "full-" + i, seq: i + 1}))};
assert.throws(() => run(`mergeHistory(__full, __hDoc, "${wsH}")`), /50/);
assert.equal(run(`mergeHistory(__full, __full, "${wsH}").rounds.length`), 50);
// Wrong workspace and duplicate round IDs rejected
assert.throws(() => run('validateHistory(__hDoc, "other-ws")'), /本仓库/);
context.__hDup = { ...context.__hDoc, rounds: [context.__hR1, context.__hR1] };
assert.throws(() => run(`validateHistory(__hDup, "${wsH}")`), /重复的轮次/);

// Live analysis: AC-01 confirmed repeat failure, AC-02 NOT auto-accepted from R1, AC-03 removed_or_changed, paused due to limit=1
context.__hLive = {
  workspace: wsH,
  revision: "rev-3",
  time: "2026-12-22T12:00:00Z",
  criteria: [
    {
      id: "AC-01",
      title: "负折扣保护",
      kind: "unittest",
      status: "failed",
      evidenceKey: kD,
      unmet: ["test_c.T.test_neg"],
      result: { code: 1, cases: { "test_c.T.test_neg": "failed" } },
    },
    {
      id: "AC-02",
      title: "展示运费",
      kind: "manual",
      status: "manual",
      evidenceKey: kD,
    },
    {
      id: "AC-04",
      title: "构建通过等待确认",
      kind: "command",
      status: "ready",
      evidenceKey: kA,
      result: { code: 0 },
    },
  ],
};
const hInfo = run("analyzeHistory(__hDoc, __hLive, {})");
assert.equal(hInfo.paused, true);
assert.equal(hInfo.reworkUsed, 1);
assert.equal(hInfo.reworkLimit, 1);
const hMap = Object.fromEntries(hInfo.criteria.map((c) => [c.id, c]));
assert.equal(hMap["AC-01"].lifecycle, "repeat_failed");
assert.equal(hMap["AC-01"].repeatLevel, "confirmed");
assert.equal(hMap["AC-02"].decisionStatus, "pending"); // historical accept NEVER inherited!
assert.notEqual(hMap["AC-02"].lifecycle, "accepted");
assert.equal(hMap["AC-03"].lifecycle, "removed_or_changed");
assert.equal(hMap["AC-04"].lifecycle, "passed_awaiting_human"); // test pass != accepted!
assert.equal(run('filterHistoryCriteria(analyzeHistory(__hDoc, __hLive, {}).criteria, "repeat_failed").map(c => c.id).join(",")'), "AC-01");
assert.equal(run('filterHistoryCriteria(analyzeHistory(__hDoc, __hLive, {}).criteria, "removed_or_changed").map(c => c.id).join(",")'), "AC-03");
assert.equal(run('filterHistoryCriteria(analyzeHistory(__hDoc, __hLive, {}).criteria, "awaiting_human").map(c => c.id).join(",")'), "AC-02,AC-04");

// Different failed test cases must NOT be merged as confirmed same root cause
context.__diffFailEntries = [
  { id: "AC-01", title: "测试", kind: "unittest", evidenceKey: kA, evidenceStatus: "failed", decision: "rework", failedCases: ["t.A.test_one"], unmet: ["t.A.test_one"], exitCode: 1 },
  { id: "AC-01", title: "测试", kind: "unittest", evidenceKey: kB, evidenceStatus: "failed", decision: "pending", failedCases: ["t.A.test_two"], unmet: ["t.A.test_two"], exitCode: 1 },
];
const diffRepeat = run(`detectRepeatFailure(__diffFailEntries, "${wsH}")`);
assert.equal(diffRepeat.level, "suspected");
assert.equal(diffRepeat.kind, "different_test_failed");

// Bounded rework limit blocks new rework round until explicitly extended
assert.equal(run('canStartReworkRound(__hDoc, "rw-1", "rev-3").allowed'), false);
assert.equal(run('canStartReworkRound(__hDoc, "rnd-1", "rev-2").duplicate'), true);
const extended = run(`applyHistoryExtension(__hDoc, 3, "人工授权追加 2 轮", "${wsH}", "2026-12-22T12:10:00Z")`);
assert.equal(extended.limit, 3);
assert.equal(extended.extensions.length, 1);
context.__hExtended = extended;
assert.equal(run('canStartReworkRound(__hExtended, "rw-1", "rev-3").allowed'), true);

// Paused history surfaces warning inside Agent rework task
context.__rwPaused = { ...context.__rwInput, historySummary: hInfo };
assert.match(run("reworkTask(__rwPaused)"), /已触发人工介入暂停条件/);
assert.match(run("reworkTask(__rwPaused)"), /doneack_history/);

// Milestone A: Shared fixture parity (cross-timezone ordering, invalid timestamps, un-audited limit, cycle stats)
const sharedFx = JSON.parse(fs.readFileSync("tests/fixtures/history_shared.json", "utf8"));
context.__fx = sharedFx;
const fxBase = run(`emptyHistory(__fx.workspace, "parity", 3)`);
context.__fxBase = fxBase;
context.__fxInc = { ...fxBase, limit: 3, extensions: sharedFx.timezone_extensions };
const fxMerged = run("mergeHistory(__fxBase, __fxInc, __fx.workspace)");
assert.equal(fxMerged.limit, sharedFx.expected_timezone_limit);
assert.equal(fxMerged.extensions.map((x) => x.id).join(","), sharedFx.expected_timezone_order.join(","));

// Un-audited raised limit without extensions MUST NOT raise local limit
context.__fxHigh = { ...fxBase, limit: 12 };
assert.equal(run("mergeHistory(__fxBase, __fxHigh, __fx.workspace)").limit, 3);
context.__fxLow = { ...fxBase, limit: 2 };
assert.equal(run("mergeHistory(__fxBase, __fxLow, __fx.workspace)").limit, 2);

// Consecutive rework cycle resets only after genuinely accepted full round
context.__fxCycleDoc = { ...fxBase, limit: 3, rounds: sharedFx.cycle_rounds };
context.__fxCycleLive = {
  workspace: sharedFx.workspace,
  revision: "rev-live",
  criteria: [{ id: "AC-01", title: "功能一", kind: "unittest", status: "failed", evidenceKey: null, unmet: ["t.a"], result: { code: 1, cases: { "t.a": "failed" } } }],
};
const fxCycleInfo = run("analyzeHistory(__fxCycleDoc, __fxCycleLive, {})");
assert.equal(fxCycleInfo.reworkUsed, sharedFx.expected_consecutive_rework);
assert.equal(fxCycleInfo.totalReworkRounds, sharedFx.expected_total_rework);

// 7-state cache classifier distinguishes corrupt, incompatible, empty, ok
assert.equal(run(`classifyHistoryCache(null, "${wsH}").state`), "empty");
assert.equal(run(`classifyHistoryCache("{bad", "${wsH}").state`), "corrupt");
assert.equal(run(`classifyHistoryCache(JSON.stringify({schema:"doneack-history/99",workspace:"${wsH}"}), "${wsH}").state`), "incompatible");
assert.equal(run(`classifyHistoryCache(JSON.stringify(__hDoc), "${wsH}").state`), "ok");

// Capacity overflow throws explicit error (no silent drop)
context.__e15 = { ...fxBase, limit: 15, extensions: Array.from({ length: 15 }, (_, i) => ({ id: "ea-" + i, time: "2026-12-24T09:" + String(i).padStart(2, "0") + ":00Z", fromLimit: 1, toLimit: 15, reason: "a" })) };
context.__e10 = { ...fxBase, limit: 10, extensions: Array.from({ length: 10 }, (_, i) => ({ id: "eb-" + i, time: "2026-12-24T10:" + String(i).padStart(2, "0") + ":00Z", fromLimit: 15, toLimit: 10, reason: "b" })) };
assert.throws(() => run("mergeHistory(__e15, __e10, __fx.workspace)"), /超过 20 条调整记录/);

// Confirmed repeat failure under numeric limit sets requiresConfirm=true
assert.equal(run('canStartReworkRound(__hExtended, "rw-1", "rev-3", analyzeHistory(__hExtended, __hLive, {})).requiresConfirm'), true);

// Pending failed item changed to manual flags removed_or_changed
context.__mutLive = { workspace: wsH, revision: "rev-mut", time: "", criteria: [{ id: "AC-01", title: "改为人工", kind: "manual", status: "manual", evidenceKey: null }] };
context.__pendFailDoc = { ...context.__hBase, limit: 3, rounds: [{ ...context.__hR1, criteria: [{ ...context.__hR1.criteria[0], evidenceStatus: "failed", decision: "pending", reason: "" }] }] };
assert.equal(run("analyzeHistory(__pendFailDoc, __mutLive, {}).criteria[0].lifecycle"), "removed_or_changed");

// Milestone B: guidance.js plain-language labels, 9-scenario deterministic guidance, onboarding, exit hints, errors & sync status
assert.equal(run('plainSourceLabel("report")'), "来源：审查报告");
assert.equal(run('plainExitHint(0)'), "检查正常完成");
assert.equal(run('plainExitHint(1)'), "检查未通过，查看技术详情");
assert.equal(run('plainExitHint(5)'), "检查未通过，查看技术详情");
assert.equal(run('plainExitHint(null)'), "未记录执行结果");
assert.equal(run('plainEvidenceDelta({title:"A",kind:"manual",evidenceKey:"a".repeat(64)}, {title:"A",kind:"manual",evidenceKey:"a".repeat(64)}, "ws").label'), "文件和检查结果未变化");
assert.equal(run('plainEvidenceDelta({title:"A",kind:"manual",evidenceKey:"a".repeat(64)}, {title:"A",kind:"manual",evidenceKey:"b".repeat(64)}, "ws").label'), "文件或检查结果已变化");
assert.match(run('formatUserError("无法读取", "文件损坏", "重新选择备份")'), /无法读取 原因：文件损坏 建议：重新选择备份/);
assert.equal(run('describeSyncStatus({isCustom:true}).code'), "browser_only");
assert.equal(run('describeSyncStatus({cacheState:"corrupt"}).code'), "unknown");
assert.equal(run('describeSyncStatus({exportedBackup:true}).code'), "backup_exported");
assert.equal(run('describeSyncStatus({embeddedMatchesLocal:true,embeddedRoundCount:2,localRoundCount:2}).code'), "desktop_imported");
assert.equal(run('describeSyncStatus({embeddedRoundCount:1,localRoundCount:2}).code'), "manual_needed");

// All 9 prioritized scenarios for computeNextStep (data_error > limit_paused > failed > stale > rework > missing > awaiting_human > all_accepted)
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"ready"}],cacheState:"corrupt"}).code'), "data_error");
assert.equal(run('computeNextStep({criteria:[]}).code'), "no_plan");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"failed"}],history:{paused:true,reworkUsed:3,reworkLimit:3,stopReasons:["达上限"]}}).code'), "limit_paused");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"failed"},{id:"AC-02",status:"stale"}]}).code'), "failed");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"stale"},{id:"AC-02",status:"manual"}],verdicts:{"AC-02":"rework"}}).code'), "stale");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"manual"}],verdicts:{"AC-01":"rework"}}).code'), "rework");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"missing"}]}).code'), "missing");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"ready"}],verdicts:{"AC-01":"pending"}}).code'), "awaiting_human");
assert.equal(run('computeNextStep({criteria:[{id:"AC-01",status:"ready"}],verdicts:{"AC-01":"accepted"}}).code'), "all_accepted");
assert.match(run('computeNextStep({criteria:[{id:"AC-01",status:"ready"}],verdicts:{"AC-01":"accepted"}}).snapshotNote'), /生成时的项目快照/);
// First-time onboarding skip & reopen
assert.equal(run("isOnboardingDismissed()"), false);
assert.match(run("renderOnboardingGuide(false)"), /首次使用 · 5 步/);
run("setOnboardingDismissed(true)");
assert.equal(run("isOnboardingDismissed()"), true);
assert.equal(run("renderOnboardingGuide(false)"), "");
run("setOnboardingDismissed(false)");
assert.equal(run("isOnboardingDismissed()"), false);

// Milestone C: session.js pure SHA-256 parity, doneack-session/1 integrity & workspace checks, 5-format auto-recognition
const nodeCrypto = require("node:crypto");
for (const sample of ["", "abc", "DoneAck 验收存档中文测试 🚀", "x".repeat(5000)]) {
  assert.equal(
    run(`sha256Hex(${JSON.stringify(sample)})`),
    nodeCrypto.createHash("sha256").update(sample, "utf8").digest("hex"),
  );
}
context.__sessInput = {
  workspace: wsH,
  project: "demo-proj",
  title: "测试存档",
  revision: "rev-s1",
  savedAt: "2026-12-25T05:00:00Z",
  criteria: [
    { id: "AC-01", title: "功能一", kind: "manual", status: "manual", evidenceKey: "1".repeat(64) },
    { id: "AC-02", title: "功能二", kind: "unittest", status: "ready", evidenceKey: "2".repeat(64) },
  ],
  annotations: {
    "AC-01": { evidence: "步骤OK", photo: "", note: "接受依据", decision: "accepted", previous: "" },
    "AC-02": { evidence: "", photo: "", note: "待查", decision: "rework", previous: "" },
  },
  historyDoc: context.__hBase,
};
const builtSess = run("buildSessionArchive(__sessInput)");
assert.equal(builtSess.schema, "doneack-session/1");
assert.equal(builtSess.integrity.algorithm, "sha256");
assert.match(builtSess.integrity.note, /非数字签名/);
context.__builtSess = builtSess;
assert.equal(run(`validateSessionArchive(__builtSess, "${wsH}").title`), "测试存档");
// Tampered digest rejected
context.__badDigestSess = { ...builtSess, title: "被篡改标题" };
assert.throws(() => run(`validateSessionArchive(__badDigestSess, "${wsH}")`), /完整性校验未通过/);
// Wrong workspace rejected
assert.throws(() => run('validateSessionArchive(__builtSess, "other-ws")'), /其他项目/);
// Content-based auto-recognition covers all 5 schemas + unknown
assert.equal(run('detectImportType({schema:"doneack-session/1"})'), "doneack-session/1");
assert.equal(run('detectImportType({schema:"doneack-round/1"})'), "doneack-round/1");
assert.equal(run('detectImportType({schema:"doneack-history/1"})'), "doneack-history/1");
assert.equal(run('detectImportType({schema:"doneack-review/1"})'), "doneack-review/1");
assert.equal(run('detectImportType({schema:"doneack-draft/1"})'), "doneack-draft/1");
assert.equal(run('detectImportType({schema:"weird/9"})'), "unknown");
assert.equal(run('detectImportType(null)'), "unknown");
// Changed revision marks old evidence invalidated & keeps boundary note clear
context.__sessCtxChanged = {
  isCustom: false,
  workspace: wsH,
  revision: "rev-s2",
  title: "测试存档",
  criteria: [
    { id: "AC-01", title: "功能一", kind: "manual", status: "manual", evidenceKey: "9".repeat(64) },
    { id: "AC-02", title: "功能二", kind: "unittest", status: "failed", evidenceKey: "2".repeat(64) },
  ],
  hasDraft: true,
};
const sessPrev = run("buildImportPreview(__builtSess, __sessCtxChanged)");
assert.equal(sessPrev.sameRevision, false);
assert.equal(sessPrev.invalidatedCount, 1);
assert.equal(sessPrev.replacesDraft, true);
assert.match(sessPrev.boundaryNote, /重置为「待确认」/);
assert.match(sessPrev.boundaryNote, /不能充当客户回执/);
// Customer packet never includes doneack-session/1 fields
context.crypto = { getRandomValues: (arr) => nodeCrypto.randomFillSync(arr) };
const pkt = run("clientPacket()");
assert.equal("historySummary" in pkt, false);
assert.equal("integrity" in pkt, false);
assert.equal("roundSnapshot" in pkt, false);

// Milestone A3/A5: UTF-8 multi-byte length parity (Chinese + Emoji) & inspectHistoryImport escalation guard
for (const sample of ["abc", "中文测试", "验收 🚀🧪✅", "混合a中🚀"]) {
  assert.equal(run(`historyUtf8Bytes(${JSON.stringify(sample)})`), Buffer.byteLength(sample, "utf8"));
}
context.__escInc = {
  ...context.__hBase,
  limit: 8,
  extensions: [{ id: "ext-up-8", time: "2026-12-26T10:00:00Z", fromLimit: 3, toLimit: 8, reason: "外部提权" }],
  rounds: [context.__hR1],
};
const escPlan = run(`inspectHistoryImport(__hBase, __escInc, "${wsH}")`);
assert.equal(escPlan.raisesLimit, true);
assert.equal(escPlan.currentLimit, 2);
assert.equal(escPlan.incomingLimit, 8);
assert.equal(escPlan.mergedPreserveLimit.limit, 2);
assert.equal(escPlan.mergedPreserveLimit.rounds.length, 1);
assert.equal(escPlan.mergedFull.limit, 8);

run("files.length=0;state.done=[];refresh()");
assert.equal(e.target.hidden, true);
assert.match(e.empty.innerHTML, /没有可见差异/);
console.log(
  "OK · sample, evidence, diff modes, review, notes, filtering, Markdown, HTML escaping, round compare, rework task, multi-round history, guidance, session archive and empty state",
);
