# cf-yx-dns

Cloudflare DNS 优选 IP 自动更新工具

## 项目概述

cf-yx-dns 是一个用于自动获取 Cloudflare 优选 IP 并更新 DNS 记录的 Python 工具。通过定时任务自动执行，帮助用户快速将优选 IP 地址同步到 Cloudflare DNS，实现网络访问优化。

## 核心功能

- **自动获取优选 IP**：从第三方服务采集最新的 Cloudflare 优选 IP 列表
- **智能 DNS 管理**：差量比对现有记录，先新增缺失记录再删除多余记录，更新过程不中断解析
- **只管辖自己的记录**：仅处理同名下的 A/AAAA 记录，CNAME/TXT 等其他类型记录不读也不删；解析不到有效 IP 时拒绝执行任何删除
- **消息推送**：通过 PushPlus 发送微信推送通知，实时掌握执行状态
- **自动化执行**：支持 GitHub Actions 定时任务，实现无人值守运行

## 技术栈

| 组件          | 说明               |
| ------------- | ------------------ |
| Python        | 3.10+              |
| cloudflare    | Cloudflare API SDK |
| python-dotenv | 环境变量管理       |
| httpx         | HTTP 请求库        |
| uv            | Python 包管理工具  |

## 项目结构

```text
/
├── .github/
│   └── workflows/
│       ├── ci.yml          # CI：代码检查 + 测试
│       ├── dns_cf.yml      # DNS 更新工作流（每6小时执行）
│       └── sync.yml        # Fork 同步工作流
├── docs/
│   ├── adr/                # 架构决策记录
│   └── agents/             # 面向编码代理的说明
├── src/
│   ├── cf_yx_dns/          # 实现包
│   │   ├── __init__.py     # 包标识
│   │   ├── __main__.py     # python -m cf_yx_dns 入口
│   │   ├── cli.py          # 命令行入口（--dry-run / --check）
│   │   ├── config.py       # 环境变量读取
│   │   ├── ips.py          # 优选 IP 抓取、提取与校验
│   │   ├── cf_records.py   # DNS 记录差量同步
│   │   ├── cf_record_store.py  # 记录存储的 Cloudflare 实现
│   │   └── notify.py       # PushPlus 推送
│   └── dnscf.py            # 兼容入口（等价于 PYTHONPATH=src python -m cf_yx_dns）
├── tests/                  # pytest 测试
├── tools/                  # 仓库自己的检查脚本
├── AGENTS.md               # 编码代理约定
├── GLOSSARY.md             # 领域术语表
├── pyproject.toml          # 项目配置
├── uv.lock                 # 依赖锁定文件
├── .python-version         # Python 版本指定
├── .gitignore              # Git 忽略配置
├── LICENSE                 # Apache 2.0 许可证
├── NOTICE                  # 版权与归属声明
└── README.md               # 项目文档
```

各模块的职责与分层（哪一层碰 SDK）以 `src/cf_yx_dns/__init__.py` 的「模块划分」为准。

## 安装部署

### 环境要求

- Python 3.10 或更高版本
- uv 包管理工具

### 本地安装

```bash
# 克隆项目
git clone https://github.com/free5394/cf-yx-dns.git
cd cf-yx-dns

# 安装依赖
uv sync --locked --dev

# 复制环境变量模板
cp .env.example .env
```

安装后项目会注册 `cf-yx-dns` 命令（见 `pyproject.toml` 的 `[project.scripts]`），无需手动设置 `PYTHONPATH`：

```bash
# 查看帮助
uv run cf-yx-dns --help

# 已把本仓库装进环境时，也可直接用命令名调用
cf-yx-dns --dry-run
```

未安装到环境时，等价入口是 `uv run src/dnscf.py` 与 `uv run python -m cf_yx_dns`。

### GitHub Actions 部署

1. Fork 本项目
2. 在 GitHub 仓库设置中添加以下 Secrets：

| Secret 名称      | 说明                             | 必需 |
| ---------------- | -------------------------------- | ---- |
| `CF_API_TOKEN`   | Cloudflare API Token             | 是   |
| `CF_ZONE_ID`     | Cloudflare 区域 ID               | 是   |
| `CF_DNS_NAME`    | DNS 记录名称（如 `example.com`） | 是   |
| `CF_YX_URL`      | 优选 IP 获取地址                 | 否   |
| `PUSHPLUS_TOKEN` | PushPlus 推送令牌                | 否   |

## 配置说明

### 环境变量

在项目根目录创建 `.env` 文件：

```env
# Cloudflare API 配置
CF_API_TOKEN=your_cloudflare_api_token
CF_ZONE_ID=your_zone_id
CF_DNS_NAME=your_dns_record_name

# 优选 IP 获取地址（可选，默认使用 https://ip.164746.xyz/ipTop.html）
CF_YX_URL=https://ip.164746.xyz/ipTop.html

# PushPlus 推送配置（可选）
PUSHPLUS_TOKEN=your_pushplus_token
```

### Cloudflare API Token 获取

1. 登录 [Cloudflare Dashboard](https://dash.cloudflare.com/)
2. 进入 **My Profile** → **API Tokens**
3. 点击 **Create Token** → **Create Custom Token**
4. 配置以下权限：
    - `Zone` → `DNS` → `Edit`
5. 创建成功后复制 Token

### Zone ID 获取

1. 登录 Cloudflare Dashboard
2. 选择目标域名（Zone）
3. 在 **Overview** 页面底部找到 **Zone ID**

### PushPlus 推送配置

1. 访问 [PushPlus](https://www.pushplus.plus/)
2. 登录后获取 Token
3. 将 Token 配置到环境变量

## 使用指南

### 本地运行

```bash
# 安装后命令入口（推荐）
uv run cf-yx-dns

# 等价入口
uv run src/dnscf.py
```

### 演练模式

```bash
# 仅显示将要新增/删除的 DNS 记录，不实际修改
uv run cf-yx-dns --dry-run
```

### 检查模式

```bash
# 存在差量时以 1 退出，无差量以 0 退出；同样不修改 DNS
uv run cf-yx-dns --check
```

### GitHub Actions 自动执行

部署完成后，DNS 更新任务将自动按以下规则执行：

| 任务          | 执行周期  | 说明                      |
| ------------- | --------- | ------------------------- |
| dns_cf_push   | 每 6 小时 | 自动更新 DNS 记录         |
| Upstream Sync | 每天      | Fork 仓库自动同步上游更新 |

也可手动触发：在 GitHub 仓库页面点击 **Actions** → 选择 **dns_cf_push** → **Run workflow**

## 工作流程

```text
┌─────────────────┐
│  获取优选 IP     │
│  (第三方服务)    │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  解析 IP 地址   │
│  (IPv4/IPv6)   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  获取现有 DNS   │
│  记录并计算差量  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  先新增缺失记录  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  再删除多余记录  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  发送 PushPlus  │
│    推送通知      │
└─────────────────┘
```

> 新增阶段只要有失败，本次就整体跳过删除阶段（推送正文会出现一条「跳过: …」说明），旧记录保留到下次成功执行再收敛。这条约束见 [`docs/adr/0002-create-before-delete-sync-order.md`](docs/adr/0002-create-before-delete-sync-order.md) 的修订一节。

## 常见问题

### Q: 程序执行失败如何排查？

1. 检查 GitHub Secrets 配置是否正确
2. 查看 Actions 日志确认错误信息
3. 本地运行 `uv run src/dnscf.py` 进行调试

### Q: 如何修改优选 IP 来源？

设置 `CF_YX_URL` 环境变量为其他优选 IP 采集地址。

### Q: PushPlus 推送失败？

确认 `PUSHPLUS_TOKEN` 配置正确，且 PushPlus 服务可用。

推送失败**不会**改变进程退出码，也不会回滚已经完成的 DNS 操作——所以 **Actions 显示绿色不代表推送成功**。失败时日志里会出现两类 stderr 记录：notify 抛出的 `消息推送失败: …`（含 HTTP 状态码或 PushPlus 的 code/msg），以及 CLI 追加的一行 `警告: 同步结果推送失败（DNS 操作已按上方列表执行）`。看到它们就按上面的顺序查 Token 与服务状态。未配置 `PUSHPLUS_TOKEN` 属于「跳过」而非失败，不会产生这条警告。

### Q: DNS 记录未更新？

检查 Cloudflare API Token 权限是否包含 DNS 编辑权限。

### Q: 手动触发会和定时任务同时跑吗？

在 Actions 里不会。`dns_cf_push` 这个工作流的定时与手动触发共用同一个 `concurrency` group（`group` 是固定字符串，与触发方式无关），正在跑的那轮不会被取消，手动触发会排队等待；作业有 15 分钟超时兜底，避免挂住的运行长期占住队列。**这个互斥只覆盖本工作流的这两类触发**，别的 workflow 不在其内。

注意超时的语义是强制取消而不是失败：被超时取消时，独立失败告警 job（`notify_failure`）只匹配 build 失败，不保证发出，只能从 Actions 的红色运行记录里发现。这一点在 [`docs/adr/0003-concurrency-boundary.md`](docs/adr/0003-concurrency-boundary.md) 里记为已知残留风险。

**本地直接运行不受这条约束。** 本地进程和 Actions 任务之间没有互斥，两轮会各读一次记录快照，重叠时第二轮的新增可能撞上 Cloudflare 的重复记录错误（81058）；代码把它当幂等成功处理，目标状态仍会达成。要在本地调试就先停掉定时任务。细节见 [`docs/adr/0003-concurrency-boundary.md`](docs/adr/0003-concurrency-boundary.md)。

## 贡献指南

欢迎提交 Issue 和 Pull Request。

### 开发环境

```bash
# 安装开发依赖
uv sync --locked --dev

# 代码检查
uv run ruff check .

# 运行测试
uv run pytest
```

启用提交前检查：上面两条会在每次提交前自动跑，失败即拦下这次提交。

```bash
git config core.hooksPath .githooks
```

CI（`.github/workflows/ci.yml`）在 `main` 与 `dev` 的 push / pull_request 上跑同一组检查：ruff、`bash -n .githooks/pre-commit`、actionlint（只在 3.12 跑一次）与 pytest 矩阵。`docs/dev/` 是本地工作目录（评审报告等），已在 `.gitignore` 中忽略，不会入库。

改了 `.github/workflows/` 时另需跑一遍 [actionlint](https://github.com/rhysd/actionlint)（CI 的「工作流检查」步骤用它，本地钩子装了就直接跑，没装只提示）：

```bash
actionlint -no-color -oneline
```

参数只认这一种写法，`-color=never` 会被拒（`invalid boolean`）。Windows 上可从 releases 下 `actionlint_*_windows_amd64.zip` 解压后把目录加进 `PATH`。

语言纪律（中文提示语、`GLOSSARY.md` 词表禁用词）由 `tools/check_language.py` 检查，`tests/test_check_language.py` 覆盖它，所以跑 pytest 就等于跑了这道检查。

它是**机械最低线**，不是全量覆盖：只查 `print(...)` 与 `raise ...(...)` 参数里第一段字符串字面量有没有中文，外加两个硬编码的禁用词——`域名`（该写「记录名」）与 `优质 IP`（该写「优选 IP」）；默认只扫 `src`。词表里其余的「避免」项（节点、线路）和「术语首次出现标注中文释义」都是判断项，脚本不管。`logging`、`sys.stderr.write`、先拼好字符串再 `print(value)` 这类写法它也看不到——语义与释义仍按 [`CODING_STANDARDS.md`](CODING_STANDARDS.md) 人工评审。

## 许可证

本项目基于 [Apache License 2.0](LICENSE) 开源许可。

Copyright 2026 free5394。版权与归属声明见 [`NOTICE`](NOTICE)。

## 致谢

- [Cloudflare](https://www.cloudflare.com/) - DNS 服务提供商
- [PushPlus](https://www.pushplus.plus/) - 消息推送服务

## Star History

![Star History Chart](https://api.star-history.com/svg?repos=free5394/cf-yx-dns&type=Timeline)
