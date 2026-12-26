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
    expect(page.locator("#inspector .caseProof")).to_contain_text("tests/test_coupons.py")
    page.click("#inspectFeature")
    expect(page.locator("#featureList button")).to_have_count(2)
    expect(page.locator(".scenarios button")).to_have_count(3)
    expect(page.locator(".flow li")).to_have_count(3)
    page.set_viewport_size({"width": 901, "height": 810})
    assert page.locator(".flow").evaluate("e => e.scrollWidth <= e.clientWidth")
    page.set_viewport_size({"width": 1360, "height": 850})
    expect(page.locator(".flow")).to_contain_text("实付仍为 100 元")
    expect(page.locator(".evidenceBox")).to_contain_text("检查失败")
    page.click(".related summary")
    expect(page.locator(".related")).to_contain_text("checkout/orders.py 引用 checkout/coupons.py")
    page.click(".related button")
    expect(page.locator(".evidenceBox")).to_contain_text("亲自操作")
    page.locator("#featureList button").first.click()
    page.click(".evidenceBox summary")
    expect(page.locator(".evidenceBox .caseProof")).to_contain_text("test_negative_rate")
    page.click('.scenarios [data-scenario="0"]')
    expect(page.locator(".evidenceBox")).to_contain_text("本次检查通过")
    page.locator(".featureFiles button").first.click()
    expect(page.locator(".focusNode")).to_contain_text("checkout/coupons.py")
    page.locator(".importGraph button", has_text="orders.py").click()
    expect(page.locator(".focusNode")).to_contain_text("checkout/orders.py")
    expect(page.locator(".importGraph .connected")).to_contain_text("orders.py")
    page.click(".focusNode button")
    expect(page.locator("#mapFiles article")).to_have_count(1)
    page.click("#featureTab")
    page.fill("#nodeQuery", "checkout/coupons")
    page.select_option("#nodeSelect", label="checkout/coupons.py")
    page.locator(".featureFiles button", has_text="AC-03").click()
    page.click("[data-acceptance]")
    expect(page.locator("#accept")).to_be_disabled()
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
    page.click("#practice")
    expect(page.locator(".trial ol")).to_be_visible()
    page.fill("#trialSteps", "检查异常金额")
    page.fill("#trialExpected", "应拒绝")
    page.fill("#trialActual", "已拒绝")
    page.click("#actions button:last-child")
    expect(page.locator("#accept")).to_be_disabled()
    page.locator('[data-item="0"]').click()
    page.locator("#accept").click()
    expect(page.locator(".scoreTop b")).to_have_text("0 / 4")
    page.fill("#observed", "公开观察 </script><b>可见</b>")
    page.fill("#reason", "PRIVATE-NOTE")
    page.click("#accept")
    page.click("#practice")
    page.click("#actions button:last-child")
    expect(page.locator("#practiceError")).to_contain_text("请填写")
    page.locator("#trialFile").set_input_files({
        "name": "bad.html", "mimeType": "text/html", "buffer": b"\xff\xfe\x80"})
    expect(page.locator("#practiceError")).to_contain_text("UTF-8")
    expect(page.locator("#trialFrame")).to_be_hidden()
    page.locator("#trialFile").set_input_files({
        "name": "form.html", "mimeType": "text/html",
        "buffer": b"""<form onsubmit="event.preventDefault();this.textContent='submitted'">
            <button>test</button></form>
            <form action="https://example.invalid/" id="blocked"><button>send</button></form>"""})
    forms = page.frame_locator("#trialFrame")
    forms.get_by_text("test", exact=True).click()
    expect(forms.locator("form").first).to_have_text("submitted")
    with page.expect_console_message(predicate=lambda msg: "example.invalid" in msg.text and
                                     ("form-action" in msg.text or "frame-src" in msg.text)):
        forms.get_by_text("send", exact=True).click()
    page.locator("#trialFile").set_input_files("examples/try-checkout.html")
    trial = page.frame_locator("#trialFrame")
    trial.get_by_text("使用满 150 减 20 元券", exact=True).click()
    expect(trial.locator("output")).to_contain_text("130")
    assert trial.locator("body").evaluate("""() => {
        try { window.parent.document.title; return false } catch {}
        try { localStorage.getItem('test'); return false } catch {}
        return true
    }""")
    page.fill("#trialSteps", "甲" * 1000)
    page.fill("#trialExpected", "乙" * 500)
    page.fill("#trialActual", "丙" * 500)
    expect(page.locator("#trialCount")).to_contain_text("超出")
    page.fill("#trialSteps", "选择优惠券")
    page.fill("#trialExpected", "优惠 20 元")
    page.fill("#trialActual", "实付 130 元")
    page.locator("#trialPhoto").set_input_files({
        "name": "trial.png", "mimeType": "image/png",
        "buffer": page.locator("#trialFrame").screenshot(),
    })
    expect(page.locator("#trialImage")).to_be_visible()
    page.click("#clearTrialPhoto")
    expect(page.locator("#trialImage")).to_be_hidden()
    expect(page.locator("#trialSteps")).to_have_value("选择优惠券")
    page.locator("#trialSteps").evaluate("""el => {
        const canvas = document.createElement("canvas");
        return new Promise(resolve => canvas.toBlob(blob => {
            const dt = new DataTransfer();
            dt.items.add(new File([blob], "paste.png", {type: "image/png"}));
            el.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true}));
            resolve();
        }));
    }""")
    expect(page.locator("#trialImage")).to_be_visible()
    page.click("#actions button:last-child")
    expect(page.locator("#trialFrame")).to_have_count(0)
    expect(page.locator("#observed")).to_have_value(re.compile("公开观察.*实付 130 元", re.S))
    expect(page.locator("#imageHere img")).to_be_visible()
    expect(page.locator(".scoreTop b")).to_have_text("0 / 4")
    page.click("#practice")
    page.fill("#trialSteps", "PRIVATE-DISCARD")
    page.click("#close")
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
    assert "实付 130 元" in client
    for secret in [
        "PRIVATE-DISCARD",
        "try-checkout.html",
        "trialFrame",
        "applyCoupon",
        "优惠券抵扣",
        "示例需求 · 异常折扣保护",
        "实付仍为 100 元",
        "checkout/coupons.py",
        "coupon_discount",
        "PRIVATE-CODE",
        "PRIVATE-NOTE",
        "检查负折扣率路径",
        "test_negative_rate",
        "test_coupons.TestCoupon",
        "tests/test_coupons.py",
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
    assert exported["criteria"][2]["feature"] == "优惠券抵扣"
    assert exported["criteria"][2]["source"] == "示例需求 · 异常折扣保护"
    assert len(exported["criteria"][2]["steps"]) == 3
    assert "result" not in exported["criteria"][2]
    page.set_input_files("#receive", receipt)
    page.get_by_role("button", name="应用回执").click()
    expect(page.locator(".scoreTop b")).to_have_text("1 / 4")
    expect(page.locator("#reason")).to_have_value("符合预期")
    page.click("#handoff")
    md = download(page, "#actions button:first-child", folder / "notes.md")
    assert "负数时金额不对" in md and "PRIVATE-CODE" in md
    page.click("#tabRework")
    expect(page.locator("#reworkDraft")).to_be_visible()
    rework_md = download(page, "#actions button:first-child", folder / "rework.md")
    assert "AC-03" in rework_md and "负数时金额不对" in rework_md
    assert "checkout/coupons.py" in rework_md and "test_coupons.TestCoupon.test_negative_rate" in rework_md
    assert "检查异常金额" in rework_md and "应拒绝" in rework_md and "已拒绝" in rework_md
    assert "待处理数据" in rework_md and "def coupon_discount" not in rework_md
    page.click("#actions button:last-child")
    expect(page.locator("#reworkFeedback")).to_contain_text("复制")
    # A delayed clipboard rejection must not copy a selection from another dialog.
    page.evaluate("""() => {
        window.copyFallbacks = 0;
        const original = document.execCommand;
        document.execCommand = () => { copyFallbacks++; return true; };
        Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{
            writeText: () => new Promise((_, reject) => window.failWrite = reject)
        }});
        window.lateCopy = document.querySelector('#actions button:last-child').onclick();
        window.finishCopy = async () => {
            failWrite(new Error('cancel'));
            await lateCopy;
            delete navigator.clipboard;
            document.execCommand = original;
            return copyFallbacks;
        };
    }""")
    page.click("#close")
    page.click("#handoff")
    assert page.evaluate("finishCopy()") == 0
    page.click("#close")
    page.fill("#observed", "改过的说明")
    page.click("#moreOps")
    page.set_input_files("#receive", receipt)
    expect(page.locator("#importStatus")).to_contain_text("已经更新")
    page.click("#close")
    page.set_viewport_size({"width": 375, "height": 812})
    page.click("#featureTab")
    expect(page.locator(".scenarios")).to_contain_text("需返工")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#architecture")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#structureTab")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#boardTab")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#startNew")
    page.fill("#job", "自己的清单")
    page.fill("#lines", "按地区筛选\n保留原链接")
    page.get_by_role("button", name="开始验收").click()
    expect(page.locator("#featureTab")).to_be_hidden()
    page.click("#practice")
    page.locator("#trialFile").set_input_files("examples/try-checkout.html")
    expect(page.locator("#trialFrame")).to_be_visible()
    assert page.locator("#body").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.click("#close")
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
    page.click("#handoff")
    page.click("#tabRework")
    expect(page.locator("#reworkDraft")).to_have_value(re.compile("AC-01.*筛选后仍有北京岗位.*未提供", re.S))
    page.click("#close")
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

    (repo / "doneack.json").unlink()
    report("无清单.html")
    page.click("#featureTab")
    expect(page.locator("#featureList")).to_contain_text("还没有清单")
    expect(page.locator(".focusNode")).to_contain_text("amount.py")
    payload = "</script><img src=x onerror=alert(1)>"
    example = {"title": "测试", "criteria": [{"id": "A", "title": "例子", "feature": payload,
                                          "source": payload, "steps": [payload] * 5, "links": ["absent.py"]}]}
    (repo / "doneack.json").write_text(json.dumps(example), "utf8")
    report("不可信.html")
    page.click("#featureTab")
    expect(page.locator(".flow")).to_contain_text(payload)
    expect(page.locator("#featureMap img")).to_have_count(0)
    expect(page.locator(".lost")).to_contain_text("未找到或已过滤")
    (repo / "doneack.json").write_text(json.dumps(plan), "utf8")
    run_check()
    report("初审.html")
    page.click("#featureTab")
    expect(page.locator(".scenarioDetail")).to_contain_text("清单未提供具体步骤")
    page.click("#boardTab")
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
    cli("check", "--criterion", "PAY", "--", sys.executable, "-B", "-c", "pass # PRIVATE-ARG")
    report("换用命令.html")
    expect(page.locator("#inspector")).to_contain_text("重跑原命令")
    expect(page.locator("#accept")).to_be_disabled()
    page.click("#share")
    wrong_cmd = folder / "changed-command.html"
    html = download(page, "#actions button:last-child", wrong_cmd)
    assert "PRIVATE-ARG" not in html and "commandKey" not in html
    page.goto(wrong_cmd.as_uri())
    expect(page.locator("article .accepted").first).to_be_disabled()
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


def round_comparison(browser, folder):
    """Cover all 8 v0.5 Stage 1 round-comparison scenarios with synthetic order data."""
    repo = folder / "优惠券复验"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "tests").mkdir()
    coupons = repo / "coupons.py"
    ui_file = repo / "ui.txt"
    test_file = repo / "tests/test_coupons.py"
    coupons.write_text(
        "def discount(subtotal, rate):\n    return subtotal * rate // 100\n", "utf8"
    )
    ui_file.write_text("结算页明细", "utf8")
    test_file.write_text(
        "import unittest\n"
        "from coupons import discount\n"
        "class CouponTest(unittest.TestCase):\n"
        "    def test_negative_rate(self):\n"
        "        self.assertEqual(discount(10000, -10), 0)\n",
        "utf8",
    )
    plan_v1 = {
        "title": "订单优惠券复验",
        "criteria": [
            {
                "id": "AC-01",
                "title": "负折扣率不应让实付金额增加",
                "kind": "unittest",
                "tests": ["test_coupons.CouponTest.test_negative_rate"],
                "watch": ["coupons.py"],
            },
            {
                "id": "AC-02",
                "title": "结算页单独展示运费",
                "kind": "manual",
                "watch": ["ui.txt"],
            },
            {
                "id": "AC-03",
                "title": "旧版满减文案核对",
                "kind": "manual",
                "watch": ["ui.txt"],
            },
            {
                "id": "AC-04",
                "title": "优惠券过期提示",
                "kind": "manual",
                "watch": ["ui.txt"],
            },
        ],
    }
    (repo / "doneack.json").write_text(json.dumps(plan_v1, ensure_ascii=False), "utf8")

    def cli(*args, code=0):
        p = subprocess.run(
            [sys.executable, "-m", "doneack", "-C", str(repo), *args],
            env=dict(os.environ, DONEACK_HOME=str(folder / "private-cmp")),
            capture_output=True,
        )
        assert p.returncode == code, (p.stdout, p.stderr)

    page = browser.new_page(viewport={"width": 1360, "height": 850})
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def open_report(name):
        out = folder / name
        cli("report", "--no-open", "-o", str(out))
        page.goto(out.as_uri())
        return out

    # Round 1: AC-01 fails test; capture observation & photo on AC-02; reject AC-01, AC-03, AC-04
    cli("test", "--criterion", "AC-01", "-s", "tests", code=1)
    open_report("r1.html")
    page.fill("#observed", "R1 负折扣观察")
    page.fill("#reason", "PRIVATE-RETURN-NEG 负折扣导致实付增加")
    page.click("#reject")

    page.click('[data-item="1"]')
    page.fill("#observed", "R1 运费分行清晰")
    page.locator("#photo").set_input_files(
        {
            "name": "r1-ui.png",
            "mimeType": "image/png",
            "buffer": page.locator(".caseId").screenshot(),
        }
    )
    expect(page.locator("#imageHere img")).to_be_visible()
    page.fill("#reason", "R1 已核对")
    page.click("#accept")

    page.click('[data-item="2"]')
    page.fill("#observed", "R1 旧版文案截图")
    page.locator("#photo").set_input_files(
        {
            "name": "r1-old.png",
            "mimeType": "image/png",
            "buffer": page.locator(".caseId").screenshot(),
        }
    )
    expect(page.locator("#imageHere img")).to_be_visible()
    page.fill("#reason", "PRIVATE-RETURN-RENAMED 文案不准确")
    page.click("#reject")

    page.click('[data-item="3"]')
    page.fill("#reason", "PRIVATE-RETURN-REMOVED 缺少过期提示")
    page.click("#reject")

    # Export R1 receipt (for later verifying old receipt cannot pass R2)
    page.click("#moreOps")
    r1_receipt = folder / "r1.review.json"
    download(page, "#actions button:last-child", r1_receipt)
    r1_round = folder / "r1.round.json"
    download(page, "#saveRound", r1_round)
    page.click("#close")

    # Scenario 1: code edited for AC-01, but tests NOT re-run yet -> stale, cannot accept
    coupons.write_text(
        "def discount(subtotal, rate):\n    if rate <= 0:\n        return 0\n    return subtotal * rate // 100\n",
        "utf8",
    )
    open_report("r2-stale.html")
    page.click("#moreOps")
    page.set_input_files("#previousRound", r1_round)
    expect(page.locator("#roundRows")).to_be_visible()
    expect(page.locator("#roundRows")).to_contain_text("PRIVATE-RETURN-NEG")
    expect(page.locator("#roundRows")).to_contain_text("重跑")
    # Filter inside preview: 上轮退回 & 需重新验证
    page.click('[data-round-filter="returned"]')
    expect(page.locator("#roundRows .roundRow")).to_have_count(3)
    page.click('[data-round-filter="reverify"]')
    expect(page.locator("#roundRows .roundRow")).to_have_count(3)
    page.click('[data-round-filter="all"]')
    expect(page.locator("#roundRows .roundRow")).to_have_count(4)
    expect(page.locator("#roundRepeatWarning")).to_be_visible()
    page.check("#confirmRepeatBypass")
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#inspector")).to_contain_text("PRIVATE-RETURN-NEG")
    expect(page.locator("#accept")).to_be_disabled()

    # Scenario 2, 3, 5, 6, 7, 8:
    # Re-run AC-01 test -> passes (ready); plan & AC-02 watch scope unchanged -> AC-02 keeps observation & photo
    cli("test", "--criterion", "AC-01", "-s", "tests", code=0)
    # Old R1 receipt must fail gate
    cli("gate", str(r1_receipt), code=2)

    open_report("r2-fixed.html")
    # Write pre-existing annotation on AC-01 so we can verify cancel & rejected imports do NOT mutate it
    page.fill("#observed", "现有未提交观察")
    page.fill("#reason", "现有说明")
    page.click("#accept")
    expect(page.locator(".scoreTop b")).to_have_text("1 / 4")

    # Scenario 5: reject wrong workspace, corrupt JSON, and duplicate IDs while preserving existing state
    raw_round = json.loads(r1_round.read_text("utf8"))
    bad_ws = folder / "bad-ws.round.json"
    bad_ws.write_text(json.dumps({**raw_round, "workspace": "wrong-ws"}), "utf8")
    corrupt = folder / "corrupt.round.json"
    corrupt.write_text("{broken json", "utf8")
    dup_round = folder / "dup.round.json"
    dup_round.write_text(
        json.dumps({**raw_round, "rows": [raw_round["rows"][0], raw_round["rows"][0]]}),
        "utf8",
    )

    page.click("#moreOps")
    page.set_input_files("#previousRound", bad_ws)
    expect(page.locator("#importStatus")).to_contain_text("本仓库")
    page.set_input_files("#previousRound", corrupt)
    expect(page.locator("#importStatus")).to_contain_text("无法解析")
    page.set_input_files("#previousRound", dup_round)
    expect(page.locator("#importStatus")).to_contain_text("重复编号")
    page.click("#close")
    expect(page.locator("#observed")).to_have_value("现有未提交观察")
    expect(page.locator(".scoreTop b")).to_have_text("1 / 4")

    # Scenario 6: preview -> cancel (no side effects), preview again -> no accumulation, click locate -> no side effects
    # A file read started before closing the dialog cannot replace a newly opened dialog.
    page.click("#moreOps")
    page.evaluate("""saved => {
        const file = {text: () => new Promise(resolve => {
            window.finishRead = () => resolve(JSON.stringify(saved));
        })};
        window.pendingRead = document.querySelector('#previousRound').onchange(
            {target: {files: [file]}});
    }""", raw_round)
    page.click("#close")
    page.click("#moreOps")
    page.evaluate("() => { finishRead(); return pendingRead; }")
    expect(page.locator("#saveRound")).to_be_visible()
    page.click("#close")
    page.click("#moreOps")
    page.set_input_files("#previousRound", r1_round)
    expect(page.locator("#roundRows .roundRow")).to_have_count(4)
    expect(page.locator("#roundRows")).to_contain_text("证据就绪")
    page.get_by_text("取消", exact=True).click()
    expect(page.locator("#observed")).to_have_value("现有未提交观察")
    expect(page.locator(".scoreTop b")).to_have_text("1 / 4")

    # Import same file a second time -> count must remain 4 (no accumulation); click locate on AC-02 -> no mutation
    page.click("#moreOps")
    page.set_input_files("#previousRound", r1_round)
    expect(page.locator("#roundRows .roundRow")).to_have_count(4)
    page.locator('#roundRows [data-locate="1"]').click()
    expect(page.locator(".caseId")).to_have_text("AC-02")
    expect(page.locator(".scoreTop b")).to_have_text("1 / 4")

    # Confirm start re-verification
    page.click("#moreOps")
    page.set_input_files("#previousRound", r1_round)
    page.get_by_text("开始复验", exact=True).click()
    # All decisions reset to pending; AC-01 focused with previous return reason and cleared observation
    expect(page.locator(".scoreTop b")).to_have_text("0 / 4")
    expect(page.locator(".caseId")).to_have_text("AC-01")
    expect(page.locator("#inspector")).to_contain_text("PRIVATE-RETURN-NEG")
    expect(page.locator("#observed")).to_have_value("")
    expect(page.locator("#accept")).to_be_enabled()
    # Board filters include 上轮退回 and 需重新验证
    page.locator('[data-show="returned"]').click()
    expect(page.locator(".criterion")).to_have_count(3)
    page.locator('[data-show="reverify"]').click()
    expect(page.locator(".criterion")).to_have_count(3)
    page.locator('[data-show="all"]').click()
    expect(page.locator(".criterion")).to_have_count(4)
    # Scenario 3: AC-02 untouched watch scope -> keeps observation & photo, clears decision
    page.click('[data-item="1"]')
    expect(page.locator("#observed")).to_have_value("R1 运费分行清晰")
    expect(page.locator("#imageHere img")).to_be_visible()
    expect(page.locator("#reason")).to_have_value("")
    # Mobile width check after applying round comparison
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1360, "height": 850})

    # Scenario 7: Export client page and verify zero private leaks
    page.click('[data-item="0"]')
    page.fill("#reason", "PRIVATE-NOTE-R2")
    page.click("#accept")
    page.click("#share")
    client_path = folder / "r2-client.html"
    client_html = download(page, "#actions button:last-child", client_path)
    assert "R1 运费分行清晰" in client_html
    for secret in [
        "PRIVATE-RETURN-NEG",
        "PRIVATE-RETURN-RENAMED",
        "PRIVATE-RETURN-REMOVED",
        "PRIVATE-NOTE-R2",
        "coupons.py",
        "test_negative_rate",
        "CouponTest",
        "roundAlert",
        "不能视为已修复",
    ]:
        assert secret not in client_html, secret

    # Scenario 8: Sign off current version -> gate passes (0), then modify tracked file -> gate fails (2)
    client_page = browser.new_page()
    client_page.goto(client_path.as_uri())
    for i in range(4):
        client_page.locator("textarea").nth(i).fill("复验通过")
        client_page.locator(".accepted").nth(i).click()
    r2_receipt = folder / "r2-accepted.json"
    download(client_page, "#download", r2_receipt)
    client_page.close()
    cli("gate", str(r2_receipt), code=0)
    coupons.write_text(
        "def discount(subtotal, rate):\n    if rate <= 0:\n        return 0\n    return min(subtotal, subtotal * rate // 100)\n",
        "utf8",
    )
    cli("gate", str(r2_receipt), code=2)

    # Scenario 4: Rename/reuse AC-03, remove AC-04, add AC-05 -> show diff & alerts, never auto-apply old capture/decision
    plan_v2 = {
        "title": "订单优惠券复验",
        "criteria": [
            {
                "id": "AC-01",
                "title": "负折扣率不应让实付金额增加",
                "kind": "unittest",
                "tests": ["test_coupons.CouponTest.test_negative_rate"],
                "watch": ["coupons.py"],
            },
            {
                "id": "AC-02",
                "title": "结算页单独展示运费",
                "kind": "manual",
                "watch": ["ui.txt"],
            },
            {
                "id": "AC-03",
                "title": "编号复用的新需求标题",
                "kind": "manual",
                "watch": ["ui.txt"],
            },
            {
                "id": "AC-05",
                "title": "新增满减说明浮层",
                "kind": "manual",
                "watch": ["ui.txt"],
            },
        ],
    }
    (repo / "doneack.json").write_text(json.dumps(plan_v2, ensure_ascii=False), "utf8")
    open_report("r3-plan-change.html")
    # Also verify HTML escaping of untrusted previous text in preview
    xss = "</script><img src=x onerror=alert(1)>"
    xss_round = folder / "r1-xss.round.json"
    xss_rows = [dict(row) for row in raw_round["rows"]]
    xss_rows[2]["previous"] = "PRIVATE-RETURN-RENAMED " + xss
    xss_round.write_text(json.dumps({**raw_round, "rows": xss_rows}), "utf8")

    page.click("#moreOps")
    page.set_input_files("#previousRound", xss_round)
    expect(page.locator("#roundRows .roundRow")).to_have_count(5)
    expect(page.locator(".roundAlert")).to_contain_text("PRIVATE-RETURN-RENAMED")
    expect(page.locator(".roundAlert")).to_contain_text("PRIVATE-RETURN-REMOVED")
    expect(page.locator(".roundAlert")).to_contain_text("不能视为已修复")
    expect(page.locator("#modal img")).to_have_count(0)
    page.get_by_text("开始复验", exact=True).click()
    # Board reminder shows deleted/renamed rejected items after confirm and can reopen comparison
    expect(page.locator("#board .roundAlert")).to_contain_text("PRIVATE-RETURN-REMOVED")
    page.click("#openCompare")
    expect(page.locator("#roundRows .roundRow")).to_have_count(5)
    page.locator('#roundRows [data-locate="2"]').click()
    # AC-03 renamed/reused ID -> old observation, photo, decision, and previous NOT auto-applied
    expect(page.locator(".caseId")).to_have_text("AC-03")
    expect(page.locator("#observed")).to_have_value("")
    expect(page.locator("#imageHere img")).to_have_count(0)
    expect(page.locator("#inspector")).not_to_contain_text("PRIVATE-RETURN-RENAMED")
    # Export client page after plan-change round and ensure round alerts never leak
    page.click("#share")
    client_v3 = folder / "r3-client.html"
    client_v3_html = download(page, "#actions button:last-child", client_v3)
    for secret in ["PRIVATE-RETURN-RENAMED", "PRIVATE-RETURN-REMOVED", "不能视为已修复"]:
        assert secret not in client_v3_html, secret

    # Cached display data cannot inject markup, change navigation or erase current notes.
    page.fill("#observed", "保留本轮观察")
    page.evaluate("""() => {
        const saved = JSON.parse(localStorage.getItem(key));
        saved.roundCompare.counts.returned = '<i id="badMetric">99</i>';
        saved.roundCompare.alerts = [null];
        saved.roundCompare.reverifyIds = {};
        saved.roundCompare.rows.forEach(row => row.returnedAlert = false);
        localStorage.setItem(key, JSON.stringify(saved));
    }""")
    page.reload()
    page.click("#handoff")
    page.click("#tabRework")
    expect(page.locator("#reworkDraft")).to_have_value(re.compile("PRIVATE-RETURN-REMOVED"))
    page.click("#close")
    page.click("#openCompare")
    expect(page.locator("#badMetric")).to_have_count(0)
    expect(page.locator("#modal .roundAlert")).to_contain_text("PRIVATE-RETURN-REMOVED")
    page.locator('#roundRows [data-locate="2"]').click()
    expect(page.locator("#observed")).to_have_value("保留本轮观察")
    page.evaluate("""() => {
        const saved = JSON.parse(localStorage.getItem(key));
        saved.roundCompare.rows[0] = null;
        localStorage.setItem(key, JSON.stringify(saved));
    }""")
    page.reload()
    expect(page.locator("#openCompare")).to_have_count(0)
    page.click('[data-item="2"]')
    expect(page.locator("#observed")).to_have_value("保留本轮观察")

    assert not errors, errors
    page.close()
    print("PASS · v0.5 round comparison preview, filters, alerts, cancel/idempotency, privacy and gate")


def multi_round_history(browser, folder):
    """Cover Stage 3 multi-round history, repeat-failure detection, rework limit pause/extension, privacy, and mobile."""
    repo = folder / "多轮历史"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "tests").mkdir()
    coupons = repo / "coupons.py"
    coupons.write_text("def discount(s, r):\n    return s * r // 100\n", "utf8")
    (repo / "tests/test_coupons.py").write_text(
        "import unittest\n"
        "from coupons import discount\n"
        "class T(unittest.TestCase):\n"
        "    def test_neg(self):\n"
        "        self.assertEqual(discount(10000, -10), 0)\n",
        "utf8",
    )
    plan = {
        "title": "多轮复验项目",
        "criteria": [
            {
                "id": "AC-01",
                "title": "负折扣保护",
                "kind": "unittest",
                "tests": ["test_coupons.T.test_neg"],
            },
            {
                "id": "AC-02",
                "title": "人工核对明细",
                "kind": "manual",
            },
        ],
    }
    (repo / "doneack.json").write_text(json.dumps(plan, ensure_ascii=False), "utf8")

    def cli(*args, code=0):
        p = subprocess.run(
            [sys.executable, "-m", "doneack", "-C", str(repo), *args],
            env=dict(os.environ, DONEACK_HOME=str(folder / "private-hist")),
            capture_output=True,
        )
        assert p.returncode == code, (p.stdout, p.stderr)
        return p.stdout

    # Set rework limit to 1 via CLI so we can test limit pause & human extension quickly
    cli("history", "--limit", "1", "--reason", "测试限制 1 轮返工")
    cli("test", "--criterion", "AC-01", "-s", "tests", code=1)

    page = browser.new_page(viewport={"width": 1360, "height": 850})
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def open_report(name):
        out = folder / name
        cli("report", "--no-open", "-o", str(out))
        page.goto(out.as_uri())
        return out

    # Round 1: reject AC-01 and AC-02, save round 1 & export history
    open_report("h-r1.html")
    page.fill("#reason", "PRIVATE-HIST-R1 负折扣失败")
    page.click("#reject")
    page.click('[data-item="1"]')
    page.fill("#reason", "PRIVATE-MANUAL-R1 人工退回第一轮")
    page.click("#reject")
    page.click("#moreOps")
    r1_round = folder / "h-r1.round.json"
    download(page, "#saveRound", r1_round)
    r1_hist = folder / "h-r1.history.json"
    download(page, "#exportHistory", r1_hist)
    page.click("#close")
    # Sync R1 history into Python store so new report carries it
    cli("history", "--import", str(r1_hist))

    # Reload does NOT increase rework count (still 0/1)
    page.reload()
    expect(page.locator("#nHistory")).to_have_text("0/1")

    # Round 2 (rework #1): still failing same test -> repeat failure detected + limit 1/1 reached!
    coupons.write_text("def discount(s, r):\n    return s * r // 100  # untouched fix\n", "utf8")
    cli("test", "--criterion", "AC-01", "-s", "tests", code=1)
    open_report("h-r2.html")
    # Preview & cancel -> does NOT add a rework round!
    page.click("#moreOps")
    page.set_input_files("#previousRound", r1_round)
    page.get_by_text("取消", exact=True).click()
    expect(page.locator("#nHistory")).to_have_text("0/1")
    # Now confirm start re-verification -> rework round 1/1
    page.fill("#observed", "保存失败应保留这条观察")
    page.click("#moreOps")
    page.set_input_files("#previousRound", r1_round)
    expect(page.locator("#roundRepeatWarning")).to_be_visible()
    page.check("#confirmRepeatBypass")
    page.evaluate("""() => {
      window.originalSet = Storage.prototype.setItem;
      Storage.prototype.setItem = () => { throw new Error("quota"); };
    }""")
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#modal")).to_be_visible()
    expect(page.locator("#nHistory")).to_have_text("0/1")
    expect(page.locator("#observed")).to_have_value("保存失败应保留这条观察")
    page.evaluate("() => { Storage.prototype.setItem = window.originalSet; }")
    page.evaluate("""() => {
      const key = historyKeyFor(data.workspace);
      window.oldHistory = localStorage.getItem(key);
      localStorage.setItem(key, JSON.stringify(workspaceHistory) + " ");
    }""")
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#roundSaveError")).to_contain_text("其他窗口")
    expect(page.locator("#observed")).to_have_value("保存失败应保留这条观察")
    page.evaluate("""() => {
      const key = historyKeyFor(data.workspace);
      if (oldHistory === null) localStorage.removeItem(key);
      else localStorage.setItem(key, oldHistory);
    }""")
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#nHistory")).to_have_text("1/1")
    expect(page.locator("#boardPauseBanner")).to_be_visible()
    # Reject AC-02 a second time (consecutive manual rejection)
    page.click('[data-item="1"]')
    page.fill("#observed", "R2 草稿观察")
    page.fill("#reason", "PRIVATE-MANUAL-R2 人工退回第二轮")
    page.click("#reject")

    # Check History view: pause banner, timeline, all 7 filters, per-item tracking, mobile layout
    page.click("#historyTab")
    expect(page.locator("#historyPauseBanner")).to_be_visible()
    expect(page.locator("#historyView")).to_contain_text("确认重复失败")
    expect(page.locator("#historyView")).to_contain_text("test_coupons.T.test_neg")
    page.click('[data-hfilter="repeat_failed"]')
    expect(page.locator("#historyList .historyItem")).to_have_count(2)
    page.click('[data-hid="AC-02"]')
    expect(page.locator("#historyDetail")).to_contain_text("连续人工退回：2 轮")
    page.click('[data-hfilter="all"]')

    # Corrupt & other-workspace history imports rejected without erasing existing draft!
    r2_hist = folder / "h-r2.history.json"
    download(page, "#histExport", r2_hist)
    raw_h = json.loads(r2_hist.read_text("utf8"))
    bad_ws_h = folder / "bad-ws.history.json"
    bad_ws_h.write_text(json.dumps({**raw_h, "workspace": "other-ws"}), "utf8")
    corrupt_h = folder / "corrupt.history.json"
    corrupt_h.write_text("{corrupt", "utf8")
    page.set_input_files("#historyFile", bad_ws_h)
    page.set_input_files("#historyFile", corrupt_h)
    # Re-importing same history is idempotent (still 1/1)
    page.set_input_files("#historyFile", r2_hist)
    expect(page.locator("#nHistory")).to_have_text("1/1")
    # Mobile 375px zero horizontal overflow on #historyView
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1360, "height": 850})
    # Existing board draft preserved intact
    page.click("#boardTab")
    page.click('[data-item="1"]')
    expect(page.locator("#observed")).to_have_value("R2 草稿观察")

    # Save R2 round & sync R2 history into Python
    page.click("#moreOps")
    r2_round = folder / "h-r2.round.json"
    download(page, "#saveRound", r2_round)
    page.click("#close")
    cli("history", "--import", str(r2_hist))

    # Round 3: Fix code & pass test -> evidence ready, awaiting human!
    # Rework limit 1/1 blocks starting a new rework round until explicitly extended!
    coupons.write_text("def discount(s, r):\n    return 0 if r <= 0 else s * r // 100\n", "utf8")
    cli("test", "--criterion", "AC-01", "-s", "tests", code=0)
    open_report("h-r3.html")
    page.click("#moreOps")
    page.set_input_files("#previousRound", r2_round)
    expect(page.locator("#roundLimitBlocked")).to_be_visible()
    page.get_by_text("前往复验历史授权 →", exact=True).click()
    expect(page.locator("#historyView")).to_be_visible()
    # Explicitly extend limit to 3 with traceable reason
    page.click("#histLimit")
    page.fill("#newLimit", "3")
    page.fill("#extendReason", "PRIVATE-EXTEND-REASON 人工授权追加复验")
    page.get_by_text("确认调整", exact=True).click()
    expect(page.locator("#nHistory")).to_have_text("1/3")
    expect(page.locator("#historyView")).to_contain_text("PRIVATE-EXTEND-REASON")

    # Now start rework round 2/3 requires explicit confirmation checkbox when confirmed repeat failure is active!
    page.click("#boardTab")
    page.click("#moreOps")
    page.set_input_files("#previousRound", r2_round)
    expect(page.locator("#roundRepeatWarning")).to_be_hidden()
    page.get_by_text("开始复验", exact=True).click()
    expect(page.locator("#nHistory")).to_have_text("2/3")
    expect(page.locator(".scoreTop b")).to_have_text("0 / 2")

    # Export client acceptance page -> ZERO internal history, stop reasons, or extension reasons!
    page.click("#share")
    c_path = folder / "h-r3-client.html"
    c_html = download(page, "#actions button:last-child", c_path)
    for secret in [
        "PRIVATE-HIST-R1",
        "PRIVATE-MANUAL-R1",
        "PRIVATE-MANUAL-R2",
        "PRIVATE-EXTEND-REASON",
        "doneack-history/1",
        "historyPauseBanner",
        "已达到连续返工上限",
    ]:
        assert secret not in c_html, secret

    # Human signs off all criteria on client page -> gate passes (0)!
    cp = browser.new_page()
    cp.goto(c_path.as_uri())
    for i in range(2):
        cp.locator("textarea").nth(i).fill("全部验证通过")
        cp.locator(".accepted").nth(i).click()
    final_receipt = folder / "h-r3-receipt.json"
    download(cp, "#download", final_receipt)
    cp.close()
    cli("gate", str(final_receipt), code=0)

    # Milestone A: Corrupt localStorage history recovery preserves real draft & never misreports conflict
    hk = page.evaluate("historyKeyFor(data.workspace)")
    dk = page.evaluate("key")
    page.evaluate(
        "([hKey, dKey]) => {"
        "  localStorage.setItem(hKey, '{broken-json');"
        "  localStorage.setItem(dKey, JSON.stringify({done:[],notes:{},annotations:{'AC-02':{decision:'rework',note:'保留说明-A1',evidence:'保留观察-A1',photo:'',previous:''}},goal:'',next:''}));"
        "}",
        [hk, dk],
    )
    page.reload()
    page.locator("#board .criterion", has_text="AC-02").click()
    expect(page.locator("#reason")).to_have_value("保留说明-A1")
    expect(page.locator("#observed")).to_have_value("保留观察-A1")
    page.click("#historyTab")
    expect(page.locator("#historyRecoveryBanner")).to_be_visible()
    expect(page.locator("#historyRecoveryBanner")).to_contain_text("检测到本机复验历史损坏")
    # Attempting save while corrupt must NOT claim multi-window conflict or overwrite raw corrupt data
    page.click("#histSave")
    expect(page.locator("#toast")).to_contain_text("损坏")
    assert "其他窗口" not in page.locator("#toast").inner_text()
    assert page.evaluate("hKey => localStorage.getItem(hKey)", hk) == "{broken-json"
    # Backup raw corrupt record downloads exact raw bytes
    raw_bak = download(page, "#histBackupRaw", folder / "corrupt-bak.txt")
    assert raw_bak == "{broken-json"
    # Rebuild requires explicit confirmation and preserves draft afterwards
    page.click("#histRebuild")
    page.get_by_role("button", name="确认重建历史").click()
    expect(page.locator("#historyRecoveryBanner")).to_be_hidden()
    page.click("#histSave")
    expect(page.locator("#toast")).to_contain_text("已保存本轮摘要")
    page.click("#boardTab")
    page.locator("#board .criterion", has_text="AC-02").click()
    expect(page.locator("#reason")).to_have_value("保留说明-A1")

    # Milestone A: Multi-tab update merges cleanly without losing Tab 1 extension
    mt_ctx = browser.new_context()
    tab1 = mt_ctx.new_page()
    tab2 = mt_ctx.new_page()
    tab1.goto((folder / "h-r3.html").as_uri())
    tab2.goto((folder / "h-r3.html").as_uri())
    tab1.click("#historyTab")
    tab1.click("#histLimit")
    tab1.fill("#newLimit", "4")
    tab1.fill("#extendReason", "标签页1延长至4")
    tab1.get_by_text("确认调整", exact=True).click()
    expect(tab1.locator("#nHistory")).to_have_text("1/4")
    tab2.click("#historyTab")
    tab2.click("#histSave")
    tab1.reload()
    tab1.click("#historyTab")
    expect(tab1.locator("#historyView")).to_contain_text("标签页1延长至4")
    mt_ctx.close()

    # Milestone A: QuotaExceededError must NOT be overwritten by fake success toast
    page.click("#historyTab")
    page.evaluate(
        "() => { window.__s = Storage.prototype.setItem; Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); }; }"
    )
    page.click("#histSave")
    expect(page.locator("#toast")).to_contain_text("存储空间不足")
    assert "已保存本轮摘要" not in page.locator("#toast").inner_text()
    page.evaluate("() => { Storage.prototype.setItem = window.__s; }")

    # Milestone B: Onboarding skip/reopen, Guidance card, collapsible tech details & 7-viewport zero horizontal overflow (320px-1920px)
    page.click("#boardTab")
    expect(page.locator("#onboardingGuide")).to_be_visible()
    page.click("#skipOnboarding")
    expect(page.locator("#onboardingGuide")).to_be_hidden()
    page.click("#help")
    page.get_by_role("button", name="重新显示首次使用引导").click()
    expect(page.locator("#onboardingGuide")).to_be_visible()
    expect(page.locator("#guidanceCard")).to_be_visible()
    expect(page.locator("#guidanceCard")).to_contain_text("说明：当前页面基于生成时的项目快照")
    expect(page.locator("#inspector details.techDetails summary")).to_contain_text("查看技术详情")
    for w, h in [(320, 568), (375, 812), (390, 844), (768, 1024), (1280, 800), (1440, 900), (1920, 1080)]:
        page.set_viewport_size({"width": w, "height": h})
        page.click("#boardTab")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), f"board overflow at {w}px"
        page.click("#historyTab")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), f"history overflow at {w}px"
    page.set_viewport_size({"width": 1360, "height": 850})

    # Milestone C: Unified session archive save/restore, content-based recognition, cancel safety, sync badge & zero customer leak
    page.click("#boardTab")
    page.click("#moreOps")
    sess_path = folder / "renamed-archive.json"
    download(page, "#saveSession", sess_path)
    sess_obj = json.loads(sess_path.read_text("utf8"))
    assert sess_obj["schema"] == "doneack-session/1"
    assert sess_obj["integrity"]["algorithm"] == "sha256"
    # Sync badge honestly reports backup exported
    page.click("#close")
    page.click("#historyTab")
    expect(page.locator("#historySyncBadge")).to_contain_text("已生成本地备份")
    # Unified import recognizes renamed file by content & cancel preserves draft
    page.click("#boardTab")
    page.click("#moreOps")
    page.set_input_files("#unifiedImportFile", sess_path)
    expect(page.locator("#title")).to_contain_text("统一验收存档")
    page.get_by_role("button", name="取消").click()
    page.locator("#board .criterion", has_text="AC-02").click()
    expect(page.locator("#reason")).to_have_value("保留说明-A1")
    # Browser-exported doneack-session/1 imports cleanly into Python CLI (SHA-256 parity!) and tampered fails
    cli("history", "--import", str(sess_path), code=0)
    bad_sess = folder / "tampered.session.json"
    bad_sess.write_text(json.dumps({**sess_obj, "title": "tampered"}, ensure_ascii=False), "utf8")
    cli("history", "--import", str(bad_sess), code=2)
    # A5: Importing history with higher limit prompts human confirmation instead of silently raising limit
    raise_h = folder / "raise-limit.history.json"
    raise_h.write_text(json.dumps({
        "schema": "doneack-history/1",
        "workspace": sess_obj["workspace"],
        "project": "p",
        "limit": 9,
        "extensions": [{"id": "ext-high-9", "time": "2099-01-01T10:00:00Z", "fromLimit": 3, "toLimit": 9, "reason": "外部试图提权至9"}],
        "rounds": [],
    }, ensure_ascii=False), "utf8")
    page.click("#historyTab")
    page.set_input_files("#historyFile", raise_h)
    expect(page.locator("#modal")).to_be_visible()
    expect(page.locator("#body")).to_contain_text("外部试图提权至9")
    page.get_by_role("button", name="仅合并轮次（保持上限 3）").click()
    expect(page.locator("#nHistory")).to_have_text("0/3")
    # Client export contains ZERO session archive markers
    page.click("#boardTab")
    page.click("#share")
    sess_client = download(page, "#actions button:last-child", folder / "c-sess-check.html")
    for leak in ["doneack-session/1", "historySummary", "roundSnapshot", "保留说明-A1"]:
        assert leak not in sess_client, leak

    # Independent manual mode hides #historyTab and continues working cleanly
    page.click("#startNew")
    page.fill("#job", "独立手工检查")
    page.fill("#lines", "检查页面按钮")
    page.get_by_role("button", name="开始验收").click()
    expect(page.locator("#historyTab")).to_be_hidden()

    assert not errors, errors
    page.close()
    print("PASS · v0.5 multi-round history, repeat-failure detection, limit pause/extension, recovery, multi-tab, quota, A5 guard, guidance, onboarding, session archive, 7 viewports, privacy and mobile")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as engine:
        browser = engine.chromium.launch(
            executable_path=os.getenv("CHROMIUM_EXECUTABLE")
        )
        try:
            check(browser, Path(temp))
            git_rounds(browser, Path(temp))
            round_comparison(browser, Path(temp))
            multi_round_history(browser, Path(temp))
        finally:
            browser.close()
