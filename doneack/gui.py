"""Local desktop workspace. Browser documents remain standalone and offline."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import shlex
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from . import VERSION, acceptance, cli, core, history

INK, MUTED, BG, EDGE = "#182e3e", "#586e7e", "#f3f6f8", "#dce5ea"
TEAL, MINT, NAV, WHITE = "#05755f", "#ddf5ec", "#112936", "#ffffff"
WARN = "#a44821"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "sans-serif"
KINDS = {"manual": "人工检查", "unittest": "Python 测试", "command": "命令检查"}
STATUS = {"manual": "待人工确认", "ready": "证据就绪", "stale": "需重新验证",
          "failed": "执行失败", "missing": "缺少记录", "incomplete": "证据不足"}
PAGES = ["工作台", "验收清单", "任务快照", "执行检查", "审查报告", "回执复核"]


def split_command(command):
    if os.name != "nt":
        return shlex.split(command)
    import ctypes

    count = ctypes.c_int()
    parse = ctypes.windll.shell32.CommandLineToArgvW
    parse.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
    parse.restype = ctypes.POINTER(ctypes.c_wchar_p)
    # A placeholder keeps the special Windows argv[0] rules away from user input.
    argv = parse("doneack " + command, ctypes.byref(count))
    if not argv:
        raise ctypes.WinError()
    try:
        return argv[1:count.value]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def plan_rows(report):
    return [{k: v for k, v in row.items() if k in acceptance.PLAN_FIELDS}
            for row in report["criteria"]]


def font(size=14, bold=False):
    return FONT, -size, "bold" if bold else "normal"


def panel(parent, color=None, pad=0, border=False, **pack):
    f = tk.Frame(parent, bg=color or parent["bg"], padx=pad, pady=pad,
                 highlightthickness=int(border), highlightbackground=EDGE)
    pack.setdefault("fill", "x")
    f.pack(**pack)
    return f


def label(parent, value, size=14, color=INK, bold=False, **pack):
    item = tk.Label(parent, text=value, anchor="w", justify="left", fg=color,
                    bg=parent["bg"], font=font(size, bold), padx=0, pady=0)
    pack.setdefault("anchor", "w")
    item.pack(**pack)
    return item


def button(parent, text, action, primary=False, side="left", **pack):
    color = TEAL if primary else "#e7eef2"
    hover = "#005b49" if primary else "#d9e6ec"
    fg = WHITE if primary else INK
    b = tk.Button(parent, text=text, command=action, relief="flat", bd=0,
                  cursor="hand2", bg=color, fg=fg, activebackground=hover,
                  activeforeground=fg, font=font(14, True), padx=16, pady=8)
    b.bind("<Enter>", lambda _: b.configure(bg=hover))
    b.bind("<Leave>", lambda _: b.configure(bg=color))
    b.pack(side=side, **pack)
    return b


def field(parent, title, value="", width=26):
    label(parent, title, 13, MUTED, pady=(0, 6))
    entry = ttk.Entry(parent, font=font(15), width=width)
    entry.insert(0, value)
    entry.pack(fill="x")
    return entry


def combo(parent, values, width=22):
    box = ttk.Combobox(parent, values=values, state="readonly", width=width, font=font())
    box.current(0)
    box.pack(fill="x")
    return box


def table(parent, columns, rows, height=6):
    wrap = panel(parent, fill="both", expand=True, pady=(12, 0))
    tree = ttk.Treeview(wrap, columns=list(columns), show="headings", height=height,
                        selectmode="browse")
    scroll = ttk.Scrollbar(wrap, command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    for name, width in columns.items():
        tree.heading(name, text=name, anchor="w")
        tree.column(name, width=abs(width), stretch=width > 0, anchor="w")
    tree.tag_configure("issue", foreground=WARN)
    tree.tag_configure("ready", foreground=TEAL)
    for i, row in enumerate(rows):
        tag = "issue" if row[-1] in ("缺少记录", "需重新验证", "执行失败", "证据不足", "需返工") else (
            "ready" if row[-1] in ("证据就绪", "已接受") else "")
        tree.insert("", "end", iid=str(i), values=row, tags=(tag,))

    def details(_):
        if not tree.selection():
            return
        values = rows[selected(tree)]
        messagebox.showinfo("查看详情", "\n\n".join(f"{k}  ·  {v}" for k, v in zip(columns, values)))

    tree.bind("<Double-1>", details)
    tree.bind("<Return>", details)
    return tree


def selected(tree):
    if not tree.selection():
        raise core.LensError("请先在列表中选择一行。")
    return int(tree.selection()[0])


def illustration(parent):
    c = tk.Canvas(parent, width=278, height=174, highlightthickness=0, bg=parent["bg"])
    c.pack(side="right")
    for x in range(10, 276, 17):
        for y in range(9, 174, 17):
            c.create_oval(x, y, x+2, y+2, fill="#acdcca", outline="")
    for x, y, color in [(101, 28, "#80cdb7"), (88, 20, "#b4e6d7"), (75, 12, WHITE)]:
        c.create_rectangle(x, y, x+110, y+131, fill=color, outline="#56ac95", width=2)
    c.create_rectangle(89, 27, 126, 32, fill=TEAL, outline="")
    for n, length in enumerate([53, 40, 55, 34]):
        y = 51 + n*23
        c.create_oval(89, y-5, 101, y+7, fill=MINT, outline="")
        c.create_line(91, y, 94, y+3, 99, y-3, width=2, fill=TEAL)
        c.create_line(109, y+1, 109+length, y+1, width=4, fill="#badacf", capstyle="round")
    c.create_oval(149, 82, 225, 158, fill=TEAL, outline=parent["bg"], width=5)
    c.create_line(170, 119, 182, 131, 204, 108, width=6, fill=WHITE, capstyle="round")
    for x, y, r in [(49, 78, 8), (225, 32, 6), (240, 58, 3)]:
        c.create_polygon(x-r, y, x-2, y-2, x, y-r, x+2, y-2, x+r, y, x+2, y+2,
                         x, y+r, x-2, y+2, fill="#29997c")


def demo_path():
    path = Path(__file__).resolve().parents[1] / "examples" / "DoneAck-Demo.html"
    if not path.is_file():
        path = Path(sys.prefix) / "share" / "doneack" / path.name
    if not path.is_file():
        raise core.LensError("找不到离线示例，请解压完整的 DoneAck 安装包。")
    return path


def open_page(path, suffix=""):
    if not webbrowser.open(path.as_uri() + suffix):
        raise core.LensError(f"无法启动默认浏览器，请手动打开 {path}")


class Workspace:
    def __init__(self, window):
        self.window = window
        window.title("DoneAck   ·   验收工作台")
        window.geometry(f"{min(1150, window.winfo_screenwidth()-40)}x{min(760, window.winfo_screenheight()-85)}")
        window.minsize(930, 620)
        window.configure(bg=BG)
        window.report_callback_exception = lambda _, e, tb: self.error(e)
        style = ttk.Style(window)
        style.theme_use("clam")
        style.configure(".", font=font(), bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
        style.configure("Treeview", rowheight=38, background=WHITE, fieldbackground=WHITE)
        style.configure("Treeview.Heading", background="#edf3f5", foreground=MUTED,
                        padding=8, font=font(13, True), relief="flat")
        style.map("Treeview", background=[("selected", MINT)], foreground=[("selected", TEAL)])
        style.configure("TEntry", padding=8)
        style.configure("TCombobox", padding=7)
        style.map("TCombobox", fieldbackground=[("readonly", WHITE)])
        style.configure("Horizontal.TProgressbar", background=TEAL, troughcolor=EDGE)
        window.option_add("*TCombobox*Listbox.font", font())
        self.root = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.draft = None
        self.output = ""
        self.nav = panel(window, NAV, side="left", fill="y")
        self.nav.configure(width=208)
        self.nav.pack_propagate(False)
        brand = panel(self.nav, padx=23, pady=(28, 35))
        mark = tk.Canvas(brand, width=34, height=34, bg=NAV, highlightthickness=0)
        mark.pack(side="left", padx=(0, 9))
        mark.create_polygon(17, 0, 33, 9, 33, 25, 17, 34, 1, 25, 1, 9, fill="#61e1b9")
        mark.create_line(9, 16, 15, 22, 25, 11, fill=NAV, width=3, capstyle="round")
        label(brand, "Done", 23, WHITE, True, side="left")
        label(brand, "Ack", 23, "#61e1b9", True, side="left")
        label(self.nav, "项目空间", 12, "#93acb9", padx=26, pady=(0, 9))
        self.tabs = []
        for i, name in enumerate(PAGES):
            b = tk.Button(self.nav, text=f"  0{i+1}     {name}", anchor="w", relief="flat",
                          bd=0, font=font(15, True), padx=10, pady=11, cursor="hand2",
                          command=lambda i=i: self.show(i), activebackground="#214858",
                          activeforeground=WHITE)
            b.pack(fill="x", padx=13, pady=2)
            self.tabs.append(b)
        label(self.nav, "DoneAck   /   " + VERSION, 12, "#98b1bc", side="bottom", padx=24, pady=22)
        bottom = panel(self.nav, side="bottom", padx=14)
        button(bottom, "＋  独立人工验收", lambda: open_page(demo_path(), "#new"),
               True, side="top", fill="x")
        self.main = panel(window, fill="both", expand=True)
        self.show(0)

    def error(self, exc):
        messagebox.showerror("未完成操作", str(exc), parent=self.window)

    def run(self, caption, task, done):
        if self.busy:
            return
        self.busy = True
        wait = tk.Frame(self.window, bg=BG)
        wait.place(x=0, y=0, relwidth=1, relheight=1)
        wait.lift()
        wait.grab_set()
        wait.focus_set()
        label(wait, caption, 19, TEAL, True, anchor="center", pady=(230, 20))
        bar = ttk.Progressbar(wait, mode="indeterminate", length=260)
        bar.pack()
        bar.start(12)
        future = self.pool.submit(task)

        def finish():
            if not future.done():
                self.window.after(60, finish)
                return
            bar.stop()
            wait.destroy()
            self.busy = False
            done(future.result())

        self.window.after(60, finish)

    def choose(self, path=None, page=0):
        path = path or filedialog.askdirectory(title="选择本地 Git 仓库", mustexist=True)
        if not path:
            return

        def load():
            try:
                root = core.repo_root(path)
            except FileNotFoundError:
                raise core.LensError("未找到 Git。请安装 Git 后重启，或使用独立人工验收。")
            return root, core.review(root, summary=True), core.snapshots(root)

        def loaded(result):
            root, report, snaps = result
            if self.draft is not None:
                draft = self.title.get(), self.draft
                previous = self.report["title"], plan_rows(self.report)
                incoming = report["title"], plan_rows(report)
                dirty = draft != previous
                if dirty and root != self.root and not messagebox.askyesno(
                    "未保存的清单", "切换项目会丢弃当前清单草稿。仍要切换吗？", default="no"
                ):
                    return
                if not dirty or root != self.root or draft == incoming:
                    self.draft = None
                elif previous != incoming:
                    if messagebox.askyesno("项目清单已变化", "丢弃本地草稿并载入新清单？选择否保留草稿。", default="no"):
                        self.draft = None
            if root != self.root:
                self.output = ""
            self.root, self.report, self.snaps = result
            self.show(page)

        self.run("正在读取工作区…", load, loaded)

    def show(self, page):
        if self.busy:
            return
        if not self.root and page:
            self.choose(page=page)
            return
        self.page = page
        for i, item in enumerate(self.tabs):
            item.configure(bg="#234b52" if i == page else NAV,
                           fg="#72ebc7" if i == page else "#ccdae2")
        for widget in self.main.winfo_children():
            widget.destroy()
        head = panel(self.main, WHITE, pad=17)
        label(head, "●  本地模式", 13, TEAL, True, side="left", padx=(11, 16))
        button(head, "切换项目" if self.root else "选择项目", self.choose, side="right")
        if self.root:
            button(head, "刷新", lambda: self.choose(self.root, page), side="right", padx=8)
            label(head, str(self.root), 13, MUTED, side="left", fill="x", expand=True).configure(anchor="e")
        else:
            label(head, "所有数据仅保存在本机", 13, MUTED, side="left")
        self.body = panel(self.main, padx=30, pady=(21, 25), fill="both", expand=True)
        heading = panel(self.body, pady=(0, 17))
        label(heading, PAGES[page], 25, INK, True, side="left")
        if self.root:
            label(heading, f'{self.report["branch"]}   /   {self.report["head"] or "暂无提交"}',
                  13, MUTED, side="right")
        [self.overview, self.checklist, self.snapshots, self.checks,
         self.reports, self.receipts][page]()

    def card(self, **pack):
        return panel(self.body, WHITE, pad=20, border=True, **pack)

    def overview(self):
        if not self.root:
            hero = panel(self.body, MINT, pad=24)
            hero.configure(pady=12)
            illustration(hero)
            label(hero, "从一次交付开始", 26, "#104b41", True, pady=(11, 9))
            label(hero, "对照需求查看改动与证据，逐项接受或退回。", 15, "#35685e")
            row = panel(hero, pady=(26, 3))
            button(row, "打开 Git 项目   →", self.choose, True)
            button(row, "体验示例", lambda: open_page(demo_path()), padx=10)
            show_guide = getattr(self, "show_onboarding", True)
            def toggle_guide():
                self.show_onboarding = not getattr(self, "show_onboarding", True)
                self.show(0)
            button(row, "隐藏引导" if show_guide else "显示引导", toggle_guide, padx=4)
            if show_guide:
                strip = panel(self.body, WHITE, pad=12, border=True, pady=(12, 0))
                label(strip, "首次使用 5 步：1 选择项目或示例  →  2 建立验收标准  →  3 看功能地图与拆解  →  4 确认或退回 AI  →  5 复验并签收", 12, MUTED)
            label(self.body, "快速开始", 18, INK, True, pady=(16, 10))
            cards = panel(self.body, expand=True, fill="both")
            for n, (name, desc, link, action) in enumerate([
                ("制定验收清单", "选择仓库，为每条需求\n指定验证方式。", "配置清单", lambda: self.show(1)),
                ("运行项目检查", "关联本地测试或构建命令，\n查看执行结果。", "选择检查", lambda: self.show(3)),
                ("独立人工验收", "无需 Git。添加需求和截图，\n导出离线验收页。", "新建验收", lambda: open_page(demo_path(), "#new")),
            ]):
                cards.columnconfigure(n, weight=1, uniform="start")
                cards.rowconfigure(0, weight=1)
                card = tk.Frame(cards, bg=WHITE, padx=16, pady=13, highlightthickness=1, highlightbackground=EDGE)
                card.grid(row=0, column=n, sticky="nsew", padx=(0 if not n else 7, 0 if n==2 else 7))
                label(card, ["PLAN", "CHECK", "REVIEW"][n], 12, TEAL, True)
                label(card, name, 17, INK, True, pady=(8, 5))
                button(card, link + "  →", action, side="bottom", anchor="w")
                label(card, desc, 14, MUTED)
            return
        r = self.report
        info = self.card()
        button(info, "打开验收报告   →", self.generate, True, side="right")
        button(info, "复验历史", lambda: self.generate(suffix="#history"), side="right", padx=6)
        button(info, "功能地图", lambda: self.generate(suffix="#features"), side="right", padx=6)
        button(info, "项目拆解", lambda: self.generate(suffix="#structure"), side="right", padx=9)
        label(info, r["title"], 21, INK, True, fill="x")
        hist_doc = r.get("history") or history.empty_history(r["workspace"], r["project"])
        hist_info = history.analyze(hist_doc, r)
        hist_text = f" · 第 {hist_info['current_round']} 轮（连续返工 {hist_info['rework_used']}/{hist_info['rework_limit']}）"
        if hist_info["paused"]:
            hist_text += " · 需人工介入"
        label(info, "最近一次提交 → 当前项目     ·     最近读取 " + r["time"][11:19] + hist_text, 13,
              WARN if hist_info["paused"] else MUTED, pady=(5, 0))
        rows = r["criteria"]
        failed_n = sum(x["status"] == "failed" for x in rows)
        stale_n = sum(x["status"] == "stale" for x in rows)
        miss_n = sum(x["status"] in ("missing", "incomplete") for x in rows)
        if not rows:
            guide_msg, guide_btn, guide_act = "这个项目还没有验收标准。先添加几条可以核对的结果。", "创建验收清单", lambda: self.show(1)
        elif hist_info["paused"]:
            guide_msg, guide_btn, guide_act = f"已暂停继续返工（{hist_info['stop_reasons'][0]}）。", "查看复验历史", lambda: self.generate(suffix="#history")
        elif failed_n:
            guide_msg, guide_btn, guide_act = f"有 {failed_n} 项功能未通过检查，暂时不能交付。请查看失败详情或运行复验。", "打开报告查看问题", self.generate
        elif stale_n:
            guide_msg, guide_btn, guide_act = f"项目已经修改，有 {stale_n} 项之前的检查结果需要重新验证。", "前往执行检查", lambda: self.show(3)
        elif miss_n:
            guide_msg, guide_btn, guide_act = f"还有 {miss_n} 项功能没有完成验证。请补齐对应检查。", "前往执行检查", lambda: self.show(3)
        else:
            guide_msg, guide_btn, guide_act = f"自动检查已通过，还有 {len(rows)} 项等待你人工确认。", "继续验收", self.generate
        guide_card = panel(self.body, "#fff7f2" if (hist_info["paused"] or failed_n) else "#f1fbf7",
                           pad=14, border=True, pady=(14, 0))
        button(guide_card, guide_btn, guide_act, True, side="right")
        label(guide_card, "建议下一步  ·  " + guide_msg, 13,
              WARN if (hist_info["paused"] or failed_n) else INK, True)
        stats = panel(self.body, pady=16)
        blocked = sum(x["status"] not in ("manual", "ready") for x in rows)
        for i, (title, number) in enumerate([("变更文件", len(r["files"])), ("验收项", len(rows)),
                                             ("检查通过待确认", sum(x["status"] == "ready" for x in rows)),
                                             ("待处理或待重查", blocked)]):
            stats.columnconfigure(i, weight=1, uniform="stats")
            cell = tk.Frame(stats, bg=WHITE, padx=16, pady=12, highlightbackground=EDGE, highlightthickness=1)
            cell.grid(row=0, column=i, sticky="ew", padx=(0 if not i else 6, 0 if i==3 else 6))
            label(cell, title, 13, MUTED)
            label(cell, str(number), 25, [INK, INK, TEAL, WARN if blocked else INK][i], True)
        card = self.card(fill="both", expand=True)
        header = panel(card)
        label(header, "验收项与验证依据", 17, INK, True, side="left")
        flagged = sum(bool(f.get("findings")) for f in r["structure"])
        if flagged:
            label(header, f"项目拆解中有 {flagged} 个文件需复查", 13, WARN, side="left", padx=12)
        if rows:
            button(header, "执行检查", lambda: self.show(3), side="right")
            table(card, {"编号": -95, "验收标准": 230, "验证方式": -112, "当前状态": -115},
                  [(x["id"], x["title"], KINDS[x["kind"]], STATUS[x["status"]]) for x in rows], 3)
        else:
            label(card, "尚未创建验收清单。你可以先查看代码变更，或为项目约定验收标准。", 14, MUTED, pady=18)
            button(card, "＋ 创建清单", lambda: self.show(1), True, side="top", anchor="w")

    def checklist(self):
        if self.draft is None:
            self.draft = plan_rows(self.report)
            self.title = tk.StringVar(value=self.report["title"])
        rows = self.draft
        existing = bool(self.report["criteria"])
        card = self.card(fill="both", expand=True)
        label(card, "清单名称", 13, MUTED, pady=(0, 5))
        ttk.Entry(card, textvariable=self.title, font=font(15)).pack(fill="x")
        actions = panel(card, side="bottom", pady=(15, 0))
        label(card, "原清单受保护。修改仅可另存到仓库外，手动替换后请刷新。" if existing else
              "创建时仅写入新的 doneack.json。建议每项只描述一个可验证的结果。",
              13, MUTED, side="bottom", pady=(14, 0))
        tree = table(card, {"编号": -126, "验收标准": 250, "验证方式": -120, "跟踪范围": 125},
                     [(r["id"], r["title"], KINDS[r["kind"]], ", ".join(r.get("watch", [])) or "全部文件")
                      for r in rows])
        if not rows:
            label(card, "导入原始需求，或手动添加第一条验收项", 14, MUTED, anchor="center", pady=6)

        def import_notes():
            pop = tk.Toplevel(self.window, bg=WHITE, padx=20, pady=16)
            pop.title("从原始需求生成草稿")
            pop.transient(self.window)
            pop.grab_set()
            label(pop, "粘贴需求、对话或 Issue 内容，也可读取 UTF-8 文本文件。", 14, INK, True)
            notes = tk.Text(pop, height=6, width=65, font=font(), relief="solid", bd=1)
            notes.pack(fill="both", expand=True, pady=8)
            notes.focus_set()
            controls = panel(pop)
            label(pop, "按行和分号拆分，去除列表标记、标题、代码块和重复项。请核对原文并编辑下方草稿。",
                  13, MUTED, pady=(14, 6))
            preview = tk.Text(pop, height=7, width=65, font=font(), relief="solid", bd=1)
            preview.pack(fill="both", expand=True)
            feedback = label(pop, "每行一项，默认人工验收。确认后仅追加到草稿。", 13, MUTED, pady=8)

            def split():
                lines = acceptance.requirements(notes.get("1.0", "end"))
                preview.delete("1.0", "end")
                preview.insert("1.0", "\n".join(lines))
                feedback.configure(text=f"提取到 {len(lines)} 条候选需求，清单还可添加 {80 - len(rows)} 条。")

            def load_file():
                name = filedialog.askopenfilename(parent=pop, title="选择需求文档",
                                                   filetypes=[("需求文档", "*.md *.txt *.markdown")])
                if not name:
                    return
                try:
                    path = Path(name)
                    if path.stat().st_size > 256 * 1024:
                        raise ValueError("请选择不超过 256 KiB 的文件。")
                    source = path.read_text("utf-8-sig")
                except (OSError, ValueError) as err:
                    messagebox.showerror("无法读取需求", str(err), parent=pop)
                    return
                notes.delete("1.0", "end")
                notes.insert("1.0", source)
                split()

            def append():
                lines = [s.strip() for s in preview.get("1.0", "end").splitlines() if s.strip()]
                if not lines or len(lines) + len(rows) > 80 or any(not acceptance.valid_text(s, 300) for s in lines):
                    feedback.configure(text="请核对草稿。至少新增一项，每项最多 300 字，合计不超过 80 项。", fg=WARN)
                    return
                used = {r["id"] for r in rows}
                ids = (f"AC-{n:02}" for n in range(1, 81) if f"AC-{n:02}" not in used)
                rows.extend(dict(id=next(ids), title=s, kind="manual") for s in lines)
                pop.destroy()
                self.show(1)

            button(controls, "读取文件", load_file)
            button(controls, "拆分并预览", split, padx=8)
            footer = panel(pop)
            button(footer, "追加到清单", append, True, side="right")
            button(footer, "取消", pop.destroy, side="right", padx=8)

        def edit(i=None):
            used = {r["id"] for r in rows}
            cid = next(f"AC-{n:02}" for n in range(1, 82) if f"AC-{n:02}" not in used)
            row = rows[i] if i is not None else {"id": cid, "title": "", "kind": "manual"}
            pop = tk.Toplevel(self.window, bg=WHITE, padx=24, pady=20)
            pop.title("编辑验收项" if i is not None else "添加验收项")
            pop.transient(self.window)
            pop.geometry(f"+{self.window.winfo_rootx()+190}+{self.window.winfo_rooty()+28}")
            pop.grab_set()
            top = panel(pop, pady=(0, 14))
            ident = field(panel(top, side="left"), "编号", row["id"], 18)
            right = panel(top, side="right")
            label(right, "验证方式", 13, MUTED, pady=(0, 6))
            kind = combo(right, list(KINDS.values()))
            kind.current(list(KINDS).index(row["kind"]))
            title = field(pop, "验收标准", row["title"], 51)
            title.focus_set()
            tabs = ttk.Notebook(pop)
            tabs.pack(fill="x", pady=(10, 0))
            checks = tk.Frame(tabs, bg=WHITE, padx=8, pady=4)
            story = tk.Frame(tabs, bg=WHITE, padx=8, pady=4)
            tabs.add(checks, text="实现与验证")
            tabs.add(story, text="功能地图")
            how = field(panel(checks, pady=(10, 0)), "内部实现说明（选填，记录处理步骤和边界条件）",
                        row.get("how", ""), 51)
            label(checks, "关联实现或测试文件（每行一个相对路径，如 src/pay.py）", 13, MUTED, pady=(10, 5))
            links = tk.Text(checks, height=3, width=50, font=font(), relief="solid", bd=1)
            links.insert("1.0", "\n".join(row.get("links", [])))
            links.pack(fill="x")
            label(checks, "跟踪范围（每行一个路径模式，留空跟踪全部文件）", 13, MUTED, pady=(10, 5))
            paths = tk.Text(checks, height=2, width=50, font=font(), relief="solid", bd=1)
            paths.insert("1.0", "\n".join(row.get("watch", [])))
            paths.pack(fill="x")
            label(checks, "Python 测试绑定（每行一个完整用例名，如 test_pay.Pay.test_fee）", 13, MUTED, pady=(10, 5))
            tests = tk.Text(checks, height=2, width=50, font=font(), relief="solid", bd=1)
            tests.insert("1.0", "\n".join(row.get("tests", [])))
            tests.pack(fill="x")

            feature = field(story, "功能名称（选填，相同名称归为一组）", row.get("feature", ""), 51)
            source = field(panel(story, pady=(10, 0)), "说明来源（如需求文档第 3 节，或 Agent 整理待核对）",
                           row.get("source", ""), 51)
            label(story, "预期操作与结果（每行一步，最多 12 步）", 13, MUTED, pady=(10, 5))
            steps = tk.Text(story, height=5, width=50, font=font(), relief="solid", bd=1)
            steps.insert("1.0", "\n".join(row.get("steps", [])))
            steps.pack(fill="x")
            label(story, "这些内容只用于内部讲解，不会自动执行或导出给客户。", 13, MUTED, pady=8)

            def apply():
                item = dict(id=ident.get().strip(), title=title.get().strip(),
                            kind=list(KINDS)[kind.current()])
                watch = [s.strip() for s in paths.get("1.0", "end").splitlines() if s.strip()]
                if watch:
                    item["watch"] = watch
                for key, entry in (("feature", feature), ("source", source)):
                    if entry.get().strip():
                        item[key] = entry.get().strip()
                flow = [s.strip() for s in steps.get("1.0", "end").splitlines() if s.strip()]
                if flow:
                    item["steps"] = flow
                if how.get().strip():
                    item["how"] = how.get().strip()
                linked = [s.strip() for s in links.get("1.0", "end").splitlines() if s.strip()]
                if linked:
                    item["links"] = linked
                names = [s.strip() for s in tests.get("1.0", "end").splitlines() if s.strip()]
                if names:
                    item["tests"] = names
                updated = rows.copy()
                if i is None:
                    updated.append(item)
                else:
                    updated[i] = item
                try:
                    acceptance.validate_plan({"title": "草稿", "criteria": updated})
                except core.LensError as err:
                    messagebox.showerror("请检查验收项", str(err), parent=pop)
                    return
                self.draft = updated
                pop.destroy()
                self.show(1)

            controls = panel(pop, pady=(18, 0))
            button(controls, "确定", apply, True, side="right")
            button(controls, "取消", pop.destroy, side="right", padx=10)

        def remove():
            i = selected(tree)
            if messagebox.askyesno("移除验收项", f"从草稿移除 {rows[i]['id']}？"):
                rows.pop(i)
                self.show(1)

        def save():
            dest = self.root
            if existing:
                folder = filedialog.askdirectory(title="选择仓库外的空目录保存 doneack.json")
                if not folder:
                    return
                dest = Path(folder).resolve()
                if dest.is_relative_to(self.root):
                    raise core.LensError("请另选项目外的目录。")
            if not messagebox.askyesno("确认创建", f"写入 {len(rows)} 个验收项到\n{dest / acceptance.PLAN_NAME}\n不会覆盖已有文件。"):
                return
            acceptance.init_plan(dest, {"title": self.title.get().strip(), "criteria": rows})
            if existing:
                messagebox.showinfo("已另存", "确认清单内容后，请手动替换项目清单并刷新。")
            else:
                self.draft = None
                self.choose(self.root)

        tree.bind("<Double-1>", lambda _: edit(selected(tree)) if tree.selection() else None)
        button(actions, "＋ 添加验收项", edit)
        button(actions, "导入需求", import_notes, padx=(8, 0))
        button(actions, "编辑", lambda: edit(selected(tree)), padx=8)
        button(actions, "移除", remove)
        button(actions, "另存清单" if existing else "创建清单", save, True, side="right")

    def snapshots(self):
        card = self.card()
        label(card, "保存任务起点", 17, INK, True)
        label(card, "在修改代码前保存快照，之后可跨提交对比。快照可能包含源码，仅存于本机。", 13, MUTED, pady=(6, 15))
        row = panel(card)
        entry = ttk.Entry(row, font=font())
        entry.insert(0, "任务起点")
        entry.pack(side="left", fill="x", expand=True, padx=(0, 12))

        def save():
            name = entry.get()
            self.run("正在保存快照…", lambda: core.snapshot(self.root, name),
                     lambda _: self.choose(self.root, 2))

        button(row, "保存快照", save, True)
        card = self.card(fill="both", expand=True, pady=(16, 0))
        actions = panel(card, side="bottom", pady=(15, 0))
        label(card, "历史快照", 17, INK, True)
        if not self.snaps:
            label(card, "尚未保存快照。", 14, MUTED, pady=24)
            return
        tree = table(card, {"名称": 240, "保存时间": -200, "提交": -135},
                     [(s["name"], s["time"][:19].replace("T", " "), s["head"][:8] or "暂无提交") for s in self.snaps])
        tree.selection_set("0")

        def drop():
            snap = self.snaps[selected(tree)]
            if messagebox.askyesno("删除快照", f"永久删除「{snap['name']}」的本地快照？\n不会改动 Git 文件。"):
                core.drop_snapshot(self.root, snap["id"])
                self.choose(self.root, 2)

        button(actions, "删除所选快照", drop)
        button(actions, "与工作区对比   →", lambda: self.generate(self.snaps[selected(tree)]["id"]), True, side="right")

    def checks(self):
        card = self.card()
        options = [r for r in self.report["criteria"] if r["kind"] != "manual"]
        options += [dict(id="", title="不关联验收项", kind=k) for k in ("unittest", "command")]
        label(card, "选择检查项", 13, MUTED, pady=(0, 6))
        choice = combo(card, [f'{KINDS[r["kind"]]}    {r["id"]}   {r["title"]}' for r in options])
        inputs = panel(card, pady=14)

        def setup(_=None):
            result_label.configure(text="需确认后才会执行项目代码", fg=MUTED)
            for w in inputs.winfo_children():
                w.destroy()
            item = options[choice.current()]
            if item["kind"] == "unittest":
                folder = field(panel(inputs, side="left", expand=True), "测试目录", "tests", 14)
                pattern = field(panel(inputs, side="left", padx=10, expand=True), "文件模式", "test*.py", 15)
                names = item.get("tests", [])
                match = field(panel(inputs, side="left", expand=True), "测试名包含（可选）",
                              names[0] if len(names) == 1 else "", width=15)
            else:
                cmd = field(inputs, "本机命令（无需交互，不支持管道或重定向）")
                label(inputs, '例如 npm run build。含空格的路径请加双引号，Windows 路径可用 / 。', 12, MUTED, pady=(6, 0))

            def execute():
                args, unit = [], None
                if item["kind"] == "unittest":
                    unit = (folder.get().strip() or "tests", pattern.get().strip() or "test*.py", match.get().strip())
                    description = "unittest   " + "   ".join(unit)
                else:
                    args = split_command(cmd.get())
                    if not args:
                        raise core.LensError("请输入要执行的命令。")
                    description = repr(args)
                if not messagebox.askyesno("确认执行本机代码", f"项目：{self.root}\n检查：{description}\n关联：{item['id'] or '无'}\n\n命令可能修改文件，仅对可信项目执行。继续吗？", default="no"):
                    return

                def run_check():
                    with tempfile.TemporaryFile() as log:
                        code = core.check(self.root, args, criterion=item["id"], unit=unit, log=log)
                        length = log.tell()
                        log.seek(max(0, length - 32768))
                        output = log.read().decode("utf8", errors="replace")
                    return code, output, core.review(self.root, summary=True)

                def finished(result):
                    code, output, self.report = result
                    row = next((r for r in self.report["criteria"] if r["id"] == item["id"]), {})
                    missing = "尚未通过：" + "、".join(row["unmet"]) + "\n" if row.get("unmet") else ""
                    if row.get("status") == "incomplete" and row["kind"] == "command":
                        missing = "命令与首次记录不符或旧记录缺少标识。请重跑原命令，变更检查请使用新编号。\n"
                    self.output = f"{description}  ·  退出码 {code}\n{missing}{output}"
                    show_output()
                    status = row.get("status")
                    result_label.configure(text=STATUS.get(status, f"退出码 {code}"),
                                           fg=TEAL if status == "ready" else WARN if status or code else MUTED)

                self.run("检查执行中，请等待命令结束…", run_check, finished)

            run_button.configure(command=execute)

        actions = panel(card)
        run_button = button(actions, "运行检查", None, True)
        result_label = label(actions, "需确认后才会执行项目代码", 13, MUTED, side="left", padx=14)
        button(actions, "查看执行记录", lambda: self.generate(suffix="#logs"), side="right")
        choice.bind("<<ComboboxSelected>>", setup)
        setup()
        console = panel(self.body, NAV, pad=15, fill="both", expand=True, pady=(16, 0))
        label(console, "最近一次输出    /    仅在当前窗口显示末尾 32 KiB", 13, "#9ebcc9", pady=(0, 9))
        output_box = tk.Text(console, height=4, wrap="char", bg=NAV, fg="#d4f7ed", bd=0,
                             font=("Consolas", -14), insertbackground=WHITE)
        output_box.pack(fill="both", expand=True)

        def show_output():
            output_box.configure(state="normal")
            output_box.delete("1.0", "end")
            output_box.insert("end", self.output or "等待执行检查…")
            output_box.see("end")
            output_box.configure(state="disabled")

        show_output()

    def generate(self, base="HEAD", suffix=""):
        def ready(path):
            if self.page == 4:
                self.show(4)
            open_page(path, suffix)

        self.run("正在生成离线报告…", lambda: cli.generate(self.root, base, launch=False),
                 ready)

    def reports(self):
        card = self.card()
        label(card, "生成开发报告", 18, INK, True)
        label(card, "浏览器中可审查差异、批注、导出客户验收页、导入回执与复验。", 14, MUTED, pady=(6, 12))
        line = panel(card)
        button(line, "生成并打开   →", lambda: self.generate(base.get().strip() or "HEAD"), True,
               side="right", anchor="s")
        base = field(panel(line, side="left", expand=True, padx=(0, 15)), "对比起点 · 提交或分支（快照请到「任务快照」选择）", "HEAD")
        card = self.card(fill="both", expand=True, pady=(16, 0))
        label(card, "本机报告", 17, INK, True)
        label(card, "开发报告包含源代码。给客户请只发单独导出的验收页。", 13, WARN, pady=(5, 0))
        paths = sorted((core.home_for(self.root) / "reports").glob("DoneAck-*.html"), reverse=True)
        if not paths:
            label(card, "暂无报告。选择对比起点后，点击「生成并打开」。", 14, MUTED, pady=22)
            return
        actions = panel(card, side="bottom", pady=(14, 0))
        tree = table(card, {"报告文件": 360, "大小": -140},
                     [(p.name, f"{p.stat().st_size / 1024:.1f} KiB") for p in paths], 3)
        tree.selection_set("0")
        button(actions, "打开所选报告", lambda: open_page(paths[selected(tree)]), side="right")
        if sys.platform == "win32":
            button(actions, "打开报告目录", lambda: os.startfile(paths[0].parent))

    def receipts(self):
        card = self.card(fill="both", expand=True)
        label(card, "对照当前代码复核签收结果", 18, INK, True)
        label(card, "检查 Git 版本、执行证据和每项人工说明。另请在原报告中核对最新页面编号。", 14, MUTED, pady=(7, 17))
        actions = panel(card)
        result = panel(card, fill="both", expand=True, pady=(18, 0))

        def verify():
            path = filedialog.askopenfilename(title="选择 Git 验收回执", filetypes=[("JSON 回执", "*.json")])
            if not path:
                return
            for widget in result.winfo_children():
                widget.destroy()

            def check():
                reply = acceptance.read_receipt(Path(path))
                report = core.evidence(self.root)
                verdict = acceptance.evaluate(report, reply)
                return report, verdict, reply["votes"]

            def display(values):
                report, verdict, votes = values
                ok = verdict["pass"]
                label(result, ("复核通过" if ok else "尚未通过") + "   ·   " + Path(path).name,
                      16, TEAL if ok else WARN, True)
                rows = []
                for row in report["criteria"]:
                    cid = row["id"]
                    vote = votes[cid] if isinstance(votes[cid], dict) else {}
                    status = "需返工" if vote.get("decision") == "rework" else "待确认"
                    if not any(s.startswith(cid + " ") for s in verdict["blockers"]):
                        status = "已接受"
                    rows.append((cid, row["title"], STATUS[row["status"]], vote.get("note", ""), status))
                label(result, "双击任意行查看完整验收说明。", 13, MUTED, pady=(5, 0))
                table(result, {"编号": -90, "标准": 150, "证据": -115, "验收说明": 130, "决定": -94}, rows)

            self.run("正在重新核对代码与回执…", check, display)

        def sync_history():
            path = filedialog.askopenfilename(
                title="选择复验历史备份、统一存档或上轮记录",
                filetypes=[("DoneAck JSON", "*.json")],
            )
            if not path:
                return
            for widget in result.winfo_children():
                widget.destroy()

            def do_preview():
                return history.inspect_import_file(self.root, Path(path))

            def after_preview(plan):
                allow_raise = False
                if plan["raises_limit"]:
                    reasons = "\n".join(
                        f"· {e['fromLimit']} → {e['toLimit']} 轮：{e['reason']}"
                        for e in plan["raising_extensions"]
                    )
                    choice = messagebox.askyesnocancel(
                        "确认导入历史权限变更",
                        f"该文件包含更高的返工上限（当前 {plan['current_limit']} 轮 → 文件 {plan['incoming_limit']} 轮）：\n\n"
                        f"{reasons}\n\n"
                        "选择「是」：人工确认并应用新上限。\n"
                        "选择「否」：仅合并轮次，保持当前上限不变。\n"
                        "选择「取消」：取消本次导入。",
                        default="no",
                        parent=self.window,
                    )
                    if choice is None:
                        label(result, "已取消导入，原有历史未变动。", 14, MUTED, pady=10)
                        return
                    allow_raise = bool(choice)

                def do_import():
                    doc, stats = history.import_file_with_stats(
                        self.root, Path(path), allow_limit_increase=allow_raise
                    )
                    report = core.evidence(self.root)
                    return history.analyze(doc, report), stats

                def done_import(res):
                    info, stats = res
                    self.report["history"], _ = history.load_history(self.root)
                    label(
                        result,
                        f"已同步复验历史 · 共 {len(info['rounds'])} 轮（连续返工 {info['rework_used']}/{info['rework_limit']}）",
                        16,
                        WARN if info["paused"] else TEAL,
                        True,
                    )
                    stat_line = (
                        f"合并明细：新增 {stats['new_rounds']} 轮 · 跳过重复 {stats['duplicate_rounds']} 轮 · "
                        f"新增上限调整 {stats['new_extensions_count']} 条"
                    )
                    if stats["limit_escalation_blocked"]:
                        stat_line += f"（已按选择保留本机上限 {stats['current_limit']} 轮）"
                    label(result, stat_line, 13, MUTED, pady=(6, 0))
                    if info["stop_reasons"]:
                        label(result, "；".join(info["stop_reasons"]), 13, WARN, pady=(6, 0))

                self.run("正在写入复验历史…", do_import, done_import)

            self.run("正在校验并预览复验历史…", do_preview, after_preview)

        def adjust_limit():
            doc, _ = history.load_history(self.root)
            pop = tk.Toplevel(self.window, bg=WHITE, padx=20, pady=16)
            pop.title("调整返工轮次上限")
            pop.transient(self.window)
            pop.grab_set()
            label(pop, f"当前返工上限：{doc['limit']} 轮（范围 1–20）", 14, INK, True)
            limit_entry = field(pop, "新的返工上限", str(min(20, doc["limit"] + 1)), width=12)
            reason_entry = field(pop, "调整说明（必填，记入历史审计）", "", width=40)

            def commit():
                raw = limit_entry.get().strip()
                if not raw.isdigit():
                    raise core.LensError("返工上限必须为 1 至 20 的整数。")
                history.extend_limit(self.root, int(raw), reason_entry.get())
                pop.destroy()
                self.choose(self.root, self.page)

            bar = panel(pop, pady=(14, 0))
            button(bar, "确认调整", commit, True, side="right")
            button(bar, "取消", pop.destroy, side="right", padx=8)

        button(actions, "读取客户验收结果", verify, True)
        button(actions, "恢复历史备份", sync_history, padx=10)
        button(actions, "调整返工上限", adjust_limit, padx=4)
        button(actions, "打开审查报告", lambda: self.show(4), padx=10)
        label(result, "提示：浏览器记录与桌面私有目录不会自动同步。请选择从验收页下载的回执，或导入浏览器导出的备份文件以同步至本机。", 14, MUTED, pady=14)


def launch(repo=None):
    window = tk.Tk()
    workspace = Workspace(window)
    if repo:
        window.after(100, lambda: workspace.choose(repo))
    window.mainloop()
    workspace.pool.shutdown(wait=False)
    return 0
