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
  ["report.js", "features.js", "board.js"]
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

run("files.length=0;state.done=[];refresh()");
assert.equal(e.target.hidden, true);
assert.match(e.empty.innerHTML, /没有可见差异/);
console.log(
  "OK · sample, evidence, diff modes, review, notes, filtering, Markdown, HTML escaping, round compare and empty state",
);
