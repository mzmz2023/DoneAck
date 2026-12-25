# DoneAck v0.5 质量缺陷跟踪文档

基线提交：`0ccb1ab859accf399f840d41410622fd4089f736`（分支 `feature/v0.5`）。  
独立整改分支：`feature/v0.5-polish`。

> 说明：Codex 评审修复提交 `fe1faeb` 当前尚未推送至 GitHub 远端（`git ls-remote origin` 与 GitHub API 均返回不存在），因此本分支基于远端最新 `0ccb1ab` 独立开展修复、测试与优化；**`fe1faeb` 已列为合入 `feature/v0.5` / `main` 前的最终集成阻塞项**。

## 严重等级定义

- **P0**：导致误签收、严重数据丢失、重大隐私泄露。
- **P1**：核心流程阻塞、历史错误、重要功能失效。
- **P2**：交互缺陷、兼容性、性能及易用性问题。
- **P3**：视觉细节、文案、低优先级优化。

## 缺陷跟踪表

| 编号 | 严重等级 | 影响范围 | 复现步骤 | 预期结果 | 实际结果 | 根本原因 | 修复方案 | 对应回归测试 | 修复提交 | 当前状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **BUG-01** | P1 | 多窗口复验历史写入（`doneack/history.js`） | 同时打开同仓库 `rep_a.html` 与 `rep_b.html`；A 页延长上限 4→5；B 页点「保存当前轮次摘要」；刷新 A 页 | 保留 A 页最新延长记录，不静默覆写 | B 页旧内存直接覆盖 `localStorage`，A 页刷新后上限回退至 4 | `saveWorkspaceHistory()` 未先对比 `localStorage` 当前值与上次读写快照 | 记录 `lastWrittenHistoryRaw` 并监听 `storage` 事件；写入前重新读取并幂等合并最新有效缓存；发生冲突/损坏时拒绝静默覆盖并提示 | `tests/browser_smoke.py`（多窗口冲突与合并）；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-08** | P1 | 浏览器存储配额满告警（`doneack/history.js`） | 模拟 `localStorage.setItem` 抛出 `QuotaExceededError`，在「复验历史」点击「保存当前轮次摘要」 | 保留存储失败告警，不显示虚假成功提示 | 配额警告被 `#histSave.onclick` 中的成功 `toast` 瞬间覆盖 | `saveWorkspaceHistory()` 无返回值，调用方无条件弹出成功提示 | `saveWorkspaceHistory()` 返回 `{ ok, state, message }` 并区分 7 种缓存状态；写入失败时绝不弹成功提示、绝不清空批注 | `tests/browser_smoke.py`（`QuotaExceededError` 场景） | `85221c8` | 已修复（已验证） |
| **BUG-09** | P1 | 变更失败项定义绕过历史提醒（`doneack/history.py`、`doneack/history.js`） | 上轮 `AC-01`（`unittest`）`failed` + `pending`；修改 `doneack.json` 将其标题与类型改为 `manual` | 标记为 `removed_or_changed` 并保留历史未解决失败提醒 | `lifecycle` 静默重置为 `unverified`，`consecutive_failures` 归 0 | `def_changed` 分支仅检查 `decision == "rework"`，忽略了 `evidenceStatus in ("failed", "incomplete", "stale")` | 将 `def_changed` 与移除项的未解决判定扩展至 `failed`/`incomplete`/`stale`，保留定义变化警告 | `tests/test_history.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-12** | P1 | 缓存损坏后误报多窗口冲突（Codex 复核发现，`doneack/history.js`） | `localStorage` 历史键写入损坏 JSON 后打开报告，再点击保存当前轮次 | 明确区分损坏状态，保留草稿并提示恢复选项，不能误报多窗口冲突 | 误提示「其他窗口已更新历史，请保留草稿并刷新后重试」 | 未显式区分空/正常/损坏/冲突/配额/禁用/版本不兼容 7 种缓存状态 | 引入 `historyCacheState` 7 态状态机；损坏时保护原始字符串并展示恢复横幅（备份原始记录、从备份恢复、重新建立历史、暂不处理） | `tests/browser_smoke.py`（损坏恢复四项操作）；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-13** | P1 | 跨时区时间戳排序与无授权提权（Codex 复核发现，`doneack/history.py`、`doneack/history.js`） | 混合 `+08:00` 与 `Z` 时间戳合并延长记录，或导入无扩展记录却提高 `limit` 的历史文件 | 按真实 UTC 时间稳定排序，无效时间不得覆盖有效授权，无审计记录不得提高本机上限 | 字符串字典序比较导致 `10:00+08:00`（`02:00Z`）被错误排在 `05:00Z` 之后，且无审计历史可能覆盖上限 | 直接按 ISO 字符串排序，且空时间与非法时间未做隔离校验 | 两端新增严格时区解析 `parse_iso_time`/`parseIsoTime`；按 `(epoch, id)` 排序；无效时间不覆盖有效授权；导入无有效扩展记录不得静默提高上限 | `tests/test_history.py`；`tests/report_logic.cjs`（含共享合成夹具一致性校验） | `85221c8` | 已修复（已验证） |
| **BUG-15** | P1 | 同一秒内连续调整返工上限顺序随机（`doneack/history.py`） | 同一秒内先后执行 `history --limit 3` 与 `history --limit 2`，再合并到空白历史 | 以最后一次调整 `2` 为准 | 因随机 `ext-xxxxxxxx` ID 字典序排序，偶尔回退至旧值 `3` | `extend_limit()` 使用秒级精度 `core.now()`，导致亚秒级连续调整时间戳相同 | 改为微秒精度 UTC ISO 时间戳（匹配 `ISO_TZ_RE` 与 JS `Date.parse`） | `tests/test_history.py`（`test_validation_merge_cli_and_corrupt_recovery`） | Milestone C | 已修复（已验证） |
| **BUG-02** | P2 | 确认重复失败暂停下仍可直接放行复验（`doneack/history.js`、`doneack/board.js`） | 制造同一用例连续两轮失败且将上限调至 4；读取 `.round.json` 打开对照预览 | 显式提示已触发重复失败暂停，要求人工勾选确认后方可继续复验 | 未达数字上限时直接显示可点击的主按钮「开始复验」 | `canStartReworkRound()` 仅校验 `reworkUsed >= limit` | 增加 `requiresConfirm` 标记，在对照预览显示警告并要求勾选 `#confirmRepeatBypass` 后才启用「开始复验」 | `tests/browser_smoke.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-03** | P2 | 达到 50 轮上限静默丢弃新轮次（`doneack/history.py`、`doneack/history.js`） | 导入含 50 轮的历史，点击「保存当前轮次摘要」或调用 `merge_history` 追加第 51 轮 | 拒绝静默丢弃并明确提示已达 50 轮上限、建议先备份归档 | 内部 `break` 静默忽略第 51 轮，浏览器仍提示已保存 | `merge_history` / `mergeHistory` 未在超限处抛出错误 | 超出 `MAX_ROUNDS`（50）时明确抛错；保留完整导出备份入口，不自动删除旧记录 | `tests/test_history.py`；`tests/report_logic.cjs`；`tests/browser_smoke.py` | `85221c8` | 已修复（已验证） |
| **BUG-05** | P2 | 合并超过 20 条调整记录发生静默截断（`doneack/history.py`、`doneack/history.js`） | 合并分别含 15 条和 10 条调整记录的两份历史 | 明确拒绝超限并提示先导出归档，避免静默丢失最新授权 | 截断前 20 条并取截断后末尾作为 `limit` | `merge_history` / `mergeHistory` 未在扩展超限处抛错 | 超出 `MAX_EXTENSIONS`（20）时明确抛错，保证原子性（失败不写入半份数据） | `tests/test_history.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-14** | P2 | 历史累计返工与当前连续返工混淆（`doneack/history.py`、`doneack/history.js`） | 前一周期通过人工全部签收（`accepted`）后开启新一轮返工 | 区分历史累计返工次数与当前连续返工次数，仅在完整人工签收后重置当前周期 | 始终用全部历史 `rework: true` 计数，已结束周期会误占新周期额度 | 未定义返工周期结束条件 | 仅当某轮 `outcome == "accepted"` 且全项满足 `decision == "accepted"` 且实时/记录证据合法时关闭旧周期；新增 `totalReworkRounds` / `total_rework_rounds` 区分两者 | `tests/test_history.py`；`tests/report_logic.cjs` | `85221c8` | 已修复（已验证） |
| **BUG-16** | P2 | 768px 平板宽度顶部导航横向溢出（`doneack/report.css`） | 在 768×1024 视口打开 `#board` | 无横向溢出 | `#startNew` 右侧超出 28px（`scrollWidth = 796 > 768`） | `@media (max-width: 970px)` 中的 `#nav` 缺少 `flex-wrap: wrap` | 为 `@media (max-width: 970px)` 的 `#nav` 增加 `flex-wrap: wrap; row-gap: 4px;` 并缩小间距至 `14px` | `tests/browser_smoke.py`（6 视口 375–1920px 检查） | `0a09418` | 已修复（已验证） |
| **BUG-04** | P3 | 上限调整记录默认折叠（`doneack/history.js`） | 调整返工上限后回到历史视图 | 默认可见最近调整记录与原因 | `<details>` 默认折叠，需多点一次 | 模板未加 `open` 属性 | 在存在调整记录时默认展开最近记录面板（`<details ... open>`） | `tests/browser_smoke.py` | `85221c8` | 已修复（已验证） |
| **BUG-06** | P3 | 浏览器实操沙箱聚焦 iframe 后 `Escape` 无法关闭父弹窗（`doneack/board.js`） | 打开「浏览器实操」并点击预览网页内按钮后按 `Escape` | 明确提示可通过右上角关闭按钮退出（不削弱沙箱隔离） | 无提示，键盘用户易困惑 | 跨源沙箱 `iframe` 隔离机制阻断按键冒泡至父窗口 | 在沙箱提示文案中明确说明「提示：焦点在预览区域内时，请点击弹窗右上角 × 关闭。」；保持沙箱零通信桥接安全边界 | `doneack/board.js` 文案与人工核验 | `0a09418` | 已知限制（已优化提示） |
| **BUG-10** | P3 | `save_history` 使用 `indent=2` 导致体积膨胀（`doneack/history.py`） | 保存接近 2 MiB 的合法紧凑 JSON 历史 | 避免因格式化缩进导致写盘时自我超限 | 实测 `2,174,686 B` 膨胀至 `2,373,710 B`（+9.15%） | `json.dumps(..., indent=2)` 写入 | 改用紧凑序列化 `separators=(",", ":")` 与 `core.write_json` 一致 | `tests/test_history.py` | `85221c8` | 已修复（已验证） |
| **BUG-11** | P3 | 静态规则覆盖边界（`doneack/hints.py`） | 见项目 D（`fakeMetrics`/`dummyCards`、`{status:'ok'}`、无 JS 事件 HTML 按钮） | 规则为启发式提示，不冒充完整语义检查 | 部分别名未命中 | 正则规则范围有限 | 保持启发式边界，并在空疑点提示中明确「规则未发现静态疑点，这不代表功能已验证，仍需结合测试与实操核实。」 | `tests/test_doneack.py` 与界面提示 | `0a09418` | 已知限制（已优化提示） |

## 返工周期定义

- **周期开始**：首次验收（`rework: false`）不计入返工次数；用户在对照预览确认「开始复验」并产生新的 `(parentId, revision)` 修订时，进入当前返工周期并记为第 1 次返工。
- **周期累计**：每次经用户确认的新返工复验使当前连续返工次数 `reworkUsed` 与历史累计返工次数 `totalReworkRounds` 均 +1。刷新页面、重生成报告、取消预览、重复导入或仅查看均不增加次数。
- **周期结束与重新开始**：仅当某轮记录满足 `outcome == "accepted"`、验收项非空且**每一项**均同时满足 `decision == "accepted"` 与 `evidenceStatus in ("manual", "ready")` 时，当前返工周期正式关闭，`reworkUsed` 归零；`totalReworkRounds` 持续保留用于历史追溯。无法伪造半完成轮次来清零当前连续返工次数。
- **暂停与恢复**：当 `reworkUsed >= reworkLimit` 且仍有未解决项，或存在 `confirmed` 重复失败项时触发暂停。达到数字上限须由人工填写原因调整上限方可继续；存在确认重复失败但未超数字上限时，须人工勾选二次确认。
