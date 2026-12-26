"""Command line and interactive local project picker."""

from __future__ import annotations
import argparse
import datetime as dt
import json
import sys
import webbrowser
from pathlib import Path

from . import VERSION, core, acceptance, history


def render(report):
    folder = Path(__file__).parent
    source = (folder / "report.html").read_text(encoding="utf8")
    source = source.replace(
        "/*STYLE*/", (folder / "report.css").read_text(encoding="utf8")
    )
    source = source.replace(
        "/*SCRIPT*/",
        "\n".join(
            (folder / name).read_text(encoding="utf8")
            for name in ["report.js", "features.js", "history.js", "guidance.js", "session.js", "board.js"]
        ),
    )
    source = source.replace(
        "/*CLIENT_CSS*/", (folder / "client.css").read_text(encoding="utf8")
    )
    data = (
        json.dumps(report, ensure_ascii=True, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return source.replace("DATA_JSON", data).encode("utf8")


def generate(root, base, output=None, launch=True):
    report = core.review(root, base)
    directory = core.home_for(root) / "reports"
    target = (
        Path(output).resolve()
        if output
        else directory
        / ("DoneAck-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".html")
    )
    if (
        target.is_relative_to(root)
        or target.suffix.lower() != ".html"
        or target.exists()
    ):
        raise core.LensError(
            "请指定项目外尚不存在的 .html 文件，以免覆盖文件或改变工作区。"
        )
    core.write_file(target, render(report))
    print(f"发现 {len(report['files'])} 个变动文件。报告位置\n{target}")
    if launch:
        webbrowser.open(target.as_uri())
    return target


def choose_project():
    try:
        import tkinter as tk
        from tkinter import filedialog

        window = tk.Tk()
        window.withdraw()
        try:
            window.attributes("-topmost", True)
            path = filedialog.askdirectory(
                title="DoneAck · 选择本地 Git 项目", parent=window, mustexist=True
            )
        finally:
            window.destroy()
        if path:
            return path
    except Exception:
        pass
    return input("粘贴或拖入本地项目路径，直接回车退出\n> ").strip().strip('"')


def interactive(root=None):
    print("DoneAck  " + VERSION + "    本地 Git 变更审查\n")
    while True:
        if not root:
            folder = choose_project()
            if not folder:
                return 0
            try:
                root = core.repo_root(folder)
            except (OSError, core.LensError) as e:
                print("无法打开项目，请检查 Git 和目录。", e)
                continue
        snaps = core.snapshots(root)
        print(f"\n项目  {root}")
        print("  1  查看当前变动（HEAD → 工作区）")
        print("  2  保存任务前快照")
        print("  3  选择快照并对比当前工作区")
        print("  4  与指定提交或分支对比")
        print("  5  查看记录目录和测试用法")
        print("  6  切换项目       0  退出")
        print("  7  创建验收清单模板（写入项目根目录，已有文件不会覆盖）")
        print("  8  执行 unittest 并关联验收项")
        print("  9  复核导出的 JSON 回执")
        answer = input("请选择 [1] > ").strip() or "1"
        try:
            if answer == "0":
                return 0
            if answer == "1":
                generate(root, "HEAD")
            elif answer == "2":
                meta = core.snapshot(root, input("快照名称（可留空）> "))
                print(
                    "已保存 " + meta["name"] + " · " + meta["id"] + "。完成修改后选 3。"
                )
            elif answer == "3":
                if not snaps:
                    print("没有快照。可选 1 查看现有改动，或选 2 记录任务起点。")
                    continue
                for i, s in enumerate(snaps, 1):
                    print(f"  {i}  {s['name']}   {s['time']}")
                n = input("选择要对比的快照 [1] > ").strip() or "1"
                if n.isdigit() and 1 <= int(n) <= len(snaps):
                    generate(root, snaps[int(n) - 1]["id"])
                else:
                    print("无效序号。")
            elif answer == "4":
                ref = input("请输入提交或分支 [HEAD] > ").strip() or "HEAD"
                generate(root, ref)
            elif answer == "5":
                print("本机数据目录（内含代码，请勿公开）\n" + str(core.home_for(root)))
                print("在另一个终端运行已确认安全的测试命令，然后重新生成报告。例如")
                print(
                    f'python "{Path(sys.argv[0]).resolve()}" -C "{root}" check -- python -m unittest discover'
                )
            elif answer == "6":
                root = None
            elif answer == "7":
                print("已创建，请编辑后再生成报告。", acceptance.init_plan(root))
            elif answer == "8":
                for item in acceptance.read_plan(root)["criteria"]:
                    if item["kind"] == "unittest":
                        print(item["id"], item["title"])
                cid = input("验收编号（可空）> ").strip()
                folder = input("测试目录 [tests] > ").strip() or "tests"
                query = input("测试名包含（可空）> ").strip()
                if (
                    input(
                        f"将在 {root} 执行该项目的 Python 测试代码，信任项目请输入 RUN > "
                    )
                    == "RUN"
                ):
                    print(
                        "退出码",
                        core.check(
                            root, [], criterion=cid, unit=(folder, "test*.py", query)
                        ),
                    )
            elif answer == "9":
                path = Path(input("拖入 .review.json 文件 > ").strip().strip('"'))
                print(
                    json.dumps(
                        acceptance.evaluate(
                            core.evidence(root), acceptance.read_receipt(path)
                        ),
                        ensure_ascii=False,
                        indent=2,
                    )
                )
        except (core.LensError, OSError, ValueError) as e:
            print("未完成。", e)


def main(args=None):
    if getattr(sys, "frozen", False) and args is None and len(sys.argv) == 1:
        return interactive()
    parser = argparse.ArgumentParser(
        prog="DoneAck", description="在本机生成 Git 审查报告，不上传源代码。"
    )
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("-C", "--repo", help="Git 仓库或其子目录。默认当前目录。")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("gui", help="打开图形工作台")
    sub.add_parser("menu", help="交互菜单")
    sub.add_parser("snapshot", help="记录任务起点").add_argument(
        "name", nargs="?", default="任务起点"
    )
    sub.add_parser("list", help="列出快照和本地数据目录")
    sub.add_parser("drop", help="只移除指定的 DoneAck 快照").add_argument("id")
    r = sub.add_parser("report", help="生成离线报告")
    r.add_argument(
        "--base", default="HEAD", help="HEAD、提交、分支、快照 ID 或 latest（最近快照）"
    )
    r.add_argument("--no-open", action="store_true", help="不打开浏览器")
    r.add_argument("-o", "--output", help="项目外新的 HTML 路径")
    c = sub.add_parser("check", help="执行用户明确指定的本机命令，记录退出码")
    c.add_argument("--label", default="", help="简短说明，不要写入敏感数据")
    c.add_argument("--criterion", default="", help="关联清单中的 command 编号")
    sub.add_parser("init", help="创建 doneack.json 验收模板，不覆盖已有文件")
    test = sub.add_parser(
        "test", help="执行当前 Python 环境的 unittest 并记录实际用例数"
    )
    test.add_argument("--criterion", default="", help="关联清单中的 unittest 编号")
    test.add_argument("--label", default="")
    test.add_argument("-s", "--start", default="tests")
    test.add_argument("-p", "--pattern", default="test*.py")
    test.add_argument("-k", "--match", default="")
    gate = sub.add_parser(
        "gate", help="复核本机项目与人工验收回执，输出 JSON，未通过返回 1"
    )
    gate.add_argument("receipt", nargs="?", type=Path)
    hist = sub.add_parser(
        "history", help="查看、导入、导出本机复验历史或调整返工轮次上限"
    )
    hist.add_argument("--import", dest="import_path", type=Path, help="导入 .history.json / .session.json / .round.json / .review.json")
    hist.add_argument("--allow-limit-increase", action="store_true", help="仅限人工明确确认后使用：允许导入历史提高本机返工上限")
    hist.add_argument("--export", dest="export_path", type=Path, help="导出本机历史到项目外路径")
    hist.add_argument("--limit", type=int, help="设置或延长连续返工上限（1-20）")
    hist.add_argument("--reason", default="", help="调整上限时的可追溯说明")
    hist.add_argument("--criterion", default="", help="仅查看指定验收编号的历史摘要")
    c.add_argument("cmd", nargs=argparse.REMAINDER)
    a = parser.parse_args(args)
    try:
        if a.action == "gui":
            from .gui import launch
            return launch(a.repo)
        if a.action in (None, "menu"):
            return interactive(core.repo_root(a.repo) if a.repo else None)
        root = core.repo_root(a.repo or ".")
        if a.action == "init":
            print(acceptance.init_plan(root))
        elif a.action == "history":
            import_stats = None
            if a.import_path:
                _, import_stats = history.import_file_with_stats(
                    root,
                    a.import_path.resolve(),
                    allow_limit_increase=bool(a.allow_limit_increase),
                )
            if a.limit is not None:
                history.extend_limit(root, a.limit, a.reason)
            if a.export_path:
                target = a.export_path.resolve()
                if (
                    target.is_relative_to(root)
                    or target.suffix.lower() != ".json"
                    or target.exists()
                    or target.is_symlink()
                ):
                    raise core.LensError("请指定项目外尚不存在的 .json 路径导出复验历史。")
                doc, _ = history.load_history(root)
                core.write_json(target, doc)
            doc, warning = history.load_history(root)
            summary = history.analyze(doc, core.evidence(root))
            if import_stats:
                summary["import_stats"] = {
                    k: import_stats[k]
                    for k in ("source_schema", "new_rounds", "duplicate_rounds", "new_extensions_count", "limit_escalation_blocked")
                }
                if import_stats["limit_escalation_blocked"]:
                    esc_msg = (
                        f"已合并轮次，但未自动将本机返工上限从 {import_stats['current_limit']} 提高至 "
                        f"{import_stats['incoming_limit']}；如需提高上限请由人工核对原因后手动调整。"
                    )
                    warning = (warning + " " + esc_msg).strip() if warning else esc_msg
            if warning:
                summary["warning"] = warning
            if a.criterion:
                if not acceptance.ID.fullmatch(a.criterion):
                    raise core.LensError("验收编号格式无效。")
                summary["criteria"] = [c for c in summary["criteria"] if c["id"] == a.criterion]
                summary["repeated_failures"] = [r for r in summary["repeated_failures"] if r["id"] == a.criterion]
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        elif a.action == "gate":
            result = acceptance.evaluate(
                core.evidence(root),
                acceptance.read_receipt(a.receipt) if a.receipt else None,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["pass"] else 1
        elif a.action == "test":
            return core.check(
                root,
                [],
                a.label,
                criterion=a.criterion,
                unit=(a.start, a.pattern, a.match),
            )
        elif a.action == "snapshot":
            print(core.snapshot(root, a.name)["id"])
        elif a.action == "list":
            print(core.home_for(root))
            for s in core.snapshots(root):
                print(s["id"], s["time"], s["name"])
        elif a.action == "drop":
            core.drop_snapshot(root, a.id)
        elif a.action == "check":
            cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
            code = core.check(root, cmd, a.label, criterion=a.criterion)
            print(f"已记录退出码 {code}。重新生成报告可查看。")
            return code
        elif a.action == "report":
            base = a.base
            if base == "latest":
                saved = core.snapshots(root)
                if not saved:
                    raise core.LensError("没有可用的任务快照。")
                base = saved[0]["id"]
            generate(root, base, a.output, not a.no_open)
        return 0
    except (OSError, ValueError, core.LensError) as e:
        print("DoneAck 未完成操作。", e, file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        return 130
