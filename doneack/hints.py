"""Bounded, advisory review hints. Never include source fragments in the index."""

import re

COMMON = (
    (r"(?:^|\s)(?:#|//|/\*+|\*|<!--|--)\s*(?:TODO|FIXME|未实现|待实现)\b",
     "待办标记", "确认是否涉及本次交付，按需求实际走一遍此分支。"),
    (r"\b(?:raise\s+NotImplementedError|throw\s+(?:new\s+)?NotImplementedException)\b",
     "尚未实现的分支", "确认调用方是否会进入占位分支。"),
    (r"(?:\bcatch\s*(?:\([^)]*\)\s*)?\{\s*\}|\bexcept\b[^:]*:\s*pass\s*$)",
     "忽略异常", "模拟失败，检查错误提示和数据是否保留。"),
    (r"(?:=>|\bfunction\s*\w*\s*\([^)]*\))\s*\{\s*\}",
     "空回调", "触发对应操作，核对界面和数据是否改变。"),
    (r"^\s*(?:async\s+)?def\s+\w+\s*\([^)]*\)[^:]*:\s*(?:pass|\.\.\.)\s*$",
     "空函数", "检查实际调用结果，确认是否有具体实现。"),
)
IMPLEMENTATION = (
    (r"\b(?:mock|fake|sample|demo)(?:Data|Response|Users|Orders|_data|_response)\s*=",
     "疑似示例数据", "切换输入或账户，确认使用了真实的数据来源。"),
    (r"""\breturn\s+\{\s*['"]?(?:success|ok)['"]?\s*:\s*(?:true|True)\s*[,}]""",
     "固定返回成功", "尝试无效输入，检查失败时是否仍显示成功。"),
)
TESTS = (
    (r"\b(?:assert\s+True\b|assertTrue\(\s*True\s*\)|expect\(\s*true\s*\)\.toBe\(\s*true\s*\))",
     "恒真断言", "让实际结果偏离预期，确认测试会失败。"),
    (r"@(?:unittest\.)?(?:skip|expectedFailure)\b|\b(?:it|test|describe)\.skip\s*\(",
     "跳过或预期失败", "核实本次验收需要的行为是否真的执行。"),
)
RULES = {test: [(re.compile(p), title, action)
                for p, title, action in COMMON + (TESTS if test else IMPLEMENTATION)]
         for test in (True, False)}


def scan(lines, test):
    findings = []
    for line, text in enumerate(lines, 1):
        if len(text) > 1000:
            continue
        if text.strip() in ("pass", "...") and line > 1:
            prior = lines[line - 2].strip()
            if prior.startswith(("def ", "async def ", "except")) and prior.endswith(":"):
                findings.append(dict(line=line, title="空处理分支", advice="核对调用结果和出错时的反馈。"))
        for pattern, title, advice in RULES[test]:
            if pattern.search(text):
                findings.append(dict(line=line, title=title, advice=advice))
                break
        if len(findings) >= 8:
            break
    return findings


def removed_assertions(rows):
    counts = [r for r in rows if r[0] in ("-", "+") and
              re.search(r"\b(?:assert\w*|expect)\b", r[-1])]
    removed = [r for r in counts if r[0] == "-"]
    if len(removed) * 2 > len(counts):
        return dict(line=removed[0][1], old=True, title="测试断言行减少",
                    advice="比较原文件与当前测试，确认边界条件仍被验证。")
