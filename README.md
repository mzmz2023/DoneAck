# DoneAck
AI says Done. You say ACK. An offline-first verification and acceptance tool for AI-generated software, with Git diffs, test evidence and human sign-off.

**开发预览版 · 本地运行 · 无需模型密钥**

AI 改完了优惠券逻辑。满 150 元能用券，差 1 分还能用吗？负折扣率会让实付金额变高吗？DoneAck 把这些问题列成验收项，展示对应的检查结果，让验收人逐条接受或退回。

## 先用一分钟试试

1. [下载单文件演示](https://github.com/mzmz2023/DoneAck/raw/refs/heads/main/examples/DoneAck-Demo.html)，保存为 HTML，用桌面浏览器打开。也可以下载仓库 ZIP 后打开 `examples/DoneAck-Demo.html`。
2. 选中第三项。示例故意保留了一项失败测试，页面会阻止接受。写下复现步骤，点「退回修改」，再打开「交接单」。
3. 点「新建验收」，粘贴自己的需求，每行一条。添加观察记录和截图，点「导出验收页」。对方可离线填写、下载 JSON 回执并发回。你在「回执与清单」中导入即可。

**开发报告含源码。** 给客户发送单独导出的验收页，发送前检查截图和文字。独立草稿可另存到本机。浏览器清理数据或移动 HTML 可能导致本地批注不可见。

## 审查真实 Git 项目

需要 Python 3.10+ 和 Git 2.31+。在本仓库根目录运行，`../my-app` 换成待审仓库路径。Windows 也可以双击 `Start.cmd`。

~~~sh
python -m doneack -C ../my-app report
~~~

也可以先保存任务起点，等编程助手完成改动后再与快照比较。

~~~sh
python -m doneack -C ../my-app init
# 编辑目标仓库的 doneack.json，约定验收标准
python -m doneack -C ../my-app snapshot "开始修改"
# 完成修改后，在信任的项目里执行与 AC-02 相关的测试
python -m doneack -C ../my-app test --criterion AC-02 -s tests
python -m doneack -C ../my-app report --base latest
# 把收到的回执保存在目标仓库之外
python -m doneack -C ../my-app gate ../DoneAck.review.json
~~~

`init` 会创建清单，已有文件不会被覆盖。`test` 和 `check` 会执行本机代码，请先确认项目和命令可信。运行 `python -m pip install .` 后可用 `doneack` 替代 `python -m doneack`。

## 判定规则

| 类型 | 接受之前需要什么 |
| --- | --- |
| manual | 验收人实际检查并填写说明 |
| command | 关联命令返回 0，证据仍有效，验收人确认 |
| unittest | 至少一个有效用例，整次执行成功，证据仍有效，验收人确认 |

每次重新生成报告时重新判断证据。回执仅记录填写者的决定，无法证明身份、测试质量或全部需求已实现。工具本身不调用 AI 服务。

[工作原理和限制](docs/architecture.md) · [Codex 协作指南](AGENTS.md) · [后续任务](docs/roadmap.md) · [反馈问题](https://github.com/mzmz2023/DoneAck/issues)

## 权利说明

当前仓库公开展示，保留所有权利，暂未授予开源许可。
