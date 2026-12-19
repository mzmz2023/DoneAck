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
run("files.length=0;state.done=[];refresh()");
assert.equal(e.target.hidden, true);
assert.match(e.empty.innerHTML, /没有可见差异/);
console.log(
  "OK · sample, evidence, diff modes, review, notes, filtering, Markdown, HTML escaping and empty state",
);
