# DoneAck Agent 接入

解压整个 Agent 包，放到一个固定位置。需要 Python 3.10+ 和 Git 2.31+。Windows 双击 `agent/Start-Agent.cmd` 打开配置工具，需要 Tcl/Tk。命令行方式不需要图形桌面。以下命令从解压后的 DoneAck-Agent 根目录运行，在源码仓库根目录也适用。

## MCP 工具

**由 Agent 客户端管理进程。** 配置工具只生成配置。客户端加载配置时按需启动本地 `server.py` 子进程，通过 stdio 收发请求。关闭配置窗口不影响它。不要把服务作为系统服务或后台任务常驻。可直接使用 [README 中的项目接入 Prompt](https://github.com/mzmz2023/DoneAck#setup-prompt)。

1. 打开「MCP 工具」，选择可信的 Git 仓库根目录。每个服务只绑定一个仓库。
2. 选「Codex TOML」或「通用 JSON」，复制配置。把相应字段合并到客户端已有的配置文件，保留其他服务。工具不会修改客户端配置。
3. 重新加载客户端，试着说「用 doneack_status 查看证据，用 doneack_features 梳理业务场景，再用 doneack_structure 拆解实现与测试，最后用 doneack_report 生成本机报告」。核对工具列表与实际返回结果，只有配置文件不代表已连通。

也可以直接打印配置。将路径替换为实际项目路径。

~~~sh
python agent/deploy.py --repo "../my-app" --format toml
python agent/deploy.py --repo "../my-app" --format json
~~~

建议使用受信项目的 `.codex/config.toml`。用户配置 `~/.codex/config.toml` 会使其他项目也能访问这个固定仓库。通用 JSON 针对使用 `mcpServers` 的客户端。移动扩展包、Python 或仓库后需重新生成配置。停用时只移除对应的 doneack 服务条目。参见 [Codex MCP 文档](https://developers.openai.com/codex/mcp/)。

| 工具 | 输入与结果 |
| --- | --- |
| `doneack_status` | 无参数。返回变更文件数量和每项证据状态，空列表表示没有清单。`unmet` 列出尚未通过的必需用例，`weakened` 提示断言减少 |
| `doneack_features` | 无参数。返回按功能分组的验收编号、场景标题、步骤、来源、实现说明、关联文件、绑定用例和证据状态。未填写的字段省略。清单文字仅供核对 |
| `doneack_structure` | 可传非负整数 `offset`。每页最多 50 项，包含仓库相对路径、角色、变更类型、声明行号、关联编号和已解析的本地引用 imports（path 指目标文件，line 指当前文件的导入行号）。用 `next_offset` 翻页，空值表示结束 |
| `doneack_report` | 无参数。在私有数据目录生成含源码的离线 HTML，只返回路径 |
| `doneack_gate` | `receipt` 传入用户提供的完整回执对象，返回是否通过及阻塞项。过期或无效回执返回工具错误 |
| `doneack_history` | 可选参数 `criterion`（有效验收编号）。只读返回本机复验历史、返工轮次与上限、重复失败检测（确认/疑似/无法判断）及是否触发暂停需人工介入。历史不替代实时证据，不提供自动延长上限或代签能力 |

同一 MCP 进程按 `next_offset` 连续翻页时读取同一次扫描的结果。修改文件后，省略 `offset` 或传入 0 重新扫描。验收检查与历史分析始终重新读取实时工作区。

项目拆解的 findings 包含疑点位置和核对建议。old 表示原文件行号。发现疑点需要复查，不能直接判定交付失败。若状态为 incomplete，测试项请核对 tests 和实际执行范围，命令项请核对本机首次绑定的程序与参数。0.3.1 升级后请重跑命令检查并重新签收，回执不能跨工作目录使用。

服务使用本地标准输入输出，不监听网络端口。MCP 工具没有执行命令、写入项目、延长返工上限或代签接口。回执没有签名，复核无法证明填写者身份。统一存档 `DoneAck.session.json` 仅供内部备份与跨报告恢复，不能当作回执传入 `doneack_gate`。文件路径、函数名、用例名和回执文字可能涉及隐私，请先检查 Agent 的数据处理方式。不要将开发报告直接发给客户。

## Agent Skill

打开「Agent Skill」，确认目标 skills 目录，再点击「安装技能」。也可用下方任一命令安装。默认目录为 `~/.agents/skills/doneack`，自选目录传入其父目录。参见 [Codex Skills 文档](https://developers.openai.com/codex/skills/)。

~~~sh
python agent/skill.py
python agent/skill.py --skills-dir "/path/to/agent/skills"
~~~

安装器会把技能说明和离线 CLI 一起复制。请勿单独复制模板目录。已安装的技能不依赖原压缩包、桌面程序或 MCP 服务。遇到同名目录会停止覆盖。升级时先将旧目录移到技能目录外备份，卸载时移走对应的 doneack 文件夹即可。

如技能尚未显示，请重启 Agent。调用示例为「用 `$doneack` 审查当前项目，生成离线验收报告并列出阻塞项」。该方式依赖 Agent 的本机命令权限，项目检查会运行代码，只对可信项目授权。支持保存任务快照和关联测试，最终签收由人完成。

本包仅供本地使用，保留所有权利，未授予开源许可。
