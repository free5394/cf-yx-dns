# docs/review.md 审核与代码修复计划

- 评审基线：`c571466`（当前 HEAD）
- 生成日期：2026-12-01
- 输入文档：`docs/review.md`（36,573 bytes，608 行，未跟踪）
- 范围决定：Q1=B，只修代码；`docs/review.md` 保持原样，不修改源码，本轮只交付计划。
- 资源模型：单维护者，每天约 2 小时；P0 2 个工作日、P1 1 周、P2 2 周、P3 30 天。
- 基线验证：`uv run pytest -q` 为 112 passed；`uv run ruff check .` 为 All checks passed；`git status --porcelain` 仅 `?? docs/review.md`。

## 0. 核验结论摘要

| 指标 | 数量 |
| --- | --- |
| review 条目总数 | 43 |
| 成立 | 32 |
| 部分成立 | 7 |
| 不成立 | 2 |
| 与 ADR/GLOSSARY 冲突，需产品确认 | 1 |
| 需补证 | 1 |
| 进入代码修复 backlog | 40 个检查项（其中 1 个为验证任务；39 个为代码/配置改动） |

**结论：** `docs/review.md` 是一份有用的初筛清单，但不能直接当施工单。它把 3 个 high 中的 `#42` 建立在未验证的假设上，把 `#26` 这种与既有 ADR 冲突的设计选择当成 bug，还误报了 `#1` 与 `#28`；Project Summary 也有计数和事实错误。本计划以“运行时行为 → 源码与测试 → ADR/GLOSSARY”为准，逐条重判后再排期。

### 状态定义

| 状态 | 含义 | 处置 |
| --- | --- | --- |
| 成立 | 描述与当前代码/运行事实一致，风险真实存在 | 进入修复 backlog |
| 部分成立 | 核心风险存在，但描述、严重度或修复建议需修正 | 按修正后的范围进入 backlog |
| 不成立 | 前提错误或不可复现 | 不安排代码修改 |
| 与 ADR/GLOSSARY 冲突 | 按当前领域设计不是 bug | 进入需求确认，不按 bug 修 |
| 需补证 | 缺少一手证据，无法判断 | 先做验证任务，再决定是否改代码 |

## 1. 审核文档自身的问题

这些问题不进入代码 backlog，但会直接影响施工判断，建议由文档生成器或人工修订 `docs/review.md`。

| 编号 | 位置 | 问题 | 影响 |
| --- | --- | --- | --- |
| D1 | `docs/review.md:1`、`:10` | `src/cf_yx_dns/**init**.py` 与 `- **all** =` 被 Markdown 当作粗体，路径和代码示例被破坏 | 无法直接复制路径/代码；按文档操作会改错文件 |
| D2 | `docs/review.md:578` | 称 workflows 共 8 条评论，按标题实际统计为 11 条（ci.yml 3、sync.yml 4、dns_cf.yml 4） | 统计口径不可信，容易漏项 |
| D3 | `docs/review.md:566`、`:592` | Top Issue #6 称三个 workflow 都无 `timeout-minutes`/`concurrency`，但 `dns_cf.yml` 已有 `timeout-minutes: 15` 与 `concurrency: dns_cf_push` | 把已解决项重复排期，掩盖真正的缺口 |
| D4 | `docs/review.md:578` | 称 workflows 每条都是 reliability/correctness defect，实际包含 performance（#12）与 security（#13） | 分类错误，优先级排序失真 |
| D5 | Project Summary / Top Issue #10 | 把 `.streamlit/secrets.toml` 写成 `**/.streamlit/secrets.toml`，与实际 `.gitignore:231` 的根锚定 pattern 不符 | 修复建议与现状对不上 |
| D6 | `docs/review.md:2-7`（#1） | 称 `from cf_yx_dns import *` 当前导出为空；实测可导入 6 个模块 | 误报，浪费一个修复项 |
| D7 | `docs/review.md:343-348`（#28） | 称 `python-dotenv>=1.2.2` 可能不存在；`uv.lock:345` 已锁定 1.2.2 | 误报，且“floor 过严”只是偏好 |
| D8 | `docs/review.md:509-522`（#41） | 称 `pip install .`/`uv build` 可能失败；当前环境 `uv build` 成功 | 现象未复现，但缺 `[build-system]` 的结构性缺陷成立 |
| D9 | `docs/review.md:523-528`（#42） | 以 high 严重度断言 shallow clone 会让 merge-base 失败；官方 README 示例未设置 `fetch-depth`，无一手证据 | 可能安排无效修复，需先验证 |
| D10 | `docs/review.md:324-332`（#26） | 把 `proxied` 不参与 diff 当成 bug；与 GLOSSARY「同步不改变这个开关」及 ADR 0001 冲突 | 若照修会破坏既有领域约定 |

## 2. 43 条逐条核验

影响程度沿用 review 的严重度字段：**high** = 可导致构建/安装失败、凭据泄漏或同步主流程失效；**medium** = 可导致功能错误、误报告警或可观测性缺失；**low** = 可维护性、风格或局部性能问题。每个条目的修复目标、具体措施和验收标准见第 4 节对应任务/工作包。

| # | 位置 | 类别·严重度 | 问题摘要 | 核验结论 | 处置 |
| --- | --- | --- | --- | --- | --- |
| 1 | `src/cf_yx_dns/__init__.py:12` | maintainability·low | `__all__` 列 6 个子模块但未显式 import；review 称 star import 导出为空 | 不成立：实测 `from cf_yx_dns import *` 可导入 6 个模块；显式 import 只是风格偏好 | 无代码修复 |
| 2 | `src/cf_yx_dns/cli.py:135` | maintainability·low | 退出码靠匹配 `"失败: "` 文本前缀 | 成立：前缀一旦改动，真实 DNS 失败会被当成 exit 0 | P2 |
| 3 | `src/cf_yx_dns/cli.py:129` | style·low | `print(messages)` 打印 list repr | 成立：多行结果被压成一行、带引号和转义 | P3 |
| 4 | `src/cf_yx_dns/ips.py:49` | maintainability·low | `max_retries<=0` 时循环不执行、静默返回 None | 成立：调用方参数错误被误报成网络失败 | P2 |
| 5 | `src/cf_yx_dns/ips.py:206-207` | performance·low | 用 list 判重导致 O(n²) | 成立：候选量大时退化；改用 set 保序 | P3 |
| 6 | `src/cf_yx_dns/cf_records.py:237-240` | maintainability·low | `list_records` 复查异常被吞、无诊断 | 成立：无法区分 81058 与读失败，跳过删除的原因不可见 | P2 |
| 7 | `src/cf_yx_dns/cf_records.py:209` | maintainability·low | `plan_sync`/`_resolve_proxied` 直接向 stdout 打印 | 部分成立：GLOSSARY 允许计划打印；但 `警告` 应走 stderr，或把 diagnostics 放入 SyncPlan | P3 |
| 8 | `src/cf_yx_dns/cf_records.py:102-103` | bug·low | name 非法时错误信息却报 IP 非法 | 成立：错误指向错误输入，误导排查 | P2 |
| 9 | `pyproject.toml:8` | maintainability·low | 无 console-script 入口 | 部分成立：不阻塞运行，但安装后没有统一命令 | P2 |
| 10 | `.github/workflows/ci.yml:3-7` | performance·low | 无 `concurrency` 组 | 成立：同一 PR/分支的旧运行会排队浪费 runner | P2 |
| 11 | `.github/workflows/sync.yml:38-39` | bug·low | `if: failure()` 一律归因上游 workflow 变更 | 成立：checkout/network 失败也会输出误导性文案 | P2 |
| 12 | `.github/workflows/dns_cf.yml:34` | performance·low | `setup-uv` 未开 `enable-cache` | 成立：每 6 小时重新下载/同步依赖 | P2 |
| 13 | `.github/workflows/dns_cf.yml:31` | security·low | checkout 默认持久化 token，且 job 有 `actions: write` | 成立：后续第三方 action/脚本可复用 git 凭据 | P2 |
| 14 | `.gitattributes:3` | maintainability·low | `.githooks/*` 不覆盖子目录 | 成立：`.githooks/lib/common.sh` 等仍可能是 CRLF | P2 |
| 15 | `.githooks/pre-commit:24` | bug·low | 检查 working tree 而非 index | 成立：`git add -p` 或暂存后继续编辑时，提交内容未按同一状态检查 | P2 |
| 16 | `.githooks/pre-commit:31` | maintainability·low | actionlint 未安装时每次提交都提示 | 成立：与本次提交无关的稳定噪音 | P2 |
| 17 | `.gitignore:7-12` | maintainability·low | tmp/temp 仅小写、缺 OS/editor 噪音、`*.log` 重复 | 成立：`Temp/`、`.DS_Store`、`Thumbs.db` 等仍可提交 | P2 |
| 18 | `.gitignore:73-75` | security·low | 只忽略 `db.sqlite3` | 成立：`dev.sqlite3`、`*.db`、`*.duckdb` 仍可提交 | P2 |
| 19 | `.gitignore:230-231` | security·low | `.streamlit/secrets.toml` 根锚定 | 成立：`apps/dashboard/.streamlit/secrets.toml` 会泄漏 | P2 |
| 20 | `src/cf_yx_dns/notify.py:59-64` | bug·medium | `_json_body` 只保证合法 JSON，不保证是 dict；`body.get` 可抛 AttributeError | 成立：通知路径可崩溃，破坏 True/False/None 契约 | P1 |
| 21 | `src/cf_yx_dns/cli.py:111-113` | maintainability·medium | `except Exception` 过宽 | 成立：编程错误被包装成“获取 DNS 记录失败”，traceback 丢失 | P2 |
| 22 | `tools/check_language.py:51` | bug·medium | `ast.parse` 无保护 | 成立：一个语法错误文件使整个语言检查中断 | P1 |
| 23 | `tools/check_language.py:74` | bug·medium | 非目录 root 不校验存在性与 `.py` 后缀 | 成立：路径拼错或传非 Python 文件会 traceback | P1 |
| 24 | `src/cf_yx_dns/ips.py:51` | bug·medium | `httpx.get` 不 follow redirects，且 4xx 也重试 | 成立：301/302 被当失败并重试 5 次，永久 4xx 也浪费退避 | P1 |
| 25 | `src/cf_yx_dns/ips.py:174-178` | maintainability·medium | HTML 输入也会走“纯文本列表”分支，垃圾候选刷屏 | 成立：skipped 列表打印整段 markup fragment，真正的坏候选被淹没 | P2 |
| 26 | `src/cf_yx_dns/cf_records.py:127` | bug·medium | `_comparison_key` 只含 `(type, content)`，`proxied`/`id` 不参与 diff | 与 ADR/GLOSSARY 冲突：代理状态“同步不改变这个开关”是刻意设计；重复记录前提已被 ADR 0003 修订推翻 | 需求确认，不改代码 |
| 27 | `src/cf_yx_dns/cf_records.py:309-313` | bug·medium | 删除阶段非幂等，重叠运行下 404 被判失败 | 部分成立：Actions 内已由 concurrency 覆盖，本地并发是 ADR 0003 已接受风险；但 404 可低成本容忍 | P1 |
| 28 | `pyproject.toml:20` | bug·medium | `python-dotenv>=1.2.2` 可能不存在/过严 | 不成立：`uv.lock:345` 已锁定 python-dotenv 1.2.2；floor 是否过严是主观偏好 | 无代码修复 |
| 29 | `.github/workflows/ci.yml:11` | maintainability·medium | ci.yml 与 sync.yml 未设 `timeout-minutes` | 成立：挂起步骤可占用 runner 最多 6 小时；dns_cf.yml 已有 15 分钟 | P2 |
| 30 | `.github/workflows/ci.yml:19-20` | bug·medium | CI 未固定/矩阵化 Python 版本 | 成立：`requires-python >=3.10` 但 3.10 从未被测试 | P2 |
| 31 | `.github/workflows/sync.yml:14-15` | other·medium | sync.yml 无 `concurrency` | 成立：手动 dispatch 与定时任务可并发合并/推送 | P2 |
| 32 | `.github/workflows/sync.yml:33` | maintainability·medium | `secrets.GITHUB_TOKEN` 应改 `github.token`；GITHUB_TOKEN push 不触发下游 workflow | 部分成立：前者是风格建议；后者是事实但属于产品取舍，需确认是否需要 PAT/App | P2 |
| 33 | `.github/workflows/dns_cf.yml:59` | bug·medium | 清理步骤无 `if: always()` | 成立：失败/取消时跳过清理，失败运行会积累 | P1 |
| 34 | `.github/workflows/dns_cf.yml:56` | bug·medium | 失败告警依赖 checkout + uv sync，依赖链失败时告警发不出 | 成立：lockfile/网络失败时 `--no-sync` 也无法导入项目 | P2 |
| 35 | `.python-version:1` | maintainability·medium | 3.14 与 `requires-python>=3.10`/ruff `py310` 不一致 | 部分成立：3.10 未测成立；“3.14 浮动 minor pin 不可复现”有夸大，pyenv 解析最新 patch 是正常行为 | P2 |
| 36 | `LICENSE:189` | maintainability·medium | 附录仍是 `[yyyy] [name of copyright owner]` 占位 | 部分成立：缺可归属版权声明；但不应改 Apache 标准正文，应加 NOTICE/README 声明 | P2 |
| 37 | `.githooks/pre-commit:20` | bug·medium | uv 不在 PATH 时兜底报错难懂 | 成立：刚 clone 未 sync 时会被伪装成 hook 错误 | P2 |
| 38 | `.gitignore:2-5` | maintainability·medium | 整目录忽略 `.vscode/`/`.idea/` | 成立：无法再精确放行共享配置 | P2 |
| 39 | `.gitignore:30-35` | maintainability·medium | `lib/`/`lib64/`/`var/` 等未锚定 | 成立：`src/lib` 或 `app/var` 会被误忽略 | P2 |
| 40 | `.gitignore:222-223` | security·medium | 只忽略 `.pypirc`，未覆盖备份/密钥格式 | 成立：`.pypirc.bak`、`*.pem`、`*.key` 等可提交 | P0（与 #43 合并） |
| 41 | `pyproject.toml:1-2` | bug·high | 无 `[build-system]`，旧 setuptools 拒绝 PEP 639 license | 部分成立：缺 build-system 是事实；当前 `uv build` 成功，不能按“必现失败”描述 | P0 |
| 42 | `.github/workflows/sync.yml:22-23` | bug·high | checkout 默认 `fetch-depth:1` 会让 merge-base 失败 | 需补证：官方 README 示例未设 fetch-depth；先验证 action 源码/试跑 | P1 验证 |
| 43 | `.gitignore:164-166` | security·high | 只忽略 `.env`，`.env.*` 变体可提交 | 成立：`.env.local`、`.env.production` 等可被暂存 | P0 |

**补充：** #26 不是“修不修”的低优先级问题，而是“要不要改变领域规则”的产品决策。若产品明确要求“proxied 不一致也要纠正”，应另立 ADR 修订 GLOSSARY/ADR 0001，再改 `_comparison_key` 与 apply 策略；不能直接按 review 的建议改代码。

## 3. 修复优先级与时间表

| 优先级 | 目标 | 建议完成时间 | 容量预算 | 进入本级的条目 |
| --- | --- | --- | --- | --- |
| P0 | 恢复可安装/可构建的包，堵住密钥泄漏 | T0 + 2 个工作日（预计 2026-12-03） | 约 4 小时 | #41、#43、#40 |
| P1 | 修掉会崩溃/误报/误导的运行时与 CI 高杠杆问题 | T0 + 1 周（预计 2026-12-09） | 约 10 小时 | #20、#22、#23、#24、#27、#33；#42 先验证 |
| P2 | 收掉剩余低风险行为、CI 与仓库卫生问题 | T0 + 2 周（预计 2026-12-16） | 约 20 小时 | #2、#4、#6、#8、#9、#10、#11、#12、#13、#14、#15、#16、#17、#18、#19、#21、#25、#29、#30、#31、#32、#34、#35、#36、#37、#38、#39 |
| P3 | 纯可读性/性能微调，不改行为 | T0 + 30 天（预计 2026-12-31） | 约 2 小时 | #3、#5、#7 |

T0 = 计划确认后的第一个工作日，按 2026-12-02 起算；如当天不能开工，所有日期顺延。P0 的 4 小时含验证；P1 的 10 小时按每天 2 小时分配，若实际超出，优先保证 P1 的 #20/#24/#27 三项，不压缩验收步骤，把其余项顺延到 P2。

## 4. 具体修复任务

### P0（2 个工作日）

#### P0-1 修复打包与安装基线（#41）

- **目标**：`uv sync --locked --dev` 后项目作为包可导入；`uv build` 产物可安装；不再依赖环境里恰好较新的 legacy setuptools。
- **修改文件**：`pyproject.toml`。
- **步骤**：
  1. 增加 `[build-system]`，`requires = ["setuptools>=77"]`，`build-backend = "setuptools.build_meta"`。
  2. 增加 `[tool.setuptools.packages.find]`，`where = ["src"]`，确保只打包 `cf_yx_dns`，不把 `src/dnscf.py` 当顶层包。
  3. 保留 `license = "Apache-2.0"`，不要退回旧的 `license = {text = ...}` 写法。
  4. 运行 `uv sync --locked --dev`、`uv build`；检查 wheel 内包含 `cf_yx_dns/*.py`，不包含仓库外文件。
  5. 在临时虚拟环境安装 `dist/*.whl`，运行 `python -c "import cf_yx_dns"` 和 `python -m cf_yx_dns --help`；确认后清理临时环境。
- **验收**：两条命令退出 0；`unzip -l dist/*.whl` 的包内容正确；`uv run pytest -q` 不回归。
- **工时**：2 小时。
#### P0-2 敏感文件与密钥忽略（#43、#40）

- **目标**：`.env.*` 变体、PyPI 凭据备份和常见私钥文件默认不可提交；保留 `.env.example` 等模板。
- **修改文件**：`.gitignore`。
- **步骤**：
  1. 把 `.env` 段改为 `.env`、`.env.*`，随后 `!.env.example`、`!.env.*.example`。
  2. 把 `.pypirc` 段改为 `.pypirc`、`.pypirc.*`、`*.pypirc`。
  3. 增加 `*.pem`、`*.key`、`*.p12`、`*.pfx`；若仓库后续提交测试用公钥/证书，再加对应的 `!` 例外。
  4. 用 `git check-ignore -v` 验证 `.env.local`、`.env.production`、`.pypirc.bak`、`server.key` 均被忽略；`.env.example` 不被忽略。
- **验收**：`git status --porcelain` 不出现上述敏感文件；模板文件仍可被跟踪。
- **工时**：1 小时（与 #40 合并）。
### P1（1 周）

#### P1-0 先验证 #42：shallow clone 是否真的破坏 Fork Sync

- **目标**：用一手证据决定是否给 `actions/checkout` 加 `fetch-depth: 0`，避免按未验证的 high 项盲改。
- **步骤**：
  1. 读取 `aormsby/Fork-Sync-With-Upstream-action@83d78e8c4bf524e79b091cf257deba4dee9e60df` 的 `action.yml`/入口脚本，确认是否调用 `git merge-base`、`git pull` 或 `git fetch --unshallow`。
  2. 在临时 fork/本地裸仓库上用 `git clone --depth 1` 模拟 checkout，执行 action 的合并步骤；记录是否出现 `refusing to merge unrelated histories` / `shallow update not allowed`。
  3. 若确认：在 `sync.yml` 的 `Checkout target repo` 步骤加 `with: fetch-depth: 0`；否则在计划中标记 #42 不成立，不改 workflow。
  4. 改 workflow 后运行 `actionlint -no-color -oneline`。
- **验收**：留下“可复现/不可复现”的记录；若改了 workflow，actionlint 通过，且下一次 fork 同步运行成功。
- **工时**：1 小时验证；确认后加 0.5 小时改动。
#### P1-1 notify 响应类型防护（#20）

- **修改文件**：`src/cf_yx_dns/notify.py`、`tests/test_notify.py`。
- **步骤**：
  1. 在 `push_plus` 中把 `if body is None` 改为 `if not isinstance(body, dict)`；错误文案区分“不是合法 JSON”与“不是 JSON 对象”。
  2. 增加测试：`FakeResponse(payload=[])`、`payload="ok"` 均返回 False，且不抛 AttributeError。
  3. 在 `tests/test_cli.py` 的正常同步路径注入上述响应，确认 CLI 仍按推送失败警告处理、DNS 结果不被改写。
- **验收**：`uv run pytest tests/test_notify.py tests/test_cli.py -q` 全绿。
- **工时**：1.5 小时。
#### P1-2 优选 IP 抓取的重定向与 4xx 策略（#24）

- **修改文件**：`src/cf_yx_dns/ips.py`、`tests/test_ips.py`。
- **步骤**：
  1. `httpx.get(url, timeout=timeout, follow_redirects=True)`。
  2. 状态码 4xx：打印一次错误并立即返回 None，不进入退避；5xx 保持重试。
  3. 测试：301/302 后返回 200 视为成功；404 只调用一次且 `sleeps == []`；500 仍按 [1,2,4,8] 重试。
- **验收**：`uv run pytest tests/test_ips.py -q` 全绿，原有 InvalidURL/编程错误不重试用例不回归。
- **工时**：2 小时。
#### P1-3 语言检查脚本的健壮性（#22、#23）

- **修改文件**：`tools/check_language.py`、`tests/test_check_language.py`。
- **步骤**：
  1. `scan_source` 用 `try: tree = ast.parse(text) except SyntaxError as e: return [f"{path}:{e.lineno}: 无法解析 Python 语法: {e.msg}"]`；不要把异常抛到 `main`。
  2. `collect_targets` 对每个 root：不存在则输出明确错误并返回空/退出 1；非目录且后缀不是 `.py` 则提示并跳过。
  3. 增加测试：语法错误文件返回单条 problem 且其他文件继续；不存在路径不 traceback；非 `.py` 路径被拒绝。
- **验收**：`uv run pytest tests/test_check_language.py -q` 全绿；`uv run python tools/check_language.py src tools` 退出 0。
- **工时**：2 小时。
#### P1-4 删除阶段的 404 幂等（#27）

- **修改文件**：`src/cf_yx_dns/cf_record_store.py`、`src/cf_yx_dns/cf_records.py`、对应测试。
- **步骤**：
  1. 在 `cf_record_store.delete_record` 捕获 `APIStatusError`：`status_code == 404` 或错误码为 Cloudflare “record not found”时按“已删除”返回，不抛异常。
  2. 如需保留领域语义，定义 `RecordNotFound` 并在 `apply_sync` 中输出 `ip:... 删除旧记录成功（记录已不存在）`，不计入失败。
  3. 增加测试：删除返回 404 时 `apply_sync` 不产生 `失败: ` 消息、退出码 0；其他 5xx 仍失败。
- **验收**：相关测试全绿；ADR 0003 的本地并发场景不再误报。
- **工时**：2 小时。
#### P1-5 清理步骤始终执行（#33）

- **修改文件**：`.github/workflows/dns_cf.yml`。
- **步骤**：给 `Delete old workflow runs` 步骤加 `if: always()`；确认失败告警步骤与清理步骤互不阻塞。
- **验收**：`actionlint -no-color -oneline` 通过；用 `act` 或语法检查确认 `if` 生效。
- **工时**：0.5 小时。
### P2（2 周）

P2 按工作包执行；同一工作包内条目可合并到一次提交，但每条都要有独立测试或可复现验证。

#### WP-A 运行期消息与诊断（#2、#4、#6、#8、#21、#25）

| 条目 | 具体措施 | 验收 |
| --- | --- | --- |
| #2 | 在 `cf_records` 定义 `FAILURE_PREFIX = "失败: "`，生成消息与 CLI 过滤共用该常量；或改为 `SyncResult`（至少先做常量） | 测试仍通过；新增测试证明前缀改动不会导致失败漏判 |
| #4 | `fetch_ip_source` 开头 `if max_retries < 1: print("获取优选 IP 失败: max_retries 无效..."); return None` | 新测试断言无请求、无 sleep、返回 None |
| #6 | `except Exception as error: print(f"警告: 复查 {name} 现有记录失败，本次按新增失败处理: {error}", file=sys.stderr); return False` | 新测试用 `list_error` 断言 stderr 含原因 |
| #8 | 拆分 `if not name` 与 `if addr is None`，分别报 `记录名非法: {name!r}` / `IP 非法: {ip!r}` | 更新 test_apply_sync 断言；两个非法输入各命中正确文案 |
| #21 | 把 `except Exception` 改为捕获 `Cloudflare APIError`/`httpx.HTTPError` + 已处理的 `DnsSyncError`；未知异常打印 `traceback.format_exc()` 到 stderr 后返回 1，不吞掉 | 构造 `RuntimeError` 时 stderr 有 traceback；API 错误仍显示原提示 |
| #25 | HTML 输入时跳过“纯文本列表”分支，或只打印前 N 个 skipped；HTML 路径只用 regex 提取 | 新测试：HTML 页面不把 `<a href="https://...">` 当候选；skipped 输出有上限 |

#### WP-B CI/Workflow 卫生（#10、#11、#12、#13、#29、#30、#31、#32、#34）

| 条目 | 具体措施 | 验收 |
| --- | --- | --- |
| #10 | `ci.yml` 加 `concurrency: {group: "${{ github.workflow }}-${{ github.ref }}", cancel-in-progress: true}` | actionlint 通过；重复 push 只保留最新运行 |
| #11 | `sync.yml` 的 Sync check 改为 `if: failure() && steps.sync.outcome == "failure"`，文案按实际失败步骤输出 | actionlint 通过；checkout 失败时不再错误归因上游 |
| #12 | `dns_cf.yml` 的 setup-uv 加 `with: enable-cache: true` | actionlint 通过；缓存命中可在 Actions 日志确认 |
| #13 | `dns_cf.yml` 的 checkout 加 `with: persist-credentials: false` | actionlint 通过；job 内不再有 `.git/config` token |
| #29 | `ci.yml` 的 test job 加 `timeout-minutes: 15`；`sync.yml` 的 sync job 加 `timeout-minutes: 10` | actionlint 通过 |
| #30 | `ci.yml` 加 matrix `python-version: ["3.10","3.11","3.12","3.13","3.14"]`，setup-uv 传 matrix，`uv sync --python` 使用 matrix | CI 全矩阵通过；3.10 至少跑一次 |
| #31 | `sync.yml` 加 `concurrency: {group: upstream-sync, cancel-in-progress: false}` | actionlint 通过；并发 dispatch 排队 |
| #32 | `target_repo_token: ${{ github.token }}`；如需下游 workflow，再单独评估 PAT/App token 并记录决策 | actionlint 通过；同步仍成功 |
| #34 | 把失败告警拆成独立 job `notify_failure`，`needs: build`、`if: always() && needs.build.result == "failure"`，用 `curl` 直接 POST PushPlus，不依赖 checkout/uv | 模拟 build 失败时 job 仍发出请求；不泄漏 token |

#### WP-C 本地开发钩子与属性（#14、#15、#16、#37）

| 条目 | 具体措施 | 验收 |
| --- | --- | --- |
| #14 | `.gitattributes` 改为 `.githooks/** text eol=lf`；对新增 hook 执行 `git update-index --chmod=+x` | `git check-attr text eol -- .githooks/lib/x.sh` 为 lf；Unix 可执行位存在 |
| #15 | `pre-commit` 在检查前 `git stash push --keep-index --include-untracked`，`trap "git stash pop" EXIT`；或至少在文件头写明“只检查 working tree”的取舍 | 部分暂存场景测试：暂存内容失败时 hook 拦下 |
| #16 | 只在 `git diff --cached --name-only --diff-filter=ACMR | grep -q "^.github/workflows/"` 时打印 actionlint 缺失提示 | 无 workflow 变更时无提示；有变更时提示一次 |
| #37 | `run()` 的 else 分支先 `command -v uv`，缺失时输出“未找到 .venv 或 uv，请先执行 uv sync --locked --dev”并 exit 1 | 临时移走 uv 时提示可操作，不出现 command not found |

#### WP-D 仓库忽略规则（#17、#18、#19、#38、#39）

| 条目 | 具体措施 | 验收 |
| --- | --- | --- |
| #17 | 增加 `Tmp/`、`Temp/`、`.DS_Store`、`Thumbs.db`、`*.swp`、`*~`；删除 Django 段重复的 `*.log` | `git check-ignore` 命中新增样例；`git status` 不出现噪音 |
| #18 | 增加 `*.sqlite`、`*.sqlite3`、`*.db`、`*.duckdb`（需要时加例外） | `git check-ignore dev.sqlite3 app.duckdb` 命中 |
| #19 | 改为 `**/.streamlit/secrets.toml` | 根目录和嵌套目录样例都被忽略 |
| #38 | `.vscode/*` 加 `!.vscode/settings.json`、`!.vscode/extensions.json`；`.idea/*` 保留；删除后面冲突的注释段 | 共享配置可跟踪；本地配置仍忽略 |
| #39 | 改为 `/lib/`、`/lib64/`、`/var/`；按项目实际决定 `build/dist/target/env` 是否锚定 | `src/lib` 不再被误忽略；顶层构建目录仍忽略 |

#### WP-E 安装后命令入口（#9）

- 在 `pyproject.toml` 增加 `[project.scripts] cf-yx-dns = "cf_yx_dns.cli:main"`；与 P0-1 的 build-system 一起验证。
- 验收：`uv run cf-yx-dns --help` 与 `python -m cf_yx_dns --help` 均可用。
- 工时：0.5 小时。
#### WP-F Python 版本一致性（#35）

- 若 3.10 仍是支持下限：`.python-version` 改为 `3.10`，与 ruff `py310` 对齐；CI matrix 覆盖 3.10–3.14。
- 若决定提高下限：同步修改 `requires-python`、classifiers、ruff target-version 和 README，不能只改 `.python-version`。
- 验收：本地 `uv run python -V` 与声明一致；CI matrix 全绿。
- 工时：0.5 小时。
#### WP-G 版权声明（#36）

- 不改 Apache 2.0 标准正文；新增 `NOTICE`：`cf-yx-dns`、`Copyright 2026 free5394`（版权人/年份需确认）。
- README「许可证」段增加一行版权声明；保留 LICENSE 原文。
- 验收：仓库存在可机读的版权归属；LICENSE 校验和不变。
- 工时：0.5 小时。
### P3（30 天，纯可读性/性能）

| 条目 | 具体措施 | 验收 |
| --- | --- | --- |
| #3 | `print("\n".join(messages))` | CLI 输出为多行；测试 capsys 断言行为 |
| #5 | `seen = set()`，`elif canonical not in seen: seen.add(canonical); usable.append(canonical)` | 行为不变；新增重复样例测试 |
| #7 | 把 `_resolve_proxied` 的 `警告` 改到 `sys.stderr`；如要彻底去副作用，再给 `SyncPlan` 增加 `diagnostics` 字段，由 CLI 打印 | 现有告警断言更新为 stderr；计划打印行为不变 |

## 5. 执行顺序与依赖

1. P0-1 → P1 全部（构建基线先稳定）；P0-2 可与 P0-1 并行。
2. P1-0 先验证 #42；只有证据成立才改 `sync.yml`，否则把 #42 标记为不成立并关闭。
3. P1-1 至 P1-5 可并行；每项独立测试、独立提交。
4. P2 WP-A 依赖 P0-1 的可导入环境；WP-B 可与 WP-A 并行；WP-C/WP-D/WP-E/WP-F/WP-G 相互独立。
5. P3 最后做，不阻塞任何 P0/P1/P2；若时间不足可延后，不影响正确性。

## 6. 总体验收

- `uv sync --locked --dev`、`uv run ruff check .`、`uv run pytest -q` 全部通过（基线 112 passed）。
- `uv build` 成功；wheel 可安装；`uv run cf-yx-dns --help` 可用（P2 WP-E 后）。
- 改动 workflow 后 `actionlint -no-color -oneline` 通过。
- 每个 bug 修复至少有一个回归测试；不能只改代码不加测试（#20、#22、#23、#24、#27、#33、#2、#4、#6、#8 必须有新测试）。
- 不改 ADR/GLOSSARY 的领域约定；#26 只有产品确认后才另立修订。
- 不执行 git commit/push（除非用户明确要求）；本计划只改工作区文件并保留 `docs/review.md` 原样。

## 7. 待补资料 / 需确认事项

1. **#42**：需要 `Fork-Sync-With-Upstream-action@v3.4.3` 的源码或一次真实 fork 试跑证据；没有证据前不加 `fetch-depth: 0`。
2. **#26**：产品是否要求“proxied 不一致也纠正”。当前 GLOSSARY/ADR 0001 明确“同步不改变代理开关”，默认按现状不修。
3. **#36**：版权人名义与年份，默认建议 `free5394` / `2026`，需仓库所有者确认。
4. **#32**：是否需要 GITHUB_TOKEN push 后触发下游 workflow；若需要，需决定 PAT/App token 的权限与保管方式。
5. **#35**：是否仍承诺 Python 3.10；若放弃，需同步改 `requires-python`、classifiers、ruff target 与 README。
6. **#34**：PushPlus 的失败告警是否允许独立 job 直接 `curl`，以及 token 的 secret 名称是否保持 `PUSHPLUS_TOKEN`。

## 8. 附：本次核验使用的主要证据

- 运行：`uv run pytest -q` → 112 passed；`uv run ruff check .` → All checks passed；`git status --porcelain` → 仅 `?? docs/review.md`。
- 实测：`from cf_yx_dns import *` 可导入 6 个模块，推翻 review #1。
- `uv.lock:345` 锁定 python-dotenv 1.2.2，推翻 review #28 的“不存在”前提。
- `docs/review.md:566/578/592` 与 `dns_cf.yml:15-17,24` 对照，确认 Project Summary 对 timeout/concurrency 的概括错误。
- ADR 0001 决策 3、GLOSSARY「代理状态」：proxied 只沿用、不参与差量身份，确认 #26 不是 bug。
- ADR 0003 修订：81058 已按幂等成功处理，重叠运行的真实残留只剩删除 404 一类问题。
