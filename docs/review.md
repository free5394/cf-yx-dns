─── src/cf_yx_dns/**init**.py:12-12 ───
[maintainability · low] `__all__` advertises six submodules, but none of them is imported here.
Because `from package import *` only binds attributes that already exist on the package object (a
missing attribute is silently skipped), `from cf_yx_dns import *` currently exports nothing unless
the submodules happen to have been imported elsewhere first. Either import the submodules explicitly
so the names really are package attributes, or keep `__all__` limited to what is actually
re-exported.

- from . import cf_record_store, cf_records, cli, config, ips, notify
- **all** = ["cf_record_store", "cf_records", "cli", "config", "ips", "notify"]

─── src/cf_yx_dns/cli.py:135-135 ───
[maintainability · low] Exit code correctness depends on parsing free-form message text: the failure
count is derived by matching the literal prefix `"失败: "`. If `apply_sync` ever changes its
wording/prefix, this filter silently yields an empty list and real DNS failures will be reported as
exit code 0 — the worst failure mode (red run looks green). Consider having `apply_sync` return
structured results (e.g. a list of (ok, message) or a small result object), or at least centralize
the prefix as a shared constant referenced by both modules.

─── src/cf_yx_dns/cli.py:129-129 ───
[style · low] `print(messages)` dumps the Python list repr (quotes, commas, escaped characters) to
the console, so multi-line sync results end up as one unreadable line, while the push notification
below uses `"\n".join(messages)`. Print the same joined text for consistency.

-         print(messages)

*         print("\n".join(messages))

─── src/cf_yx_dns/ips.py:49-49 ───
[maintainability · low] `max_retries <= 0` makes the loop body unreachable: no request is sent, no
error is printed, and the function silently returns `None`, which the CLI then reports as "无法获取优选
IP" — a misleading diagnosis for a caller-side argument error. Validate the argument up front (or at
least emit a diagnostic).

-     if max_retries < 1:
-         print(f"获取优选 IP 失败: max_retries 无效（{max_retries}），至少需要 1 次尝试")
-         return None
      for attempt in range(max_retries):

─── src/cf_yx_dns/ips.py:206-207 ───
[performance · low] Membership test against a list makes deduplication O(n²) in the number of
candidates, and the loop already de-duplicates identical strings in `extract_candidates`, so this
check is only needed for textual variants of the same address. Track seen canonicals in a `set`
(order is still preserved by the output list).

-         elif canonical not in usable:

*         elif canonical not in seen:
*             seen.add(canonical)
              usable.append(canonical)

─── src/cf_yx_dns/cf_records.py:237-240 ───
[maintainability · low] The `list_records` failure here is discarded with no diagnostic at all: the
returned message only shows the original 81058 text ("...新增 xxx 失败 - An identical record already
exists."), so an operator has no way to tell that the re-check itself failed and that
`create_failed` (and therefore the skipped delete phase) was caused by a read error. Fail-closed is
right, but keep the cause visible.

      try:
          records = store.list_records(name)

-     except Exception:

*     except Exception as error:  # 复查失败按失败处理（fail-closed），但要留下原因
*         print(f"警告: 复查 {name} 现有记录失败，本次按新增失败处理: {error}", file=sys.stderr)
          return False

─── src/cf_yx_dns/cf_records.py:209-209 ───
[maintainability · low] `plan_sync` is documented as a function that computes a plan and performs no
writes, and the module's whole point is that the store is injectable for testing — but it (and
`_resolve_proxied`) writes progress text directly to stdout. That makes the plan a partly
side-effecting call, uncapturable/redirectable by callers, and forces tests to tolerate stray
output. Also note the warning in `_resolve_proxied` goes to stdout while `cli.py` sends all other
`警告:` lines to stderr. Prefer returning the diagnostics in `SyncPlan` (or using
`logging`/`sys.stderr`) and letting the CLI decide how to render them.

─── src/cf_yx_dns/cf_records.py:102-103 ───
[bug · low] The error message is misleading when `name` is the invalid part: the address parsed
fine, yet the message reports the IP as illegal (e.g. name="" + ip="104.16.1.1" produces "记录名或 IP
非法: '104.16.1.1'"), pointing the operator at the wrong input. Split the two checks so each message
names the actual offending value.

-     if not name or addr is None:
-         raise DnsSyncError(f"记录名或 IP 非法: {ip!r}")

*     if not name:
*         raise DnsSyncError(f"记录名非法: {name!r}（ip: {ip!r}）")
*     if addr is None:
*         raise DnsSyncError(f"IP 非法: {ip!r}")

─── pyproject.toml:8-8 ───
[maintainability · low] This is a CLI tool (with `cf_yx_dns/cli.py` and `__main__.py`) but no
console-script entry point is declared, so after `pip install`/`uv sync` the only ways to run it are
`python -m cf_yx_dns` or invoking the source path. Declaring the entry point makes the installed
tool usable directly and gives one canonical command name.

requires-python = ">=3.10"

-
- [project.scripts]
- cf-yx-dns = "cf_yx_dns.cli:main"

─── .github/workflows/ci.yml:3-7 ───
[performance · low] No `concurrency` group is defined. Repeated pushes to the same PR/branch will
queue redundant, outdated runs. Consider cancelling superseded runs.

on:
push:
branches: [main]
pull_request:
branches: [main]

-
- concurrency:
- group: ${{ github.workflow }}-${{ github.ref }}
- cancel-in-progress: true

─── .github/workflows/sync.yml:38-39 ───
[bug · low] `if: failure()` fires for _any_ earlier step failure, including a failed checkout or a
runner/network error, yet the message always blames upstream workflow-file changes and tells the
user to manually Sync Fork. That produces misleading diagnostics. Gate the step on the sync action's
outcome instead.

              - name: Sync check

-               if: failure()

*               if: failure() && steps.sync.outcome == 'failure'

─── .github/workflows/dns_cf.yml:34-34 ───
[performance · low] `setup-uv` is used without `enable-cache: true`, so uv's download/`uv sync
--locked --dev` cache is rebuilt from scratch on every scheduled run (~every 6h). Enabling the
action's built-in cache removes most of the per-run dependency download time with a one-line change.

                uses: astral-sh/setup-uv@08807647e7069bb48b6ef5acd8ec9567f424441b # v8.1.0

-               with:
-                   enable-cache: true

─── .github/workflows/dns_cf.yml:31-31 ───
[security · low] The checkout keeps the token persisted in `.git/config` by default, and this job's
token also carries `actions: write`. No step here needs git credentials, so disabling credential
persistence reduces the blast radius if anything later in the job (third-party action or script)
shells out to git.

                uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803 # v6

-               with:
-                   persist-credentials: false

─── .gitattributes:3-3 ───
[maintainability · low] The pattern `.githooks/*` only matches entries directly under `.githooks/`,
so helper scripts placed in subdirectories (e.g. `.githooks/lib/common.sh`) would keep CRLF and hit
the same `bad interpreter` failure this rule is meant to prevent; `.githooks/**` covers the whole
tree. Also note that `.gitattributes` cannot restore the executable bit: if a hook is added/edited
from a Windows checkout (mode 100644), Unix clones will not run it under `core.hooksPath` — that has
to be fixed with `git update-index --chmod=+x .githooks/<hook>`.

- .githooks/\* text eol=lf

* .githooks/\*\* text eol=lf

─── .githooks/pre-commit:24-24 ───
[bug · low] 钩子检查的是工作区（working tree），而提交的实际内容来自暂存区（index）。用 `git add -p`
只暂存部分改动、或暂存后又继续编辑文件时，钩子可能在「看起来干净」的工作区上通过，而真正被提交的内容在 CI 上失败。若这个偏差不可接受，可在运行时对暂存内容做检查（例如 `git stash
push --keep-index --include-untracked` 后检查再 `git stash pop`），或至少在文件头注释里显式写明这一取舍。

─── .githooks/pre-commit:31-31 ───
[maintainability · low] 未安装 actionlint 时，这条提示会在每次提交时都打印，即使本次提交完全没动
`.github/workflows/`，属于稳定噪音，容易让人对钩子输出脱敏。建议仅在暂存区含工作流文件时才提示，例如用 `git diff --cached --name-only
--diff-filter=ACMR | grep -q '^\.github/workflows/'` 作为打印条件。

─── .gitignore:7-12 ───
[maintainability · low] `tmp/` and `temp/` only match lowercase names, so `Temp/` on a
case-sensitive filesystem is still tracked. Common OS/editor noise (`.DS_Store`, `Thumbs.db`,
`*.swp`, `*~`) is also missing, and `*.log` is duplicated later under the Django section. Add the
case variants/noise patterns and remove the duplicate.

# 日志与临时文件

\*.log
logs/
Logs/

- tmp/
- temp/

* tmp/

- Tmp/

* temp/

- Temp/
- .DS_Store
- Thumbs.db
- \*.swp
- \*~

─── .gitignore:73-75 ───
[security · low] Only the single `db.sqlite3` filename is ignored. Other local SQLite/DuckDB files
(e.g. `dev.sqlite3`, `*.db`, `*.duckdb`) can contain application or user data and remain
committable. Use wildcard patterns if no database files are intentionally versioned; otherwise add
the project-specific names.

local_settings.py

- db.sqlite3
- db.sqlite3-journal

* \*.sqlite
* _.sqlite-_
* \*.sqlite3
* _.sqlite3-_
* \*.db
* _.db-_
* \*.duckdb

─── .gitignore:230-231 ───
[security · low] Because this pattern contains a slash, it is anchored to the repository root; a
nested app such as `apps/dashboard/.streamlit/secrets.toml` would still be committable. Use
`**/.streamlit/secrets.toml` if nested Streamlit apps are possible.

# Streamlit

- .streamlit/secrets.toml

* \*\*/.streamlit/secrets.toml

─── src/cf_yx_dns/notify.py:59-64 ───
[bug · medium] `_json_body` only guarantees valid JSON, not a JSON _object_. If the endpoint returns
a top-level array/string/number (e.g. `[]`, `"ok"`), `body` is truthy non-dict and
`body.get("code")` raises `AttributeError`, which escapes `push_plus` and breaks the documented
`True/False/None` contract — in `cli.py` this would turn a notification failure into an uncaught
crash (and on the success path would abort the run before the exit code is computed). Validate the
type instead:

      body = _json_body(response)

-     if body is None:
-         print("消息推送失败: 响应不是合法 JSON", file=sys.stderr)

*     if not isinstance(body, dict):
*         print("消息推送失败: 响应不是合法的 JSON 对象", file=sys.stderr)
          return False

      if str(body.get("code")) != "200":

─── src/cf_yx_dns/cli.py:111-113 ───
[maintainability · medium] `except Exception` here is much broader than what `plan_sync` can
legitimately raise. `plan_sync` only fails with Cloudflare/HTTP errors from `store.list_records`
(plus the already-handled `DnsSyncError`); anything else (e.g. `AttributeError`/`TypeError` from a
regression in `compute_diff`) is a programming bug that this handler swallows into a "获取现有 DNS 记录失败"
message, losing the traceback and mislabelling the cause. Narrow the catch to the API/transport
exceptions the store actually raises (e.g. `cloudflare.APIError`, `httpx.HTTPError`) so unexpected
errors still surface as tracebacks.

─── tools/check_language.py:51-51 ───
[bug · medium] `ast.parse(text)` is called without any guard. Since `main()` accepts arbitrary paths
(`[路径 ...]`) and `collect_targets()` happily hands over any file, a single target whose syntax
`ast.parse` rejects (a file being edited, a Python 2 file, a non-`.py` file passed on the command
line) raises `SyntaxError` and aborts the whole run. The results already collected for other files
are discarded and the user sees a traceback instead of a language-discipline report. Suggest
catching `SyntaxError` and turning it into a per-file problem entry so scanning continues.

-     for node in ast.walk(ast.parse(text)):

*     try:
*         tree = ast.parse(text)
*     except SyntaxError as exc:
*         return problems + [f"{path}:{exc.lineno}: 无法解析（SyntaxError），请先修语法"]
*     for node in ast.walk(tree):

─── tools/check_language.py:74-74 ───
[bug · medium] This line treats any non-directory root as a single file to scan, without checking
that it exists or has a `.py` suffix. A typo in the path (`python tools/check_language.py srcc`) or
passing a non-Python file therefore reaches `check_source()` and either raises
`FileNotFoundError`/`PermissionError` or feeds non-Python text into `ast.parse`, killing the whole
run with a traceback. Validate the root (exists, and either a directory or a `.py` file) and fail
with a clear message / skip with a warning instead.

-         found = sorted(root.rglob("*.py")) if root.is_dir() else [root]

*         if not root.exists():
*             print(f"跳过不存在的路径：{root}")
*             continue
*         if root.is_dir():
*             found = sorted(root.rglob("*.py"))
*         else:
*             found = [root] if root.suffix == ".py" else []

─── src/cf_yx_dns/ips.py:51-51 ───
[bug · medium] `httpx.get()` does not follow redirects by default (`follow_redirects=False`), so any
source URL that answers 301/302 (very common for short links, `raw.githubusercontent.com`/CDN edges,
or an `http://` → `https://` upgrade) is treated as a failure: it is retried 5 times with backoff
(~15s wasted) and finally returns `None`, even though the target page is perfectly reachable.
Conversely, permanent client errors (404/403) are also retried even though the docstring claims only
network-layer problems are retried. Pass `follow_redirects=True` and skip the backoff for 4xx (only
retry 5xx / network errors).

-             response = httpx.get(url, timeout=timeout)

*             response = httpx.get(url, timeout=timeout, follow_redirects=True)

─── src/cf_yx_dns/ips.py:174-178 ───
[maintainability · medium] This branch is documented as the "plain text list" path, but it is gated
only on `"," in text or "\n" in text`, and any HTML page contains newlines — so HTML input always
runs through it too. Every token containing a colon and no space is appended as a candidate: `<a
href="https://...">`, `20:08:00`, `<script src="main.js:1">`, etc. They are later rejected by
`canonicalize`, so correctness is preserved, but `parse_ip_addresses` then prints the whole
`skipped` list, flooding the log with markup fragments and making the "已跳过 N 个无效或非公网候选" message
useless for spotting real problems. Restrict this path to tokens that can actually be an IP literal
(e.g. `re.fullmatch(r"[0-9a-fA-F:.]+", cleaned)`).

      if "," in text or "\n" in text:
          for item in text.replace("\n", ",").split(","):
              cleaned = _clean_candidate(item)

-             if cleaned and ":" in cleaned:

*             if cleaned and ":" in cleaned and _IP_LITERAL_PATTERN.fullmatch(cleaned):
                  candidates.append(cleaned)

─── src/cf_yx_dns/cf_records.py:127-127 ───
[bug · medium] `_comparison_key` only carries `(type, canonical content)`, so `proxied` (and `id`)
is invisible to the diff. Consequences: (a) if two records share the same type+content (e.g. one
proxied, one not — exactly the case `_has_identical_record` treats as a meaningful difference), both
are considered "matched", neither is deleted, and the duplicate never converges; (b) a record whose
`proxied` differs from the value this run would write is silently accepted as up to date, so
`apply_sync`'s re-check (which does compare `proxied`) is stricter than the plan itself. Consider
carrying `proxied` (or collapsing duplicates by keeping one record per identity key and deleting the
rest) so plan and apply agree on what "already correct" means.

─── src/cf_yx_dns/cf_records.py:309-313 ───
[bug · medium] The delete phase is not idempotent, unlike the create phase which explicitly handles
the "already done by an overlapping run" case via `RecordAlreadyExists`. In the same overlapping-run
scenario the plan docstring acknowledges, another process can delete the record first;
`store.delete_record` then raises (Cloudflare 404) and this run emits a spurious `失败: ... 删除旧记录失败`
message, which `cli.py` turns into exit code 1 and a failure push — even though the desired state is
already reached. Either tolerate "record not found" (e.g. have the store map it to a benign result,
or treat it as success here) or document why it must stay fatal.

─── pyproject.toml:20-20 ───
[bug · medium] The lower bound `>=1.2.2` is unnecessarily strict and should be verified against what
is actually published: the code only calls `load_dotenv()` (`src/cf_yx_dns/cli.py`), which has been
available since 0.x. If 1.2.2 does not exist on the index, dependency resolution fails for every
consumer; if it does exist, the pin still gratuitously rules out otherwise compatible environments.
Relax it to a version that is definitely released.

-     "python-dotenv>=1.2.2",

*     "python-dotenv>=1.0",

─── .github/workflows/ci.yml:11-11 ───
[maintainability · medium] `timeout-minutes` is not set for the `test` job here (nor for the `sync`
job in `sync.yml`), so a hung step (e.g. a network stall during `uv sync`/`pytest` or a git
merge/push) can occupy a runner for up to the 6-hour default. Add an explicit timeout to bound
resource usage.

      runs-on: ubuntu-latest

-     timeout-minutes: 15

─── .github/workflows/ci.yml:19-20 ───
[bug · medium] `pyproject.toml` declares `requires-python = ">=3.10"` and lists classifiers up to
3.14, but CI only exercises whichever interpreter `uv` resolves by default, so regressions on 3.10
(the advertised minimum) or newer versions go undetected. Pin the interpreter (via `setup-uv`'s
`python-version`) or add a matrix over the supported versions.

        - name: 安装 uv
          uses: astral-sh/setup-uv@08807647e7069bb48b6ef5acd8ec9567f424441b # v8.1.0

-         with:
-           python-version: ${{ matrix.python-version }}

─── .github/workflows/sync.yml:14-15 ───
[other · medium] There is no `concurrency` control. A manual `workflow_dispatch` that overlaps with
the nightly `schedule` run (or a second dispatch) will result in two jobs merging/pushing to the
same `main` branch concurrently, which can end in non-fast-forward push failures or a mangled merge.
Add a concurrency group so only one sync runs at a time.

- concurrency:
-     group: upstream-sync
-     cancel-in-progress: false
- jobs:
  sync_latest_from_upstream:

─── .github/workflows/sync.yml:33-33 ───
[maintainability · medium] `secrets.GITHUB_TOKEN` is not a user-defined repository secret; it only
resolves through the `secrets` context as an implementation detail. Use the documented `${{
github.token }}`. Also note that any push performed with this token will NOT trigger other workflows
(GitHub suppresses `GITHUB_TOKEN`-triggered workflow runs), so any CI/lint that should run on synced
commits will be skipped — use a PAT/App token if downstream workflows must fire.

-                   target_repo_token: ${{ secrets.GITHUB_TOKEN }} # automatically generated, no need to set

*                   target_repo_token: ${{ github.token }} # automatically generated, no need to set

─── .github/workflows/dns_cf.yml:59-59 ───
[bug · medium] This cleanup step has no explicit `if:`, so it inherits the implicit `success()`
condition. When `run dnscf` fails (the case where alerts fire), the step is skipped, so failed/hung
runs accumulate exactly when they are most likely to build up — which then feeds back into the
concurrency group keeping a single pending run. Add `if: always()` so retention is enforced
regardless of the run outcome.

-               if: always()
                uses: Mattraks/delete-workflow-runs@0cf693bc9909e5e867ee8f27b813224ba862939c # v2

─── .github/workflows/dns_cf.yml:56-56 ───
[bug · medium] The failure alert still goes through the same dependency chain as the failing job: it
needs a successful `Checkout` and a usable project environment. If `Checkout` fails or `uv sync
--locked --dev` fails (lockfile drift, PyPI outage), `uv run --no-sync` cannot import `cf_yx_dns`
and the alert is never delivered — `--no-sync` only avoids re-syncing, it does not make the
environment exist. Consider sending the alert with a plain `curl` to PushPlus (no Python/project
deps) so the notification path is independent of the code it is reporting on.

─── .python-version:1-1 ───
[maintainability · medium] This pins the local/dev interpreter to Python 3.14, while the project
declares `requires-python = ">=3.10"` and ruff `target-version = "py310"` (pyproject.toml). Two
risks:

1. Developing/running only on 3.14 means 3.10-only compatibility gaps (e.g. newly added stdlib APIs
   or syntax accepted by the linter's target) will not be caught locally; the declared minimum version
   is never exercised.
2. `3.14` is a floating minor pin — pyenv resolves it to the newest installed patch release, so
   environments are not reproducible across machines/CI. Consider pinning the exact patch (e.g.
   `3.14.x`) and aligning the CI matrix so the minimum supported version (3.10) is at least
   type-checked/linted/tested.

─── LICENSE:189-189 ───
[maintainability · medium] The appendix boilerplate still contains the unfilled template
placeholders `[yyyy] [name of copyright owner]`. Since this repository declares `license =
"Apache-2.0"` in `pyproject.toml` and links to this file from `README.md`, but there is no `NOTICE`
file and no other copyright/ownership declaration anywhere in the repo, the project currently ships
with no attributable copyright holder. Without an explicit copyright notice the Apache-2.0
attribution/redistribution obligations (Section 4(a)-(d)) cannot be satisfied by downstream
consumers, and the license grant's scope is ambiguous. Suggest either replacing the placeholder with
the actual owner and year, or adding a `NOTICE` file that declares ownership.

- Copyright [yyyy] [name of copyright owner]

* Copyright 2026 <copyright owner>

─── .githooks/pre-commit:20-20 ───
[bug · medium] `run()` 的兜底分支直接假设 `uv` 可用，但本函数开头的注释自己就说明 uv 在部分环境里会因缓存建不出来而失败（os error 5）。当 `.venv`
尚未创建（例如刚 clone 未 `uv sync`）而 `uv` 又不在 PATH 或运行失败时，`set -e` 会让钩子以 `uv: command not found`
之类的信息直接退出，看不出「该先建虚拟环境」这一实际原因。建议先探测 `uv` 是否存在，缺失时给出可操作的中文提示（或再退一步到 `python3 -m`），避免把环境问题伪装成 hook 报错。

- elif command -v uv >/dev/null 2>&1; then
  uv run "$@"
- else
-     echo "错误: 未找到 .venv 或 uv，请先执行 'uv sync --locked --dev'，见 README「开发环境」。" >&2
-     exit 1
- fi

─── .gitignore:2-5 ───
[maintainability · medium] Ignoring the whole `.vscode/` and `.idea/` directories prevents
selectively tracking shared team config later: Git cannot re-include a file whose parent directory
is ignored. The later commented `.vscode/`/`.idea/` sections also give conflicting guidance. Ignore
the directory contents and allow shared files instead (or remove the whole-directory rules).

.trae/

- .vscode/
- .idea/

* .vscode/\*
* !.vscode/settings.json
* !.vscode/extensions.json
* .idea/\*
  .history/

─── .gitignore:30-35 ───
[maintainability · medium] Unanchored patterns match at any depth. If `lib/`, `lib64/`, and `var/`
are meant only as top-level build/virtualenv artifacts, anchoring them prevents a legitimate package
or fixture directory such as `src/lib` or `app/var` from being silently excluded. `build/`, `dist/`,
`target/`, and `env/` have the same broad-match risk.

- lib/
- lib64/

* /lib/
* /lib64/
  parts/
  sdist/

- var/

* /var/
  wheels/

─── .gitignore:222-223 ───
[security · medium] Only the exact `.pypirc` is ignored; backup/copy variants such as `.pypirc.bak`
can still contain upload tokens. Common local key/certificate formats (`*.pem`, `*.key`, `*.p12`,
`*.pfx`) are also not covered. Add these if they are not intentionally versioned, with `!`
exceptions for committed test/public material.

# PyPI configuration file

.pypirc

- .pypirc.\*
- # Local key material (add ! exceptions for committed public/test certs)
- \*.pem
- \*.key
- \*.p12
- \*.pfx

─── pyproject.toml:1-2 ───
[bug · high] The project has no `[build-system]` table. Without it, pip/build falls back to the
legacy setuptools backend, whose version is environment-dependent. This matters here because
`license = "Apache-2.0"` is a PEP 639 SPDX string, which older setuptools (< 77) rejects with a
schema validation error (`project.license must be valid exactly by one definition`), so `pip install
.` / `uv build` can fail or produce sdist/wheel metadata with a bogus license. Declare the backend
explicitly and pin a version that supports PEP 639.

- [build-system]
- requires = ["setuptools>=77"]
- build-backend = "setuptools.build_meta"
- [project]
  name = "cf-yx-dns"

─── .github/workflows/sync.yml:22-23 ───
[bug · high] `actions/checkout` defaults to `fetch-depth: 1` (shallow clone). The upstream sync
action needs the common ancestor (merge-base) between the fork and upstream to perform the
merge/pull; with a shallow history the merge can fail with "refusing to merge unrelated histories" /
"shallow update not allowed" and the sync silently degrades into manual intervention. Set
`fetch-depth: 0` for the checkout step.

              - name: Checkout target repo
                uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803 # v6

-               with:
-                   fetch-depth: 0

─── .gitignore:164-166 ───
[security · high] Only the exact `.env` filename is ignored. The repository already tracks
`.env.example`, and developers commonly use `.env.local`, `.env.production`, or `.env.*.local` for
real credentials; those variants are currently stageable. Add `.env.*` and explicitly re-include the
committed template(s).

.env

- .env.\*
- !.env.example
- !.env.\*.example
  .envrc
  .venv

──────── Project Summary ────────

# Project Review Summary

## Top Issues

1. **The sync diff is blind to `proxied`, so a key class of drift is never corrected** — `src/cf_yx_dns/cf_records.py` builds its comparison key from `(type, content)` only. `proxied` (and `id`) never participate in the diff, yet `_has_identical_record` treats proxied/non-proxied duplicates as meaningfully different. The result is a plan that silently skips the update it was created to perform, plus ambiguous behavior when two records share type+content.

2. **IP-source extraction is fragile in two independent ways, both in `src/cf_yx_dns/ips.py`** — (a) `httpx.get()` is called without `follow_redirects=True`, so a 301/302 from a CDN edge or an `http://` → `https://` upgrade is treated as failure and retried 5× before giving up; (b) the "plain text list" branch is gated only on `"," in text or "\n" in text`, and every HTML page contains newlines — so HTML is parsed as a candidate list and tokens like `href="http…` are admitted. These compound: the most likely failure mode is a fetch that appears to fail and, when it doesn't, yields garbage candidates.

3. **Control flow and diagnostics depend on free-form strings** — `src/cf_yx_dns/cli.py` computes the failure count by matching the literal prefix `"失败: "`; if `apply_sync` rewords its message, real DNS failures silently produce exit code 0. The same file pairs this with an `except Exception` far broader than what `plan_sync` can raise. This is a correctness bug, not a style issue: exit codes are the only signal CI has.

4. **Failures are swallowed rather than surfaced** — In `src/cf_yx_dns/cf_records.py`, the `list_records` re-check failure is discarded entirely, so the operator sees only the original 81058 text and cannot tell that `create_failed` reflects a failed re-check. Combined with the deleted-record path (see #5), errors migrate into misleading success messages.

5. **The delete phase is not idempotent while the create phase is** — `src/cf_yx_dns/cf_records.py` handles overlapping runs for creation via `RecordAlreadyExists`, but deletion assumes the record still exists. The docstring itself acknowledges the overlapping-run scenario, so the asymmetry is a known-but-unhandled race that will surface as hard errors in exactly the concurrent case the design anticipated.

6. **CI workflows are unbounded and mutually blocking** — Across `.github/workflows/ci.yml`, `sync.yml`, and `dns_cf.yml`: no `timeout-minutes` (6-hour default hang), no `concurrency` group (redundant queued runs; concurrent merges/pushes to `main` in `sync.yml`), shallow checkout in `sync.yml` breaking merge-base resolution, and a cleanup step in `dns_cf.yml` that inherits implicit `success()` so it is skipped precisely when failed runs accumulate. The alerting path in `dns_cf.yml` also shares the failing dependency chain (checkout + `uv sync`), so alerts vanish during outages.

7. **Packaging is non-hermetic and the tool isn't installable as a command** — `pyproject.toml` has no `[build-system]`, so the legacy setuptools fallback's version (environment-dependent) decides whether the PEP 639 `license = "Apache-2.0"` string is accepted; older setuptools rejects it. There is no console-script entry point despite `cli.py`/`__main__.py` existing, so an installed tool can only be run as `python -m cf_yx_dns`.

8. **Interpreter pin contradicts the advertised support floor** — `.python-version` pins 3.14 while `pyproject.toml` declares `requires-python = ">=3.10"` and ruff targets `py310`, and CI exercises only whatever `uv` resolves by default. 3.10 compatibility is never actually tested, and devs only ever run on one interpreter.

9. **`notify.py` breaks its own `True/False/None` contract** — `_json_body` guarantees valid JSON, not a JSON _object_. A top-level `[]` or `"ok"` yields a truthy non-dict and `body.get("code")` raises `AttributeError` out of `push_plus`, turning a notification failure into an unhandled exception.

10. **Secret and credential hygiene gaps** — `.gitignore` ignores only the literal `.env` and `.pypirc`, leaving `.env.local`, `.env.production`, `.pypirc.bak`, and `*.pem`/`*.key`/`*.p12` stageable; `**/.streamlit/secrets.toml` is root-anchored so nested apps leak. `dns_cf.yml` leaves the checkout token persisted in `.git/config` on a job whose token carries `actions: write`.

## Module Hotspots

- **`.github/workflows/`** — 8 comments across `ci.yml`, `sync.yml`, `dns_cf.yml`, and every one is a distinct reliability/correctness defect (timeouts, concurrency, shallow clone, misleading `if: failure()`, `secrets.GITHUB_TOKEN` misuse, missing cache, mis-scoped cleanup). This is the single densest area of the review.
- **`src/cf_yx_dns/cf_records.py`** — 5 comments, all in the core sync-plan logic, and all behavioral: diff-key correctness, swallowed errors, non-idempotent delete, stdout side effects in a documented pure function, misleading validation message.
- **`src/cf_yx_dns/ips.py`** — 4 comments, all on the fetch/extract path (redirects, unvalidated `max_retries`, HTML-vs-plaintext misclassification, O(n²) dedup). Root cause is a single under-specified parsing function.
- **`.gitignore`** — 7 comments, mostly hygiene rather than bugs, but two (`.env.*` and key/cert patterns) are security-relevant.
- **`.githooks/pre-commit`** — 3 comments, including a real correctness gap (checks the working tree, not the index).

## Cross-Cutting Concerns

**Error handling expressed as prose rather than types.** `src/cf_yx_dns/cli.py` (prefix-matching for exit codes, `except Exception`), `src/cf_yx_dns/cf_records.py` (discarded `list_records` error, IP-blamed-for-name-error message), and `src/cf_yx_dns/ips.py` (`max_retries <= 0` silently returns `None`, which the CLI reports as "无法获取优选 IP") all share the same shape: a typed failure is flattened into message text and re-derived downstream. Introducing error codes or result objects would retire three separate findings at once.

**Testability compromised by embedded I/O.** `src/cf_yx_dns/cf_records.py` injects the store for testing but writes progress text to stdout from `plan_sync` and `_resolve_proxied`; `.githooks/pre-commit` and `tools/check_language.py` likewise mix control flow with unsuppressed side effects. The injectable-store design is undermined by the output path.

**Robustness at the input boundary is consistently missing.** `tools/check_language.py` (unguarded `ast.parse`, no existence or `.py` check on the root), `src/cf_yx_dns/ips.py` (unvalidated `max_retries`, HTML parsed as candidate list), `src/cf_yx_dns/notify.py` (non-object JSON), and `src/cf_yx_dns/__init__.py` (`__all__` advertising submodules that are never imported, so `from cf_yx_dns import *` exports nothing). Each trusts an input contract that the surrounding code does not enforce.

**CI/CD hardening debt is duplicated rather than centralized.** The same three fixes (timeout, concurrency, caching) are absent from all three workflows; the same shallow-clone hazard exists where a merge is needed; the same token-scoping issue recurs. A shared reusable workflow or a documented baseline would resolve several comments economically.

**Repository-hygiene files are unmaintained relative to the project.** `.gitignore` still carries a Django section with duplicated `*.log`; `LICENSE` retains `[yyyy] [name of copyright owner]` placeholders while `pyproject.toml` declares `Apache-2.0` with no `NOTICE`; `.gitattributes` uses `.githooks/*` where `.githooks/**` is meant. These are all low-severity but collectively signal that the meta-files were copied in and not revisited.

## Quick Wins

- `src/cf_yx_dns/cli.py`: replace `print(messages)` with `print("\n".join(messages))` — matches the notification path and fixes the unreadable list repr.
- `src/cf_yx_dns/ips.py`: add `follow_redirects=True` to `httpx.get()`; validate `max_retries > 0` up front with a clear message; swap the dedup list for a `set` of canonical addresses.
- `src/cf_yx_dns/notify.py`: after `_json_body`, assert `isinstance(body, dict)` and return `False` on mismatch — restores the documented contract in three lines.
- `src/cf_yx_dns/__init__.py`: actually import the six submodules named in `__all__` (or drop `__all__`), so `from cf_yx_dns import *` behaves as advertised.
- `pyproject.toml`: add a `[build-system]` table pinning `setuptools>=77`; add `[project.scripts]` for the CLI; verify or relax the `python-dotenv>=1.2.2` floor against the index.
- `.github/workflows/*.yml`: add `timeout-minutes`, a `concurrency` group keyed on ref, `enable-cache: true` on `setup-uv`, and `persist-credentials: false` on checkout — all one-line changes that resolve four separate comments.
- `.github/workflows/sync.yml`: `fetch-depth: 0` on checkout, and `${{ github.token }}` instead of `secrets.GITHUB_TOKEN`.
- `.gitignore`: add `.env.*` with a `!` re-include for `.env.example`, plus `*.pem`, `*.key`, `*.p12`, `*.pfx`, `.pypirc*`, and `**/.streamlit/secrets.toml`.
- `.gitattributes`: change `.githooks/*` → `.githooks/**`.
- `LICENSE`: fill in the copyright holder and year, or remove the placeholder appendix if a `NOTICE` is intended instead.
- `.githooks/pre-commit`: gate the actionlint warning on `git diff --cached --name-only | grep '^.github/workflows/'`, and operate on the index rather than the working tree.
