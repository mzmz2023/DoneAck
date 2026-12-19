"""Optional real-browser acceptance round trip. Run from the repository root."""

import os
import re
import json
import tempfile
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
    page.goto(Path("examples/DoneAck-Demo.html").resolve().as_uri())
    expect(page.locator(".criterion")).to_have_count(4)
    page.locator('[data-item="2"]').click()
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
    assert not errors, errors
    print(
        "PASS · offline client, photo, privacy, receipt, invalidation, draft, Markdown, mobile layout"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as engine:
        browser = engine.chromium.launch(
            executable_path=os.getenv("CHROMIUM_EXECUTABLE")
        )
        try:
            check(browser, Path(temp))
        finally:
            browser.close()
