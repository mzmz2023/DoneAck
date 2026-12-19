# 开发队列

当前基线包含离线验收页、Git 快照与差异、命令与 unittest 记录、JSON 回执和 Markdown 交接。

## 0.1.0rc1 已实现

1. 运行 `python tests/browser_smoke.py`，用临时 Git 仓库验证退回、复验、签收和代码变化后的 gate。需要 Playwright 和 Chromium，也可设置 CHROMIUM_EXECUTABLE 指向本机 Edge。
2. 两种模式均可开始复验。上轮退回原因仅供内部参考，所有验收决定重新填写。
3. Windows 下运行 `python -m unittest discover -s tests -k windows_launcher -v`，用临时数据目录、中文路径和精简 PATH 验证启动菜单和缺少 Python 时的提示。

## 0.1.0rc2 桌面工作台

在有桌面和 Tkinter 的环境中运行 `python tests/gui_smoke.py`。测试在临时目录中创建 Git 仓库，操作清单编辑器、快照、检查、历史报告和回执复核。浏览器渲染和客户页仍由 `tests/browser_smoke.py` 覆盖。

## 正式发布前

- 在全新 Windows 账户中手动双击 Start.cmd，验证工作台、选择 Git 目录和拖入中文路径。未安装 Python 时直接打开 examples/DoneAck-Demo.html 验证独立验收。
- 邀请新用户分别试用网页改版的截图验收、订单边界测试失败后的复验、前端构建通过后的交付。观察能否独立导出客户页、收回意见并复验。仅收集用户主动提交的脱敏反馈。
- 复核 Windows 和 Linux 的持续集成结果，由项目负责人确认版本与发布范围。

## 暂缓

账号、云同步、团队管理和计费保持空白。待真实用户提出反复出现的协作需求后再评估。
