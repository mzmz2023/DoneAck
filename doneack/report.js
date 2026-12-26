"use strict";
const $ = (id) => document.getElementById(id);
const data = JSON.parse($("report").textContent),
  files = data.files;
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const paths = {
  folder:
    "M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18",
  branch:
    "M6 3v12m0 0a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM18 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM18 9q0 9-9 9",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v2",
  help: "M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20ZM9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 3v.2",
  send: "M14 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-6M10 14 21 3m-7 0h7v7",
  commit: "M2 12h5m10 0h5m-5 0a5 5 0 1 0-10 0 5 5 0 0 0 10 0",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20ZM12 6v6l4 2",
  files: "M8 3h9l4 4v10H8zM16 3v5h5M4 7H3v14h13v-1",
  code: "M7 6l-5 6 5 6m10-12 5 6-5 6M14 4l-4 16",
  flask: "M9 3h6m-5 0v7L4 20q-.5 1 1 1h14q1.5 0 1-1l-6-10V3M8 14h8",
  right: "m9 6 6 6-6 6",
  up: "m6 15 6-6 6 6",
  down: "m6 9 6 6 6-6",
  checkCircle: "M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20ZM7 12l3 3 7-7",
  fail: "M12 22a10 10 0 1 0 0-20 10 10 0 1 0 0 20ZM8.5 8.5l7 7m0-7-7 7",
  search: "M10 18a8 8 0 1 0 0-16 8 8 0 1 0 0 16Zm6-2 5 5",
  copy: "M8 8h13v13H8zM4 16H3V3h13v1",
  note: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2Zm3 5h8m-8 4h5",
  check: "m5 12 5 5L20 7",
  unified: "M3 4h18v16H3zM3 12h18",
  split: "M3 4h18v16H3ZM12 4v16",
  x: "M6 6l12 12M6 18 18 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
};
const icon = (k) =>
  '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
  paths[k] +
  '"/></svg>';
document
  .querySelectorAll("[data-i]")
  .forEach((n) => (n.innerHTML = icon(n.dataset.i)));
const text = (id, value) => ($(id).textContent = value);
const key = "doneack.review." + data.id + "." + data.revision;
let state = {
    done: [],
    notes: {},
    mode: "unified",
    goal: "",
    next: "",
    annotations: {},
    extra: [],
    draftTitle: "",
  },
  selected = 0,
  visible = [],
  timer;
try {
  const saved = JSON.parse(localStorage.getItem(key));
  if (saved && Array.isArray(saved.done) && saved.notes)
    Object.assign(state, saved);
} catch {}
const save = () => {
  try {
    localStorage.setItem(key, JSON.stringify(state));
  } catch {
    text("saveState", "浏览器存储已满或不可用，请在关闭前导出验收页。");
    toast("本次更改仅在当前页面有效，请及时导出。");
  }
};
function toast(msg) {
  text("toast", msg);
  $("toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").hidden = true), 2200);
}
const checked = (i) => state.done.includes(i);
const stats = (f) =>
  '<span class="nums"><span class="plus">+' +
  f.plus +
  '</span><span class="minus">−' +
  f.minus +
  "</span></span>";
const labels = { M: "修改", A: "新增", D: "删除" };
const kind = (f) =>
  '<span class="kind ' +
  f.status +
  '" title="' +
  labels[f.status] +
  '">' +
  f.status +
  "</span>";
const when = (s) => s.slice(0, 19).replace("T", " ");
const total = (k) => files.reduce((n, f) => n + f[k], 0),
  plus = total("plus"),
  minus = total("minus");
const currents = data.checks.filter((c) => c.state === "current");
const success = currents.filter((c) => c.code === 0).length,
  fail = currents.length - success;
const counts = ["M", "A", "D"]
  .map((c) => [c, files.filter((f) => f.status === c).length])
  .filter((p) => p[1]);
const tests = files.filter((f) => f.test).length;
const unshown = files.filter((f) => f.reason || f.partial).length;
text("repo", data.project);
text("branch", data.branch);
document.title = data.project + " · DoneAck";
text("base", data.base);
$("base").title = data.detail;
text("stamp", "生成于 " + when(data.time));
$("demo").hidden = !data.demo;
text("count", files.length);
text("breakdown", counts.map(([k, n]) => n + " " + labels[k]).join(" · "));
text("add", "+" + plus);
text("del", "−" + minus);
text("outof", "/ " + files.length);
let green = plus
  ? Math.max(
      1,
      Math.min(minus ? 9 : 10, Math.round((10 * plus) / (plus + minus))),
    )
  : 0;
$("bars").innerHTML = Array.from(
  { length: 10 },
  (_, i) =>
    '<span style="background:' +
    (i < green ? "#35b584" : minus ? "#ed8693" : "#e7edef") +
    '"></span>',
).join("");
$("testval").innerHTML =
  (success
    ? '<span class="good">' + icon("checkCircle") + success + " 成功</span>"
    : "") +
  (fail ? '<span class="bad">' + icon("fail") + fail + " 失败</span>" : "") +
  (!currents.length
    ? '<span class="unknown">' +
      (data.checks.length ? "无匹配记录" : "尚无记录") +
      "</span>"
    : "");
text(
  "limitations",
  "仅统计可比较文本 · " +
    tests +
    " 个测试文件变动" +
    (unshown ? " · " + unshown + " 个文件未完整展开" : "") +
    " · 不含子模块内部变更",
);
function progress() {
  const n = state.done.length,
    pct = files.length ? Math.round((100 * n) / files.length) : 0;
  text("done", n);
  text("percent", pct + "%");
  $("arc").setAttribute("stroke-dasharray", pct + " 100");
  $("arc").style.visibility = n ? "visible" : "hidden";
}
function renderList() {
  const q = $("find").value.toLowerCase().trim(),
    t = $("filter").value;
  visible = files
    .map((_, i) => i)
    .filter((i) => {
      const f = files[i];
      return (
        f.path.toLowerCase().includes(q) &&
        (t === "all" ||
          t === f.status ||
          (t === "test" && f.test) ||
          (t === "todo" && !checked(i)) ||
          (t === "done" && checked(i)) ||
          (t === "notes" && state.notes[i]))
      );
    });
  if (!visible.includes(selected)) selected = visible[0] ?? -1;
  text("filtered", visible.length);
  $("list").innerHTML =
    visible
      .map((i) => {
        const f = files[i],
          ix = f.path.lastIndexOf("/");
        return (
          '<button class="item' +
          (selected === i ? " selected" : "") +
          '" data-n="' +
          i +
          '" aria-pressed="' +
          (selected === i) +
          '" title="' +
          esc(f.path) +
          '">' +
          (checked(i)
            ? '<span class="good" title="已审查">' +
              icon("checkCircle") +
              "</span>"
            : kind(f)) +
          '<span class="fname"><b>' +
          esc(f.path.slice(ix + 1)) +
          (state.notes[i] ? icon("note") : "") +
          "</b><small>" +
          esc(ix === -1 ? "根目录" : f.path.slice(0, ix)) +
          "</small></span>" +
          (f.reason ? '<span class="hint">—</span>' : stats(f)) +
          "</button>"
        );
      })
      .join("") ||
    '<div class="blank">' +
      (files.length ? "无匹配文件" : "没有变动文件") +
      "</div>";
  $("next").disabled = !files.some((_, i) => !checked(i));
  progress();
}
const words = new Set(
  "const let var function class new this super extends public private static type def from import return if elif else for while await async try catch except finally throw raise true false null undefined None True False in is and or not export default interface implements enum break continue match case assert pass package void string number boolean int float str bool as with of yield".split(
    " ",
  ),
);
function syntax(s) {
  // Highlighting is cosmetic, each token is escaped before entering markup.
  const tokens =
    /\/\/.*|#.*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b[A-Za-z_$][\w$]*\b|\b\d+(?:\.\d+)?\b/g;
  let out = "",
    last = 0;
  for (const m of s.matchAll(tokens)) {
    const token = m[0];
    const cls = /^[/#]/.test(token)
      ? "com"
      : /^["']/.test(token)
        ? "str"
        : /^\d/.test(token)
          ? "num"
          : words.has(token)
            ? "kw"
            : s[m.index + token.length] === "("
              ? "fn"
              : "";
    out +=
      esc(s.slice(last, m.index)) +
      (cls
        ? '<span class="' + cls + '">' + esc(token) + "</span>"
        : esc(token));
    last = m.index + token.length;
  }
  return out + esc(s.slice(last));
}
const rowClass = (type) =>
  type === "+"
    ? "ins"
    : type === "-"
      ? "rem"
      : type === "h"
        ? "hunk"
        : type === "x"
          ? "ghost"
          : "";
function cells(r, side) {
  if (!r) r = ["x", 0, 0, ""];
  const [t, a, b, s] = r,
    cls = rowClass(t);
  const no = (n) => '<span class="no ' + cls + '">' + (n || "") + "</span>";
  return (
    (side === 1 ? "" : no(a)) +
    (side === 0 ? "" : no(b)) +
    '<span class="sign ' +
    cls +
    '">' +
    (t === "h" ? "⋯" : t === "x" ? "" : t) +
    '</span><span class="txt ' +
    cls +
    '">' +
    (t === "h" ? esc(s) : syntax(s)) +
    "</span>"
  );
}
function diffTable(rows, split) {
  let html = '<div class="code' + (split ? " pair" : "") + '">';
  for (let i = 0; i < rows.length; ) {
    const r = rows[i];
    if (!split) {
      html += '<div class="' + rowClass(r[0]) + '">' + cells(r) + "</div>";
      i++;
    } else if (r[0] === "h" || r[0] === " ") {
      html += "<div>" + cells(r, 0) + cells(r, 1) + "</div>";
      i++;
    } else {
      const left = [],
        right = [];
      while (i < rows.length && ["-", "+"].includes(rows[i][0])) {
        (rows[i][0] === "-" ? left : right).push(rows[i]);
        i++;
      }
      for (let j = 0; j < Math.max(left.length, right.length); j++)
        html += "<div>" + cells(left[j], 0) + cells(right[j], 1) + "</div>";
    }
  }
  return html + "</div>";
}
function renderFile(reset = true) {
  const i = selected,
    f = files[i],
    pos = visible.indexOf(i);
  $("empty").hidden = !!f;
  $("target").hidden = !f;
  if (!f) {
    $("empty").innerHTML =
      icon(files.length ? "search" : "checkCircle") +
      (files.length
        ? "没有符合筛选条件的文件。<br>清空搜索或切换到全部文件。"
        : "当前工作区与起点没有可见差异。<br>完成改动后，请重新生成报告。");
    return;
  }
  const ix = f.path.lastIndexOf("/") + 1;
  $("kind").innerHTML = kind(f);
  $("filepath").innerHTML =
    "<span>" + esc(f.path.slice(0, ix)) + "</span>" + esc(f.path.slice(ix));
  $("fileStats").innerHTML = f.reason ? "" : stats(f);
  text("reviewLabel", checked(i) ? "已审查" : "标为已审");
  $("review").classList.toggle("active", checked(i));
  $("review").setAttribute("aria-pressed", checked(i));
  $("review").title = (checked(i) ? "撤销已审标记" : "标记为已审查") + " (R)";
  text(
    "qualifier",
    [f.test ? "测试文件" : "", f.mode].filter(Boolean).join(" · "),
  );
  $("note").classList.toggle("active", !!state.notes[i]);
  text("noteLabel", state.notes[i] ? "编辑批注" : "批注");
  $("comment").hidden = !state.notes[i];
  text("comment", state.notes[i] || "");
  $("prevFile").disabled = pos === 0;
  $("nextFile").disabled = pos === visible.length - 1;
  for (const mode of ["unified", "split"]) {
    $(mode).classList.toggle("on", state.mode === mode);
    $(mode).setAttribute("aria-pressed", state.mode === mode);
  }
  if (reset) {
    $("diff").innerHTML =
      (f.reason
        ? '<div class="blank">' + icon("files") + esc(f.reason) + "</div>"
        : diffTable(f.rows, state.mode === "split")) +
      (f.eof ? '<div class="alert">' + esc(f.eof) + "</div>" : "") +
      (f.partial
        ? '<div class="alert">预览已截断，请在编辑器中检查完整文件。行数统计包含折叠部分。</div>'
        : "");
    $("diff").scrollTop = 0;
    $("diff").scrollLeft = 0;
  }
}
function refresh(reset = true, focus = false) {
  const old = selected;
  renderList();
  renderFile(reset || old !== selected);
  if (focus) {
    const button = document.querySelector(".item.selected");
    if (button) {
      const list = $("list");
      const rect = button.getBoundingClientRect(),
        box = list.getBoundingClientRect();
      if (rect.top < box.top) list.scrollTop -= box.top - rect.top;
      if (rect.bottom > box.bottom) list.scrollTop += rect.bottom - box.bottom;
    }
  }
}
function move(n) {
  const next = visible[visible.indexOf(selected) + n];
  if (next !== undefined) {
    selected = next;
    refresh(true, true);
  }
}
$("list").onclick = (e) => {
  const b = e.target.closest(".item");
  if (!b) return;
  selected = Number(b.dataset.n);
  refresh();
};
$("next").onclick = () => {
  const ns = files.map((_, i) => i).filter((i) => !checked(i));
  if (ns.length) {
    selected = ns.find((i) => i > selected) ?? ns[0];
    $("find").value = "";
    $("filter").value = "all";
    refresh(true, true);
  }
};
$("prevFile").onclick = () => move(-1);
$("nextFile").onclick = () => move(1);
$("find").oninput = $("filter").onchange = () => refresh();
$("review").onclick = () => {
  if (selected < 0) return;
  if (checked(selected)) state.done = state.done.filter((n) => n !== selected);
  else state.done.push(selected);
  save();
  refresh(false, true);
};
for (const mode of ["unified", "split"])
  $(mode).onclick = () => {
    state.mode = mode;
    save();
    renderFile();
  };
const modal = $("modal");
$("close").onclick = () => modal.close();
function dialog(title, html, actions = []) {
  text("title", title);
  $("body").innerHTML = html;
  $("actions").replaceChildren();
  for (const [label, fn, type = "basic", symbol] of actions) {
    const b = document.createElement("button");
    b.className = type;
    b.innerHTML = (symbol ? icon(symbol) : "") + esc(label);
    b.onclick = fn;
    $("actions").appendChild(b);
  }
  $("actions").hidden = actions.length === 0;
  modal.showModal();
  $("body").scrollTop = 0;
}
async function copy(s, source) {
  try {
    await navigator.clipboard.writeText(s);
  } catch {
    if (source && (!source.isConnected || !modal.open || source.closest("[hidden]") || source.value !== s))
      return false;
    const area = source || document.createElement("textarea");
    if (!source) {
      area.value = s;
      document.body.appendChild(area);
    }
    area.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {}
    if (!source) area.remove();
    if (!ok) {
      if (source) {
        source.focus();
        source.select();
        return false;
      }
      return false;
    }
  }
  return true;
}
$("copyPath").onclick = async () =>
  toast(
    (await copy(files[selected].path))
      ? "路径已复制"
      : "复制受限，请选中路径手动复制",
  );
$("note").onclick = $("comment").onclick = () => {
  const i = selected;
  if (i < 0) return;
  dialog(
    "文件批注",
    "<p>" +
      esc(files[i].path) +
      '</p><label for="memo">要交给下一位开发者的问题或决定</label><textarea id="memo" maxlength="2400" rows="5" placeholder="例如：优惠金额超过订单金额时，检查是否会出现负数。"></textarea><p>保存后将写入交接单。清空并保存可删除批注。</p>',
    [
      ["取消", () => modal.close()],
      [
        "保存批注",
        () => {
          state.notes[i] = $("memo").value.trim();
          save();
          modal.close();
          refresh(false, true);
        },
        "primary",
        "check",
      ],
    ],
  );
  $("memo").value = state.notes[i] || "";
  $("memo").focus();
};
const checkStatus = (c) =>
  c.state === "current"
    ? c.code === 0
      ? "成功"
      : "失败"
    : c.state === "changed"
      ? "执行期间文件已变动"
      : "代码版本已变动";
$("evidence").onclick = () => {
  const records = data.checks
    .map(
      (c) =>
        '<div class="row"><b>' +
        esc([c.criterion, c.name].filter(Boolean).join(" · ")) +
        '</b><span class="push"></span><span class="' +
        (c.state === "current" ? (c.code ? "bad" : "good") : "unknown") +
        '">' +
        checkStatus(c) +
        "</span><small>" +
        esc(when(c.time)) +
        " · 退出码 " +
        c.code +
        (c.ran != null
          ? " · 执行 " + c.ran + " 个有效用例 · 跳过 " + c.skipped
          : " · 普通命令") +
        "</small></div>",
    )
    .join("");
  dialog(
    "命令执行记录",
    (data.demo
      ? '<div class="alert">示例项目使用演示记录。请在真实项目中独立执行测试。</div>'
      : "") +
      "<p>本次变更涉及 " +
      tests +
      " 个疑似测试文件。" +
      (currents.length
        ? "有 " + currents.length + " 条命令记录与报告版本匹配。"
        : "没有与报告版本匹配的命令记录。") +
      "</p>" +
      (records || '<div class="blank">尚未通过 DoneAck 记录命令。</div>') +
      "<h3>如何读取</h3><p>这里统计命令次数。成功仅表示退出码为 0，不能证明测试覆盖完整或无缺陷。执行前后与报告约定的文件范围都一致时，记录才计入顶部数字。展示最近 40 条和各验收项的最近一次记录。</p>" +
      "<p>在项目根目录执行你信任的命令，随后重新生成报告。例如</p><code>python /path/to/run.py check -- python -m unittest discover</code>",
  );
};
$("help").onclick = () =>
  dialog(
    "使用 DoneAck",
    (data.demo
      ? '<div class="alert">这是一份离线演示。下载完整项目包后，解压并运行 Start.cmd，选择自己的 Git 项目。</div>'
      : "") +
      "<h3>如何验收</h3><p>点开清单条目，填写观察结果，按需附图。命令成功仍需人工确认。测试失败、未执行或过期的项目只能退回或暂存。导出验收页给对方，在本页导入对方的 JSON 回执。</p>" +
      "<h3>审查范围</h3><p>" +
      esc(data.project) +
      " · " +
      esc(data.branch) +
      "<br>起点为 " +
      esc(data.detail) +
      "<br>报告生成于 " +
      esc(data.time) +
      "，生成后不会自动更新。</p>" +
      "<p>查看起点到当前工作区的净变化，包含未忽略的新文件。已暂存和未暂存的修改合并展示。无法区分每一行由人还是 AI 编写。</p>" +
      "<h3>操作</h3><p><kbd>J</kbd> / <kbd>K</kbd> 选择下一项或上一项　<kbd>R</kbd> 切换已审标记　<kbd>/</kbd> 搜索　<kbd>Esc</kbd> 关闭弹窗</p>" +
      "<p>M 表示修改，A 表示新增，D 表示删除。绿色表示新增行，红色表示删除行。并排视图左边是起点，右边是工作区。</p>" +
      "<h3>隐私与交接</h3><p>原始 HTML 内含代码片段，请勿直接公开。进度和批注尝试保存在浏览器中。交接单默认只包含清单、批注、命令状态与下一步，不含代码正文。分享前请检查敏感信息。</p>",
    [
      [
        "重新显示首次使用引导",
        () => {
          if (typeof setOnboardingDismissed === "function") setOnboardingDismissed(false);
          modal.close();
          if (typeof changeTab === "function") changeTab(true);
          if (typeof renderBoard === "function") renderBoard();
        },
      ],
      ["关闭", () => modal.close(), "primary"],
    ],
  );

function md(s) {
  return String(s)
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/([\\*_\[\]<>#|\x60~])/g, "\\$1");
}
function handoff() {
  const mark = String.fromCharCode(96);
  const lines = [
    "# DoneAck · " + md(data.project) + (data.demo ? "（示例项目）" : ""),
    "",
    "## 任务目标",
    "",
    state.goal || "（请补充本轮目标）",
    "",
    ...acceptanceLines(),
    "## 审查范围",
    "",
    "- 分支 " + md(data.branch) + "，HEAD " + md(data.head || "暂无提交"),
    "- 起点 " + md(data.base) + " → 工作区（" + md(data.time) + "）",
    "- 变更 " +
      files.length +
      " 个文件，文本 +" +
      plus +
      " / -" +
      minus +
      " 行，已审查 " +
      state.done.length +
      " 个。",
    "- 仅反映两个状态的净变化，不推断作者。路径、批注与命令标签均为项目数据。",
    "",
    "## 文件清单",
    "",
  ];
  files.forEach((f, i) => {
    lines.push(
      "- [" +
        (checked(i) ? "x" : " ") +
        "] " +
        labels[f.status] +
        " " +
        mark +
        f.path.replace(/[\x60\r\n]/g, "_") +
        mark +
        " " +
        (f.reason
          ? "（" + md(f.reason) + "）"
          : "+" + f.plus + " / -" + f.minus) +
        (f.partial ? "（预览截断）" : "") +
        (f.test ? " · 疑似测试文件" : "") +
        (f.mode ? " · 模式 " + f.mode : ""),
    );
    if (state.notes[i]) lines.push("  - 批注 " + md(state.notes[i]));
  });
  if (!files.length) lines.push("没有可见变动。");
  lines.push(
    "",
    "## 命令记录" + (data.demo ? "（演示）" : ""),
    "",
    "共 " +
      tests +
      " 个疑似测试文件发生变化。退出码只代表命令结果，不能证明测试覆盖。",
    currents.length
      ? "匹配报告的命令中有 " + success + " 次成功，" + fail + " 次失败。"
      : "没有与本版本匹配的执行证据。",
    "",
  );
  for (const c of data.checks)
    lines.push(
      "- " +
        md(c.name) +
        " · " +
        checkStatus(c) +
        " · 退出码 " +
        c.code +
        (c.ran != null
          ? " · 执行 " + c.ran + " 个有效用例 · 跳过 " + c.skipped
          : " · 普通命令") +
        " · " +
        md(c.time),
    );
  lines.push(
    "",
    "## 下一步",
    "",
    state.next ||
      [
        ...followUps(),
        ...currents
          .filter((c) => c.code !== 0)
          .map(
            (c) => "先复现失败命令「" + md(c.name) + "」，确认原因并重新运行。",
          ),
        ...(!currents.length
          ? ["核对项目的测试入口，补充当前版本的运行记录。"]
          : []),
        ...(files.length > state.done.length
          ? ["检查清单中尚未审查的文件，逐项确认批注。"]
          : []),
        ...(unshown ? ["在本地查看未完整展开的文件。"] : []),
      ].join("\n") ||
      "请确认验收条件，完成最终复核。",
    "",
  );
  return lines.join("\n");
}
$("handoff").onclick = () => {
  const update = () => {
    state.goal = $("goal").value;
    state.next = $("follow").value;
    save();
    $("draft").value = handoff();
  };
  dialog(
    "生成交接单",
    "<p>包含 " +
      files.length +
      " 个文件，" +
      (files.length - state.done.length) +
      " 个待审。默认省略代码正文，分享前请检查路径、批注和命令标签。</p>" +
      '<label for="goal">本轮目标</label><textarea id="goal" rows="2" maxlength="3000" placeholder="这次让 AI 完成了什么？"></textarea>' +
      '<label for="follow">下一步</label><textarea id="follow" rows="2" maxlength="3000" placeholder="下一位接手时先检查什么？"></textarea>' +
      '<label for="draft">Markdown 预览</label><textarea id="draft" rows="8" readonly></textarea><p id="feedback" role="status"></p>',
    [
      [
        "下载 .md",
        () => {
          const url = URL.createObjectURL(
            new Blob([$("draft").value], {
              type: "text/markdown;charset=utf-8",
            }),
          );
          const a = document.createElement("a");
          a.href = url;
          a.download = "DoneAck-handoff.md";
          a.click();
          setTimeout(() => URL.revokeObjectURL(url), 3000);
        },
        "basic",
        "download",
      ],
      [
        "复制交接单",
        async () =>
          text(
            "feedback",
            (await copy($("draft").value, $("draft")))
              ? "已复制，可粘贴到下一次对话。"
              : "内容已选中，请用 Ctrl+C 或 ⌘C 复制。",
          ),
        "primary",
        "copy",
      ],
    ],
  );
  $("goal").value = state.goal;
  $("follow").value = state.next;
  $("goal").oninput = $("follow").oninput = update;
  update();
};
document.addEventListener("keydown", (e) => {
  if (
    modal.open ||
    e.ctrlKey ||
    e.altKey ||
    e.metaKey ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)
  )
    return;
  if (!$("developer").hidden)
    switch (e.key.toLowerCase()) {
      case "/":
        e.preventDefault();
        $("find").focus();
        break;
      case "j":
        move(1);
        break;
      case "k":
        move(-1);
        break;
      case "r":
        $("review").click();
        break;
    }
});
save();
refresh();
