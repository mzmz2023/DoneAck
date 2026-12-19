"""Optional real-browser acceptance round trip. Run from the repository root."""

import os
import re
import json
import tempfile
import subprocess
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def download(page, selector, dest):
    with page.expect_download() as event:
        page.locator(selector).click()
    event.value.save_as(dest)
    return dest.read_text("utf8")


def check(browser, folder):
    page = browser.new_page(viewport={"width": 1360, "height": 850})
    errors = []

    def watch(p):
        p.set_default_timeout(4000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on(
            "request",
            lambda r: (
                errors.append(r.url) if r.url.startswith(("http:", "https:")) else None
            ),
        )

    watch(page)
    page.goto(Path("examples/DoneAck-Demo.html").resolve().as_uri() + "#new")
    expect(page.locator("#job")).to_be_visible()
    page.fill("#lines", "# 原始需求\n- [ ] 查看订单；支持退款\n~~~py\nprint(1)\n~~~")
    page.click("#splitNotes")
    expect(page.locator("#lines")).to_have_value("查看订单\n支持退款")
    page.set_input_files("#noteFile", {"name": "需求.md", "mimeType": "text/markdown",
                                       "buffer": "1. 支持退款\n2. 显示提示".encode()})
    expect(page.locator("#lines")).to_have_value("查看订单\n支持退款\n显示提示")
    page.click("#close")
    page.goto(Path("examples/DoneAck-Demo.html").resolve().as_uri())
    expect(page.locator(".criterion")).to_have_count(4)
    page.locator('[data-item="2"]').click()
    expect(page.locator("#inspector .caseProof")).to_contain_text("test_coupons.TestCoupon.test_negative_rate")
    expect(page.locator("#inspector .caseProof")).to_contain_text("静态断言 1")
    page.click("#inspectLinks")
    expect(page.locator("#mapIntro")).to_contain_text("检查负折扣率路径")
    expect(page.locator("#mapFiles article")).to_have_count(2)
    page.fill("#mapQuery", "test_negative_rate")
    expect(page.locator("#mapFiles article")).to_have_count(1)
    page.locator("#mapFiles [data-diff]").first.click()
    expect(page.locator("#filepath")).to_contain_text("test_coupons.py")
    page.click("#structureTab")
    page.get_by_role("button", name=re.compile("疑似未完成")).click()
    expect(page.locator("#mapFiles .reviewHint")).to_contain_text("待办标记")
    page.locator('#mapNav button', has_text="AC-03").click()
    page.click("#mapIntro [data-criterion]")
    expect(page.locator("#accept")).to_be_disabled()
    page.locator('[data-item="0"]').click()
    page.locator("#accept").click()
    expect(page.locator(".scoreTop b")).to_have_text("0 / 4")
    page.fill("#observed", "公开观察 </script><b>可见</b>")
    page.fill("#reason", "PRIVATE-NOTE")
    page.click("#accept")
    page.locator("#photo").set_input_files(
        {
            "name": "small.png",
            "mimeType": "image/png",
            "buffer": page.locator(".caseId").screenshot(),
        }
    )
    expect(page.locator("#imageHere img")).to_be_visible()
    expect(page.locator(".scoreTop b")).to_have_text("0 / 4")
    page.click("#diffTab")
    page.click("#note")
    page.fill("#memo", "PRIVATE-CODE")
    page.locator("#actions button").last.click()
    page.click("#boardTab")
    page.click("#share")
    share = folder / "customer.html"
    client = download(page, "#actions button:last-child", share)
    for secret in [
        "checkout/coupons.py",
        "coupon_discount",
        "PRIVATE-CODE",
        "PRIVATE-NOTE",
        "检查负折扣率路径",
        "test_negative_rate",
        "test_coupons.TestCoupon",
        "待办标记",
        "静态断言",
        "负折扣率保护",
        "cedar-shop",
        "feat/coupon-limit",
    ]:
        assert secret not in client, secret
    review = browser.new_page(viewport={"width": 375, "height": 810})
    watch(review)
    review.goto(share.as_uri())
    expect(review.locator("article")).to_have_count(4)
    expect(review.locator("article").first).to_contain_text(
        "公开观察 </script><b>可见</b>"
    )
    expect(review.locator("article img")).to_be_visible()
    expect(review.locator("article .accepted").nth(2)).to_be_disabled()
    review.locator("article .accepted").first.click()
    expect(review.locator(".warning").first).to_contain_text("请先填写")
    review.locator("textarea").first.fill("符合预期")
    review.locator(".accepted").first.click()
    review.locator("textarea").nth(2).fill("负数时金额不对")
    review.locator(".rework").nth(2).click()
    assert review.evaluate("document.documentElement.scrollWidth<=innerWidth")
    receipt = folder / "response.json"
    result = json.loads(download(review, "#download", receipt))
    assert result["votes"]["AC-01"]["decision"] == "accepted"
    page.click("#moreOps")
    with page.expect_download() as event:
        page.get_by_role("button", name="下载清单", exact=True).click()
    target = folder / "plan.json"
    event.value.save_as(target)
    exported = json.loads(target.read_text("utf8"))
    assert exported["criteria"][2]["tests"] == ["test_coupons.TestCoupon.test_negative_rate"]
    assert "result" not in exported["criteria"][2]
    page.set_input_files("#receive", receipt)
    page.get_by_role("button", name="应用回执").click()
    expect(page.locator(".scoreTop b")).to_have_text("1 / 4")
    expect(page.locator("#reason")).to_have_value("符合预期")
    page.click("#handoff")
    md = download(page, "#actions button:first-child", folder / "notes.md")
    assert "负数时金额不对" in md and "PRIVATE-CODE" in md
    page.click("#close")
    page.fill("#observed", "改过的说明")
    page.click("#moreOps")
    page.set_input_files("#receive", receipt)
    expect(page.locator("#importStatus")).to_contain_text("已经更新")
    page.click("#close")
    page.set_viewport_size({"width": 375, "height": 812})
    page.click("#structureTab")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#boardTab")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#startNew")
    page.fill("#job", "自己的清单")
    page.fill("#lines", "按地区筛选\n保留原链接")
    page.get_by_role("button", name="开始验收").click()
    page.fill("#reason", "人工检查")
    page.click("#accept")
    page.click("#moreOps")
    draft = folder / "private.draft.json"
    download(page, "#actions button:first-child", draft)
    page.evaluate("localStorage.clear()")
    page.reload()
    page.click("#startNew")
    page.set_input_files("#draftFile", draft)
    expect(page.locator(".scoreTop b")).to_have_text("1 / 2")
    page.click("#handoff")
    expect(page.locator("#manualText")).to_have_value(re.compile("保留原链接"))
    page.click("#close")
    page.fill("#observed", "上海岗位")
    page.fill("#reason", "筛选后仍有北京岗位")
    page.click("#reject")
    page.click("#moreOps")
    page.click("#retry")
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#inspector")).to_contain_text("筛选后仍有北京岗位")
    expect(page.locator("#observed")).to_have_value("上海岗位")
    expect(page.locator("#reason")).to_have_value("")
    expect(page.locator(".scoreTop b")).to_have_text("0 / 2")
    assert not errors, errors
    print(
        "PASS · offline client, photo, privacy, receipt, invalidation, draft, Markdown, mobile layout"
    )


def git_rounds(browser, folder):
    repo = folder / "订单 项目"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    plan = {"title": "订单", "criteria": [
        {"id": "PAY", "title": "金额正确", "kind": "command"},
        {"id": "UI", "title": "按钮清晰", "watch": ["ui.txt"]},
    ]}
    (repo / "doneack.json").write_text(json.dumps(plan), "utf8")
    (repo / "ui.txt").write_text("支付", "utf8")
    source = repo / "amount.py"
    source.write_text("amount = 1", "utf8")

    def cli(*args, code=0):
        p = subprocess.run(
            [sys.executable, "-m", "doneack", "-C", str(repo), *args],
            env=dict(os.environ, DONEACK_HOME=str(folder / "private")),
            capture_output=True,
        )
        assert p.returncode == code, (p.stdout, p.stderr)

    def run_check():
        cli("check", "--criterion", "PAY", "--", sys.executable, "-B", "-c",
            "from amount import amount; assert amount > 0")

    page = browser.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def report(name):
        path = folder / name
        cli("report", "--no-open", "-o", str(path))
        page.goto(path.as_uri())

    def sign(name, reject=False):
        page.click("#share")
        target = folder / (name + ".html")
        html = download(page, "#actions button:last-child", target)
        assert "PRIVATE-RETURN" not in html and "amount.py" not in html
        client = browser.new_page()
        client.goto(target.as_uri())
        receipt = folder / (name + ".json")
        for i in range(2):
            back = reject and i == 0
            client.locator("textarea").nth(i).fill("PRIVATE-RETURN" if back else "已核对")
            client.locator(".rework" if back else ".accepted").nth(i).click()
        download(client, "#download", receipt)
        client.close()
        return str(receipt)

    run_check()
    report("初审.html")
    page.fill("#observed", "旧金额")
    page.click('[data-item="1"]')
    page.fill("#observed", "按钮可辨认")
    rejected = sign("初次反馈", True)
    cli("gate", rejected, code=1)
    page.click("#moreOps")
    page.set_input_files("#receive", rejected)
    page.get_by_text("应用回执", exact=True).click()
    page.click("#moreOps")
    history = folder / "last.round.json"
    download(page, "#saveRound", history)
    source.write_text("amount = 2", "utf8")
    cli("gate", rejected, code=2)
    report("待重跑.html")
    expect(page.locator("#accept")).to_be_disabled()
    run_check()
    report("复验.html")
    page.click("#moreOps")
    wrong = folder / "wrong.round.json"
    wrong.write_text(json.dumps(dict(json.loads(history.read_text("utf8")), workspace="other")), "utf8")
    page.set_input_files("#previousRound", wrong)
    expect(page.locator("#importStatus")).to_contain_text("本仓库")
    page.set_input_files("#previousRound", history)
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#inspector")).to_contain_text("PRIVATE-RETURN")
    expect(page.locator("#observed")).to_have_value("")
    expect(page.locator(".scoreTop b")).to_have_text("0 / 2")
    page.click('[data-item="1"]')
    expect(page.locator("#observed")).to_have_value("按钮可辨认")
    accepted = sign("签收")
    cli("gate", accepted)
    source.write_text("amount = 3", "utf8")
    cli("gate", accepted, code=2)
    run_check()
    report("再次更新.html")
    cli("gate", sign("再次确认"))
    bound = "test_amount.Amount.test_negative"
    plan["criteria"] = [dict(id="PAY", title="拒绝负数", kind="unittest", tests=[bound])]
    (repo / "doneack.json").write_text(json.dumps(plan), "utf8")
    (repo / "tests").mkdir()
    (repo / "tests/test_amount.py").write_text(
        "import unittest\nclass Amount(unittest.TestCase):\n    def test_other(self): self.assertEqual(1, 1)\n",
        "utf8",
    )
    cli("test", "--criterion", "PAY", "-s", "tests")
    report("错跑用例.html")
    expect(page.locator("#inspector")).to_contain_text("证据不足")
    expect(page.locator("#inspector")).to_contain_text(bound)
    expect(page.locator("#accept")).to_be_disabled()
    page.click("#share")
    target = folder / "缺证据.html"
    html = download(page, "#actions button:last-child", target)
    assert bound not in html and "test_other" not in html
    page.goto(target.as_uri())
    expect(page.locator("article .accepted")).to_be_disabled()
    assert not errors, errors
    page.close()
    print("PASS · Git review, rework, evidence drift, sign-off and gate")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as engine:
        browser = engine.chromium.launch(
            executable_path=os.getenv("CHROMIUM_EXECUTABLE")
        )
        try:
            check(browser, Path(temp))
            git_rounds(browser, Path(temp))
        finally:
            browser.close()
