# DoneAck v0.5 质量缺陷跟踪文档

基线提交：`fe1faeb2c05bedf472841081e50d7e142c9bd763`（分支 `feature/v0.5`，已完整合并并整合至 `f19d1e9`）。
独立整改分支：`feature/v0.5-polish`。

> 说明：Codex 评审修复提交 `fe1faeb` 已于 `f19d1e9` 完整合入本分支并保留其全部保护与回归测试（`git merge-base --is-ancestor fe1faeb2c05bedf472841081e50d7e142c9bd763 HEAD` 为真）。

## 严重等级定义

- **P0**：导致误签收、严重数据丢失、重大隐私泄露、破坏被审查项目。
- **P1**：关键流程无法继续、重要验收状态错误、历史错误、人工授权失效。
- **P2**：一般功能缺陷、交互问题、性能问题、兼容性问题。
- **P3**：视觉细节、文案、维护性问题。

## 缺陷跟踪表

| 编号 | 严重等级 | 影响范围 | 复现步骤 | 预期结果 | 实际结果 | 根本原因 | 修复方案 | 对应回归测试 | 修复提交 | 当前状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **BUG-01** | P1 | 多窗口复验历史写入（`doneack/history.js`） | 同时打开同仓库两窗口或同步修改 `localStorage` 后点「开始复验」或保存摘要 | 检出冲突并保留草稿，或通过 `storage` 事件实时同步，绝不静默覆写 | 旧内存直接覆盖 `localStorage` 导致先写窗口的延长记录丢失 | `saveWorkspaceHistory()` 未对比 `localStorage` 当前值与上次读写快照 | 保留 `fe1faeb` 严格写入冲突检测 + `#roundSaveError` 草稿保护，并结合 `storage` 事件实时同步与 7 态状态机 | `tests/browser_smoke.py`（`fe1faeb` 冲突检测 + 多窗口合并）；`tests/report_logic.cjs` | `85221c8` / `f19d1e9` | 已修复（已验证） |
| **BUG-08** | P1 | 浏览器存储配额满告警（`doneack/history.js`、`doneack/board.js`） | 模拟 `localStorage.setItem` 抛出 `QuotaExceededError`，点「保存当前轮次摘要」或「开始复验」 | 保留存储失败告警、保留草稿，不显示虚假成功提示 | 配额警告被成功 `toast` 瞬间覆盖或草稿被覆盖 | `saveWorkspaceHistory()` 未阻断上层写草稿与成功提示 | 统一返回 `{ ok, state, message }`；`showRoundComparison` 任何写入失败都先阻断写草稿并在 `#roundSaveError` 报错 | `tests/browser_smoke.py`（配额满 + `#roundSaveError`） | `85221c8` / `f19d1e9` | 已修复（已验证） |
| **BUG-09** | P1 | 变更失败项定义绕过历史提醒（`doneack/history.py`、`doneack/history.js`） | 上轮 `AC-01`（`unittest`）`failed` + `pending`；修改 `doneack.json` 将其标题与类型改为 `manual` | 标记为 `removed_or_changed` 并保留历史未解决失败提醒 | `lifecycle` 静默重置为 `unverified`，`consecutive_failures` 归 0 | `def_changed` 分支仅检查 `decision == "rework"`，忽略了 `evidenceStatus in ("failed", "incomplete", "stale")` | 将 `def_changed` 与移除项的未解决判定扩展至 `failed`/`incomplete`/`stale`，保留定义变化警告 | `tests/test_history.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-12** | P1 | 缓存损坏后误报多窗口冲突（Codex 复核发现，`doneack/history.js`） | `localStorage` 历史键写入损坏 JSON 后打开报告，再点击保存当前轮次 | 明确区分损坏状态，保留草稿并提供 4 项恢复入口，不得误报多窗口冲突 | `fe1faeb` 中 `historyCache === null !== raw` 误提示「其他窗口已更新历史」 | 未显式区分空/正常/损坏/冲突/配额/禁用/版本不兼容 7 种缓存状态 | 引入 `historyCacheState` 7 态状态机；损坏时保护原始字符串并展示 `#historyRecoveryBanner`（备份原始记录、从备份恢复、重新建立历史、暂不处理） | `tests/browser_smoke.py`（损坏恢复四项操作）；`tests/report_logic.cjs` | `85221c8` / `f19d1e9` | 已修复（已验证） |
| **BUG-13** | P1 | 跨时区时间戳排序与导入提权（Codex 复核发现，`doneack/history.py`、`doneack/history.js`） | 混合 `+08:00` 与 `Z` 合并延长记录；或导入含更高 `limit` 的外部历史文件 | 按真实 UTC 时间稳定排序，无效时间不得覆盖有效授权，外部历史不得静默提高本机上限 | 字符串排序错位；导入含伪造扩展的历史文件可静默提权 | 直接比较字符串且导入未做提权确认 | 两端严格时区解析 `parse_iso_time`/`parseIsoTime` 按 `(epoch, id)` 排序；新增 `inspectHistoryImport` / `inspect_import_file`，浏览器/GUI 弹人工确认，CLI 默认阻断提权 | `tests/test_history.py`；`tests/report_logic.cjs`；`tests/browser_smoke.py` | `85221c8` / `f19d1e9` | 已修复（已验证） |
| **BUG-15** | P1 | 同一秒内连续调整返工上限顺序随机（`doneack/history.py`） | 同一秒内先后执行 `history --limit 3` 与 `history --limit 2`，再合并到空白历史 | 以最后一次调整 `2` 为准 | 因随机 `ext-xxxxxxxx` ID 字典序排序，偶尔回退至旧值 `3` | `extend_limit()` 使用秒级精度 `core.now()`，导致亚秒级连续调整时间戳相同 | 改为微秒精度 UTC ISO 时间戳（匹配 `ISO_TZ_RE` 与 JS `Date.parse`） | `tests/test_history.py` | `3572c55` | 已修复（已验证） |
| **BUG-02** | P2 | 确认重复失败暂停下仍可直接放行复验（`doneack/history.js`、`doneack/board.js`） | 制造同一用例连续两轮失败且上限调至 4；读取 `.round.json` 打开对照预览 | 显式提示已触发重复失败暂停，要求人工勾选确认后方可继续复验 | 未达数字上限时直接显示可点击的主按钮「开始复验」 | `canStartReworkRound()` 仅校验 `reworkUsed >= limit` | 增加 `requiresConfirm` 标记，要求勾选 `#confirmRepeatBypass` 后才允许「开始复验」 | `tests/browser_smoke.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-03** | P2 | 达到 50 轮上限静默丢弃新轮次（`doneack/history.py`、`doneack/history.js`） | 导入含 50 轮历史后追加第 51 轮 | 拒绝静默丢弃并明确提示已达 50 轮上限、建议先备份归档 | 内部 `break` 静默忽略第 51 轮 | `merge_history` / `mergeHistory` 未抛错 | 超 50 轮明确抛错并阻断写入，保留导出备份入口 | `tests/test_history.py`（49/50/51 边界）；`tests/report_logic.cjs` | `85221c8` / `f19d1e9` | 已修复（已验证） |
| **BUG-05** | P2 | 合并超过 20 条调整记录发生静默截断（`doneack/history.py`、`doneack/history.js`） | 合并超过 20 条上限调整记录 | 明确拒绝超限并保证原子性，不写入半份数据 | 截断前 20 条并取截断后末尾作为 `limit` | `merge_history` / `mergeHistory` 未抛错 | 超 20 条明确抛错并阻断写入 | `tests/test_history.py`（19/20/21 边界）；`tests/report_logic.cjs` | `85221c8` / `f19d1e9` | 已修复（已验证） |
| **BUG-14** | P2 | 历史累计返工与当前连续返工混淆（`doneack/history.py`、`doneack/history.js`） | 前一周期全部人工签收（`accepted`）后开启新一轮返工 | 区分历史累计返工与当前连续返工，仅在完整人工签收后重置当前周期 | 始终用全部历史 `rework: true` 计数 | 未定义返工周期结束条件 | 仅当全项同时满足 `decision == "accepted"` 且 `evidenceStatus in ("manual", "ready")` 时关闭旧周期；新增 `totalReworkRounds` / `total_rework_rounds` | `tests/test_history.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-16** | P2 | 768px 平板宽度顶部导航横向溢出（`doneack/report.css`） | 在 768×1024 视口打开 `#board` | 无横向溢出 | `#startNew` 右侧超出 28px（`scrollWidth = 796 > 768`） | `@media (max-width: 970px)` 中的 `#nav` 缺少 `flex-wrap: wrap` | 为 `@media (max-width: 970px)` 的 `#nav` 增加换行规则，并补齐 `320px` 断点 | `tests/browser_smoke.py`（320–1920px 7 视口检查） | `0a09418` / `fbcd76f` | 已修复（已验证） |
| **BUG-17** | P2 | 跨版本恢复 `doneack-session/1` 取消复验前提前合并历史（`doneack/board.js`） | 在不同 `revision` 报告导入 `DoneAck.session.json`，先点确认预览进入复验对照，再点「取消」 | 取消复验对照后历史与草稿均保持原样 | 提前合并了 `historySummary` | `showUnifiedImportPreview` 未延迟合并至「开始复验」确认 | 将候选历史以 `pendingSessionHistory` 传入 `showRoundComparison`，仅在点击「开始复验」时原子写入 | `tests/browser_smoke.py` | `fcee321` | 已修复（已验证） |
| **BUG-18** | P2 | 窄屏移动端在较宽回退中文字体下顶部操作栏横向溢出（`doneack/report.css`） | 在 320px/375px 窄屏与较宽回退字体（如 Linux 无 Noto CJK 时的回退字体）打开报告 | 顶部栏与按钮自动换行，不产生横向滚动条 | `.top` 固定单行且全局 `button { white-space: nowrap }` 导致 `生成客户验收页` 右侧溢出 | C1 文案更清晰但字符更长，窄屏下缺少 `.top` 换行与 `#saveState`/按钮换行兜底 | 为 `@media (max-width: 480px)` 补齐 `.top` `flex-wrap: wrap`、`#saveState` 及窄屏长按钮换行规则 | `tests/browser_smoke.py`（320–1920px 7 视口 + 16px 回退字体检验） | 本轮修复提交 | 已修复（已验证） |
| **BUG-04** | P3 | 上限调整记录默认折叠（`doneack/history.js`） | 调整返工上限后回到历史视图 | 默认可见最近调整记录与原因 | `<details>` 默认折叠 | 模板未加 `open` 属性 | 在存在调整记录时默认展开（`<details ... open>`） | `tests/browser_smoke.py` | `85221c8` | 已修复（已验证） |
| **BUG-06** | P3 | 浏览器实操沙箱聚焦 iframe 后 `Escape` 无法关闭父弹窗（`doneack/board.js`） | 打开「浏览器实操」并点击预览内按钮后按 `Escape` | 明确提示可通过右上角 `×` 退出（保持沙箱隔离） | 无提示，键盘用户易困惑 | 跨源沙箱隔离阻断按键冒泡 | 在沙箱提示中明确说明「提示：焦点在预览区域内时，请点击弹窗右上角 × 关闭。」 | `doneack/board.js` | `0a09418` | 已知限制（已优化提示） |
| **BUG-10** | P3 | `save_history` 使用 `indent=2` 导致体积膨胀（`doneack/history.py`） | 保存接近 2 MiB 的合法紧凑 JSON 历史 | 紧凑写盘，避免缩进膨胀触发自超限 | 实测膨胀 +9.15% | `json.dumps(..., indent=2)` 写入 | 改用紧凑序列化 `separators=(",", ":")` 与 JS `JSON.stringify(clean)` 对齐 | `tests/test_history.py` | `85221c8` | 已修复（已验证） |
| **BUG-11** | P3 | 静态规则覆盖边界（`doneack/hints.py`） | 见项目 D（`fakeMetrics`/`dummyCards`、无事件 HTML 按钮） | 启发式提示，不冒充完整语义检查 | 部分别名未命中 | 正则范围有限 | 在空疑点提示中明确「未发现静态疑点不代表功能已验证，仍需结合测试与实操核实。」 | `tests/test_doneack.py` | `0a09418` | 已知限制（已优化提示） |

## 返工周期与状态转换规则

1. **新周期开始**：项目首次验收（`rework: false`）开启首个周期，不计入返工次数（`reworkUsed = 0`）。
2. **返工复验计数**：仅当用户在对照预览明确确认「开始复验」并产生新的 `(parentId, revision)` 修订时，`reworkUsed` 与 `totalReworkRounds` 均 +1。
3. **不计数的操作**：刷新页面、重生成报告、预览后取消、重复导入同一文件、切换筛选、复制与下载均不增加轮次。
4. **周期结束条件**：仅当某轮记录满足 `outcome == "accepted"`、验收项非空且**每一项**同时满足 `decision == "accepted"` 与 `evidenceStatus in ("manual", "ready")` 时，当前周期正式关闭，`reworkUsed` 归零；`totalReworkRounds` 永久保留。
5. **开启下一周期**：前周期关闭后，新的返工轮次从 `1 / limit` 重新计数，不受已交付旧周期的累计返工数阻塞。
6. **暂停条件**：满足 `reworkUsed >= reworkLimit` 且仍有未解决项，或存在 `confirmed` 重复失败项时触发暂停。
7. **人工授权延长**：达到数字上限须由人工填写原因调整上限（1–20 轮），写入可追溯 `extensions` 记录；导入包含更高上限的外部历史默认阻断静默提权，须人工确认。
8. **历史缺失处理**：缺失历史或旧版无证据键记录统一显式标注「无法判断 / 未知」，绝不虚构历史通过结论，且始终以实时工作区证据为准。
