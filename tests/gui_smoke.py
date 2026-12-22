"""Widget-level desktop workflow. Uses only a disposable repository and local fixtures."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doneack import gui
from doneack.gui import tk, ttk


def children(root):
    for widget in root.winfo_children():
        yield widget
        yield from children(widget)


def check(root, folder):
    if os.name == "nt":
        assert gui.split_command(r'python C:\tests\run.py "D:\my data\用例" ""') == [
            "python", r"C:\tests\run.py", r"D:\my data\用例", ""]
    project = folder / "订单 系统"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    os.environ["DONEACK_HOME"] = str(folder / "private")
    app = gui.Workspace(root)
    errors = []
    root.report_callback_exception = lambda _, err, tb: errors.append(err)

    def wait():
        deadline = time.monotonic() + 35
        root.update()
        while app.busy:
            assert time.monotonic() < deadline, "desktop job timeout"
            time.sleep(0.02)
            root.update()
        if errors:
            raise errors[0]

    def click(text):
        b = next(x for x in children(root) if isinstance(x, tk.Button) and x["text"] == text)
        if root.state() == "iconic":
            root.deiconify()
            root.update()
        root.update_idletasks()
        assert b.winfo_ismapped() and b.winfo_height() >= 24, (
            text, b.winfo_geometry(), b.master.winfo_geometry(), root.state(), root.geometry()
        )
        b.invoke()
        wait()

    def see(text):
        assert any(isinstance(x, tk.Label) and text in x["text"] for x in children(root)), text

    root.geometry("960x640")
    wait()
    assert gui.demo_path().is_file()
    app.choose(project)
    wait()
    see("尚未创建验收清单")
    click("＋ 创建清单")
    for name, kind in [("检查金额", 1), ("构建检查", 2)]:
        click("＋ 添加验收项")
        pop = next(x for x in children(root) if isinstance(x, tk.Toplevel))
        entries = [x for x in children(pop) if type(x) is ttk.Entry]
        entries[1].insert(0, name)
        entries[2].insert(0, "核对边界值")
        next(x for x in children(pop) if isinstance(x, tk.Text)).insert("1.0", "tests/test_amount.py")
        if kind == 1:
            boxes = [x for x in children(pop) if isinstance(x, tk.Text)]
            boxes[2].insert("1.0", "test_amount.Amount.test_amount")
        next(x for x in children(pop) if isinstance(x, ttk.Combobox)).current(kind)
        next(x for x in children(pop) if isinstance(x, ttk.Notebook)).select(1)
        entries[3].insert(0, "订单")
        entries[4].insert(0, "文档第 2 节")
        [x for x in children(pop) if isinstance(x, tk.Text)][3].insert("1.0", "加入商品\n核对金额")
        click("确定")
    notes = folder / "需求.md"
    notes.write_text("# 项目\n- [ ] 核对按钮；查看订单", "utf-8-sig")
    click("导入需求")
    with patch.object(gui.filedialog, "askopenfilename", return_value=str(notes)):
        click("读取文件")
    pop = next(x for x in children(root) if isinstance(x, tk.Toplevel))
    preview = [x for x in children(pop) if isinstance(x, tk.Text)][-1]
    assert preview.get("1.0", "end-1c") == "核对按钮\n查看订单"
    preview.delete("1.end", "end")
    click("追加到清单")
    assert not (project / "doneack.json").exists()
    with patch.object(gui.messagebox, "askyesno", return_value=True):
        click("创建清单")
    assert [x["kind"] for x in app.report["criteria"]] == ["unittest", "command", "manual"]
    assert app.report["criteria"][0]["links"] == ["tests/test_amount.py"]
    assert app.report["criteria"][0]["tests"] == ["test_amount.Amount.test_amount"]
    assert app.report["features"][0] == {"name": "订单", "ids": ["AC-01", "AC-02"]}
    assert app.report["criteria"][0]["steps"] == ["加入商品", "核对金额"]
    assert app.report["criteria"][0]["source"] == "文档第 2 节"
    assert app.report["criteria"][2]["title"] == "核对按钮"
    app.show(1)
    app.title.set("尚未保存")
    app.draft[0]["title"] = "保留本地草稿"
    click("刷新")
    assert app.title.get() == "尚未保存" and app.draft[0]["title"] == "保留本地草稿"
    app.show(0)
    with patch.object(gui, "open_page") as opened:
        click("功能地图")
        assert opened.call_args.args[1] == "#features"
        click("复验历史")
        assert opened.call_args.args[1] == "#history"
        click("项目拆解")
        assert opened.call_args.args[1] == "#structure"
    app.show(2)
    wait()
    click("保存快照")
    assert len(app.snaps) == 1
    tests = project / "tests"
    tests.mkdir()
    source = tests / "test_amount.py"
    source.write_text("import unittest\nclass Amount(unittest.TestCase):\n    def test_amount(self): self.assertTrue(True)\n", "utf8")
    app.show(3)
    wait()
    with patch.object(gui.messagebox, "askyesno", return_value=False):
        click("运行检查")
    assert not app.output
    with patch.object(gui.messagebox, "askyesno", return_value=True):
        click("运行检查")
        assert "test_amount" in app.output, app.output
        see("证据就绪")
        box = next(x for x in children(root) if isinstance(x, ttk.Combobox))
        box.current(1)
        box.event_generate("<<ComboboxSelected>>")
        wait()
        cmd = next(x for x in children(root) if type(x) is ttk.Entry)
        original = f'"{Path(sys.executable).as_posix()}" -c "from pathlib import Path; assert Path(\'../built\').exists()"'
        cmd.insert(0, original)
        click("运行检查")
        see("执行失败")
        cmd.delete(0, "end")
        cmd.insert(0, f'"{Path(sys.executable).as_posix()}" -c "print(1234)"')
        click("运行检查")
        assert "1234" in app.output
        see("证据不足")
        assert "重跑原命令" in app.output
        (folder / "built").touch()
        cmd.delete(0, "end")
        cmd.insert(0, original)
        click("运行检查")
        see("证据就绪")
    assert [r["status"] for r in app.report["criteria"]] == ["ready", "ready", "manual"]
    with patch.object(gui, "open_page") as opened:
        click("查看执行记录")
        assert opened.call_args.args[1] == "#logs"
        app.show(2)
        wait()
        click("与工作区对比   →")
        assert "test_amount.py" in opened.call_args.args[0].read_text("utf8")
        app.show(4)
        wait()
        click("生成并打开   →")
        click("打开所选报告")
    app.show(5)
    wait()
    reply = folder / "receipt.json"
    payload = {"schema": "doneack-review/1", "revision": app.report["revision"],
               "votes": {r["id"]: {"decision": "accepted", "note": "已核对"}
                         for r in app.report["criteria"]}}
    with patch.object(gui.filedialog, "askopenfilename", return_value=str(reply)):
        reply.write_text(json.dumps(payload), "utf8")
        click("选择 JSON 回执")
        see("复核通过")
        click("导入复验历史")
        see("已同步复验历史")
        payload["votes"]["AC-03"]["decision"] = "rework"
        reply.write_text(json.dumps(payload), "utf8")
        click("选择 JSON 回执")
        see("尚未通过")
        source.write_text("# changed", "utf8")
        try:
            click("选择 JSON 回执")
        except gui.core.LensError as err:
            assert "不匹配" in str(err)
        else:
            raise AssertionError("stale receipt accepted")
    print("PASS · desktop plan, snapshots, checks, reports, approval, rejection and drift")


if __name__ == "__main__":
    root = tk.Tk()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            check(root, Path(tmp).resolve())
    finally:
        root.destroy()
