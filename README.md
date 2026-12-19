# DoneAck
AI says Done. You say ACK. An offline-first verification and acceptance tool for AI-generated software, with Git diffs, test evidence and human sign-off.

**0.1.0rc2 候选版 · 中文桌面工作台 · 本地运行 · 无需模型密钥**

## 选择使用方式

| 你想做什么 | 下载 | 解压后启动 |
| --- | --- | --- |
| 自己审查代码、查看截图、签收与返工 | [下载桌面版 ZIP](https://github.com/mzmz2023/DoneAck/raw/refs/heads/main/downloads/DoneAck-Desktop.zip) | 双击 `Start.cmd`，无需 Agent |
| 让 Agent 通过 MCP 或 Skill 核对证据、生成报告 | [下载 Agent 版 ZIP](https://github.com/mzmz2023/DoneAck/raw/refs/heads/main/downloads/DoneAck-Agent.zip) | 双击 `agent/Start-Agent.cmd`，无需运行桌面版 |

两个包可以独立使用。Git 验收需要 Python 3.10+ 和 Git 2.31+。Windows 图形入口需要 Tcl/Tk。Agent 版按需部署，不会自动安装技能或修改配置。[查看 MCP 和 Skill 接入说明](https://github.com/mzmz2023/DoneAck/blob/main/agent/README.md)

AI 改完了优惠券逻辑。满 150 元能用券，差 1 分还能用吗？负折扣率会让实付金额变高吗？DoneAck 把这些问题列成验收项，展示对应的检查结果，让验收人逐条接受或退回。

## 先用一分钟试试

1. [下载单文件演示](https://github.com/mzmz2023/DoneAck/raw/refs/heads/main/examples/DoneAck-Demo.html)，保存为 HTML，用桌面浏览器打开。也可以下载仓库 ZIP 后打开 `examples/DoneAck-Demo.html`。
2. 选中第三项。示例故意保留了一项失败测试，页面会阻止接受。写下复现步骤，点「退回修改」，再打开「交接单」。
3. 点「新建验收」，粘贴自己的需求，每行一条。添加观察记录和截图，点「导出验收页」。对方可离线填写、下载 JSON 回执并发回。你在「回执与清单」中导入即可。

**开发报告含源码。** 给客户发送单独导出的验收页，发送前检查截图和文字。独立草稿可另存到本机。浏览器清理数据或移动 HTML 可能导致本地批注不可见。

## 用桌面工作台完成验收

Windows 解压完整目录后双击 `Start.cmd`，也可以把 Git 项目文件夹拖到它上面。需要 Python 3.10+（带 Tcl/Tk），审查仓库还需要 Git 2.31+。已安装 Python 包时可运行 `doneack-gui`，源码目录可运行 `python -m doneack gui`。纯人工验收可直接打开 `examples/DoneAck-Demo.html`，无需安装 Python。

| 工作区 | 可以完成的操作 |
| --- | --- |
| 工作台 | 打开或切换项目，查看变更文件数、证据状态，进入独立人工验收 |
| 验收清单 | 添加或编辑人工、Python 测试与命令检查项，创建清单。已有清单只可另存至项目外 |
| 任务快照 | 修改前保存任务起点，修改后选择快照与当前文件对比 |
| 执行检查 | 选择关联项，确认后运行可信的测试或非交互命令，查看退出码和输出 |
| 审查报告 | 从 HEAD、提交或分支生成本地报告，重新打开历史报告 |
| 回执复核 | 选择 Git 验收回执，重新读取工作区并检查每项决定与证据 |

在外部改动文件后点击「刷新」。双击列表行可查看详情或编辑清单项。离线报告会在默认浏览器打开，代码差异、截图、批注、客户页导出与返工复验都在报告中完成。历史报告保留生成时的状态。

命令检查支持直接运行程序，如 `npm run build`。路径含空格时请加双引号，建议使用正斜杠。命令不通过交互式终端执行，不支持管道和重定向。只在信任的仓库中运行已核实的命令。

## 使用命令行

在本仓库根目录运行，`../my-app` 换成待审仓库路径。原交互菜单可用 `python -m doneack menu` 打开。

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

## 收到退回意见后

1. 在发出验收页的开发报告中打开「回执与清单」，导入客户的 JSON，核对后应用。用「交接单」导出返工任务。
2. **Git 项目**选择「保存本轮记录」，把 `DoneAck.round.json` 放在仓库外。修复后重跑相关检查并生成新报告，在「回执与清单」中选择「读取上轮记录」→「开始复验」。**独立验收**先保存草稿，再选「新一轮验收」。
3. 查看标有「上轮退回」的条目。核对保留的观察和截图，补充新的证据，重新导出客户页。所有条目都需要再次确认。
4. 收到新回执后导入。Git 项目再用 `gate` 校验当前代码，退出码 0 表示通过，1 表示还有阻塞项，2 表示输入错误或版本不符。

仅向验收人发送「导出验收页」生成的 HTML。开发报告、草稿、复验文件和交接单供内部使用。请只读取自己保存的复验文件。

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
