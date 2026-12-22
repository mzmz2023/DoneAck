"""Create the offline sample via the same Git and reporting code as a real project."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doneack import core
from doneack.cli import render

BEFORE = '''"""订单结算，所有金额以分计。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: int


def coupon_discount(subtotal: int, coupon: Coupon) -> int:
    """计算优惠金额。"""
    if subtotal <= 0:
        return 0

    discount = subtotal * coupon.percent // 100
    return discount


def total_due(subtotal: int, coupon: Coupon) -> int:
    return subtotal - coupon_discount(subtotal, coupon)
'''

AFTER = '''"""订单结算，所有金额以分计。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: int
    minimum: int = 0
    max_discount: int | None = None


def coupon_discount(subtotal: int, coupon: Coupon) -> int:
    """达到起用门槛后，按优惠券上限计算抵扣金额。"""
    if subtotal < coupon.minimum or subtotal <= 0:
        return 0

    # TODO: 处理负折扣率
    discount = subtotal * coupon.percent // 100
    if coupon.max_discount is not None:
        discount = min(discount, coupon.max_discount)

    return min(discount, subtotal)


def total_due(subtotal: int, coupon: Coupon) -> int:
    return subtotal - coupon_discount(subtotal, coupon)
'''


def put(root, name, s):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(s, encoding="utf8", newline="\n")


def sample():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "cedar-shop"
        root.mkdir()
        os.environ["DONEACK_HOME"] = str(Path(temp) / "private")

        def git(*args):
            subprocess.run(["git", "-C", str(root), *args], check=True)

        git("init", "-q", "-b", "feat/coupon-limit")
        put(root, ".gitignore", "__pycache__/\n*.pyc\n")
        put(root, "checkout/coupons.py", BEFORE)
        put(
            root,
            "checkout/orders.py",
            """from .coupons import total_due


def order_total(items, coupon):
    amount = sum(items)
    return total_due(amount, coupon)
""",
        )
        put(
            root,
            "config/defaults.json",
            '{\n  "currency": "CNY",\n  "discount": 10\n}\n',
        )
        put(root, "docs/coupons.md", "# 优惠券\n\n订单按整单比例抵扣。\n")
        put(
            root,
            "legacy/discount.py",
            "def discount(price, rate):\n    return price * rate // 100\n",
        )
        plan = {
            "title": "优惠券结算 · 交付验收",
            "criteria": [
                {
                    "id": "AC-01",
                    "feature": "优惠券抵扣",
                    "source": "示例需求 · 单券上限",
                    "steps": ["购买 500 元商品", "使用 15% 的优惠券", "应抵扣 30 元，实付 470 元"],
                    "tests": ["test_coupons.TestCoupon.test_cap"],
                    "kind": "unittest",
                    "title": "单张优惠券最多抵扣 30 元",
                    "how": "先按折扣率计算，再取抵扣额与单券上限中的较小值，最后限制在商品金额以内。",
                    "links": ["checkout/coupons.py", "config/defaults.json", "tests/test_coupons.py"],
                },
                {
                    "id": "AC-02",
                    "feature": "优惠券抵扣",
                    "source": "示例需求 · 起用门槛",
                    "steps": ["选购 149.99 元商品", "尝试用券，应无法抵扣", "再加 1 分钱，应能用券"],
                    "tests": ["test_coupons.TestCoupon.test_threshold"],
                    "kind": "unittest",
                    "title": "商品满 150 元可用券，差 1 分不可用",
                    "how": "用商品小计与以分为单位的门槛比较。核对 14999 和 15000 两个边界值。",
                    "links": ["checkout/coupons.py", "tests/test_coupons.py"],
                },
                {
                    "id": "AC-03",
                    "feature": "优惠券抵扣",
                    "source": "示例需求 · 异常折扣保护",
                    "steps": ["选购 100 元商品", "使用折扣率为 −10% 的券", "应抵扣 0 元，实付仍为 100 元"],
                    "tests": ["test_coupons.TestCoupon.test_negative_rate"],
                    "kind": "unittest",
                    "title": "负折扣率不应让实付金额增加",
                    "how": "检查负折扣率路径。当前计算只限制折扣上限，负抵扣额会让实付金额增加。",
                    "links": ["checkout/coupons.py", "tests/test_coupons.py"],
                },
                {
                    "id": "AC-04",
                    "feature": "结算明细",
                    "source": "示例需求 · 结算页",
                    "steps": ["把商品加入购物车", "选择配送方式并用券", "核对结算页的三行金额"],
                    "kind": "manual",
                    "title": "结算页分别展示商品金额、运费和优惠金额",
                    "how": "订单计算先扣优惠再加运费。金额是否分行展示，还需打开结算页核对。",
                    "links": ["checkout/orders.py"],
                },
            ],
        }
        put(root, "doneack.json", json.dumps(plan, ensure_ascii=False))
        git("add", ".")
        git(
            "-c",
            "user.email=demo@example.invalid",
            "-c",
            "user.name=Demo",
            "commit",
            "-qm",
            "Initial",
        )
        tag = core.snapshot(root, "优惠券改造前")["id"]
        put(root, "checkout/coupons.py", AFTER)
        put(
            root,
            "checkout/orders.py",
            '''from .coupons import total_due


def order_total(items, coupon, shipping=0):
    """运费单独结算，不参与优惠。"""
    amount = sum(items)
    if not coupon:
        return amount + shipping
    return total_due(amount, coupon) + shipping
''',
        )
        put(
            root,
            "config/defaults.json",
            '{\n  "currency": "CNY",\n  "discount": 15,\n  "minimum": 15000,\n  "max_discount": 3000\n}\n',
        )
        put(
            root,
            "docs/coupons.md",
            "# 优惠券\n\n订单满 150 元可用券，运费不计入门槛。\n单张券最多减免 30 元。\n\n## 注意\n\n退款按实际支付金额计算。\n",
        )
        (root / "legacy/discount.py").unlink()
        put(
            root,
            "tests/test_coupons.py",
            """from unittest import TestCase
from checkout.coupons import Coupon, coupon_discount


class TestCoupon(TestCase):
    def test_cap(self):
        coupon = Coupon("MAY", 15, 15000, 3000)
        self.assertEqual(coupon_discount(50000, coupon), 3000)

    def test_threshold(self):
        coupon = Coupon("MAY", 15, 15000, 3000)
        self.assertEqual(coupon_discount(14999, coupon), 0)
        self.assertEqual(coupon_discount(15000, coupon), 2250)

    def test_negative_rate(self):
        coupon = Coupon("INVALID", -10)
        self.assertEqual(coupon_discount(10000, coupon), 0)
""",
        )
        spec = "test_coupons.TestCoupon."
        for n, (case, label) in enumerate(
            [
                ("test_cap", "单张券抵扣上限"),
                ("test_threshold", "起用门槛边界"),
                ("test_negative_rate", "负折扣率保护"),
            ],
            1,
        ):
            code = core.check(
                root,
                [],
                label,
                criterion=f"AC-0{n}",
                unit=("tests", "test*.py", spec + case),
            )
            assert code == (1 if case == "test_negative_rate" else 0)
        data = core.review(root, tag)
        data.update(
            demo=True,
            workspace="demo",
            id="demo-0.3",
            revision="DEMO-030",
            head="6a34d12b",
            fingerprint="0" * 64,
            planDigest="1" * 64,
            time="2026-12-19T12:00:00+09:00",
            detail="演示快照",
            history={
                "schema": "doneack-history/1",
                "workspace": "demo",
                "project": "cedar-shop",
                "limit": 3,
                "extensions": [],
                "rounds": [],
            },
        )
        for n, c in enumerate(reversed(data["checks"]), 1):
            c["time"] = c["end"] = f"2026-12-19T11:5{n}:00+09:00"
            c["id"] = f"demo-{n}"
        for n, row in enumerate(data["criteria"], 1):
            row["evidenceKey"] = f"demo-evidence-{n}"
            if row.get("result"):
                row["result"].update(
                    id=f"demo-{n}", time=f"2026-12-19T11:5{n}:00+09:00"
                )
        return data


if __name__ == "__main__":
    target = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).with_name("DoneAck-Demo.html")
    )
    target.write_bytes(render(sample()))
    print(target.resolve())
