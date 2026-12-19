"""Separate configuration helper. Nothing is installed on startup."""

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from agent import skill
from doneack import core


def configuration(repo, kind):
    root = Path(repo).resolve()
    if core.repo_root(root) != root:
        raise core.LensError("请选择 Git 仓库根目录。")
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    command = str(executable)
    args = ["-I", "-B", "-X", "utf8", str(HERE / "server.py"), "--repo", str(root)]
    if kind == "json":
        return json.dumps({"mcpServers": {"doneack": {"command": command, "args": args}}},
                          ensure_ascii=False, indent=2)
    return ("[mcp_servers.doneack]\ncommand = " + json.dumps(command, ensure_ascii=False)
            + "\nargs = " + json.dumps(args, ensure_ascii=False))


def window():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("DoneAck   ·   Agent 接入")
    root.geometry("730x555")
    root.minsize(690, 530)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Microsoft YaHei UI", -14), background="#f3f6f8", foreground="#182e3e")
    style.configure("TButton", padding=(15, 8))
    style.configure("Primary.TButton", background="#05755f", foreground="white")
    style.map("Primary.TButton", background=[("disabled", "#dce5ea"), ("active", "#005b49")],
              foreground=[("disabled", "#526978")])
    style.configure("TNotebook.Tab", padding=(24, 10))
    style.map("TNotebook.Tab", background=[("selected", "#05755f"), ("!selected", "#dce5ea")],
              foreground=[("selected", "white")])
    tk.Label(root, text="DoneAck    /    Agent 接入", font=("Microsoft YaHei UI", -21, "bold"),
             anchor="w", fg="white", bg="#112936", padx=24, pady=18).pack(fill="x")
    tabs = ttk.Notebook(root)
    tabs.pack(fill="both", expand=True, padx=20, pady=18)
    mcp, skills = ttk.Frame(tabs, padding=18), ttk.Frame(tabs, padding=18)
    tabs.add(mcp, text="MCP 工具")
    tabs.add(skills, text="Agent Skill")

    def copy(value):
        root.clipboard_clear()
        root.clipboard_append(value)
        messagebox.showinfo("DoneAck", "已复制到剪贴板。")

    def label(parent, text):
        line = ttk.Label(parent, text=text, wraplength=600)
        line.pack(fill="x", pady=(0, 12))
        return line

    def button(parent, text, fn, primary=False):
        b = ttk.Button(parent, text=text, command=fn, style="Primary.TButton" if primary else "TButton")
        b.pack(side="left", padx=(0, 10))
        return b

    label(mcp, "选择仓库并配置客户端。Agent 会启动本地服务，支持项目拆解、证据查询、报告与回执复核。")
    row = ttk.Frame(mcp)
    row.pack(fill="x", pady=(0, 10))
    repo = None
    kind = tk.StringVar(value="toml")

    def generate():
        if repo:
            try:
                data = configuration(repo, kind.get())
            except (core.LensError, OSError) as exc:
                messagebox.showerror("无法生成配置", str(exc))
                data = ""
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            preview.insert("1.0", data)
            preview.configure(state="disabled")
            copy_config.configure(state="normal" if data else "disabled")

    def select_repo():
        nonlocal repo
        folder = filedialog.askdirectory(title="选择 Git 仓库根目录")
        if folder:
            repo = folder
            generate()

    button(row, "选择 Git 仓库", select_repo)
    for text, value in [("Codex TOML", "toml"), ("通用 JSON", "json")]:
        ttk.Radiobutton(row, text=text, value=value, variable=kind,
                        command=generate).pack(side="left", padx=10)
    preview = tk.Text(mcp, height=7, width=50, font=("Consolas", -14),
                      wrap="char", relief="flat", padx=12, pady=10)
    preview.insert("end", "选择仓库后在这里预览配置。")
    preview.configure(state="disabled")
    preview.pack(fill="both", expand=True, pady=(0, 10))
    label(mcp, "将配置合并到 Agent 客户端，保留其他服务。Codex 可用受信仓库的 .codex/config.toml。保存后重新加载客户端，无需手动启动服务。")
    copy_config = button(mcp, "复制 MCP 配置", lambda: copy(preview.get("1.0", "end-1c")), True)
    copy_config.configure(state="disabled")

    label(skills, "安装独立技能后，Agent 可按需调用 DoneAck。需要 Python 3.10+ 和 Git。")
    label(skills, "目标 skills 目录（自动创建 doneack 子目录）")
    directory = tk.StringVar(value=str(skill.default_dir()))
    ttk.Entry(skills, textvariable=directory, state="readonly").pack(fill="x", ipady=5)
    choices = ttk.Frame(skills)
    choices.pack(fill="x", pady=12)
    status = label(skills, "")
    label(skills, "调用示例")
    label(skills, skill.PROMPT)

    def refresh(path):
        if not path:
            return
        directory.set(str(path))
        try:
            state = skill.status(Path(path))
        except OSError as exc:
            status.configure(text=str(exc))
            install.configure(state="disabled")
            return
        status.configure(text={
            "installed": "当前版本已安装。如未显示，请重新加载技能或重启 Agent。",
            "absent": "尚未安装。点击安装后只复制技能说明与离线运行代码。",
            "conflict": "存在同名目录，未覆盖。升级前请先把原目录移到技能目录外备份。",
        }[state])
        install.configure(state="normal" if state == "absent" else "disabled")

    def deploy():
        try:
            skill.install(Path(directory.get()))
        except OSError as exc:
            messagebox.showerror("安装失败", str(exc))
        refresh(directory.get())

    button(choices, "Codex 默认目录", lambda: refresh(skill.default_dir()))
    button(choices, "选择其他目录", lambda: refresh(filedialog.askdirectory(title="选择 skills 目录")))
    install = button(skills, "安装技能", deploy, True)
    button(skills, "复制调用示例", lambda: copy(skill.PROMPT))
    refresh(directory.get())
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DoneAck Agent 部署工具")
    parser.add_argument("--repo", help="输出指定 Git 仓库的 MCP 配置，不启动图形界面")
    parser.add_argument("--format", choices=["toml", "json"], default="toml")
    args = parser.parse_args()
    if args.repo:
        try:
            print(configuration(args.repo, args.format))
        except (core.LensError, OSError) as exc:
            parser.error(str(exc))
    else:
        window()
