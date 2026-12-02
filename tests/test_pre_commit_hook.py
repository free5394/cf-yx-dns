"""提交前钩子的隔离行为测试。

钩子依赖 bash、git 与 uv。这里用临时仓库和导出的 shell 函数替代 uv，验证「暂存区快照」
在五种边界下的取舍；不验证 ruff/pytest 本身。
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "pre-commit"


def _bash_works(candidate):
    """确认 bash 真能启动：有的环境里 bash.exe 存在，却连子进程都起不来。"""
    try:
        completed = subprocess.run(
            [candidate, "-c", "exit 0"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


def _find_bash():
    """优先用 Git for Windows 自带的 bash；PATH 上的 bash 可能是不可用的 WSL 存根。"""
    if os.name != "nt":
        candidate = shutil.which("bash")
        return candidate if candidate and _bash_works(candidate) else None
    git = shutil.which("git")
    if not git:
        return None
    candidate = Path(git).resolve().parents[1] / "bin" / "bash.exe"
    if not candidate.is_file():
        return None
    command = str(candidate)
    return command if _bash_works(command) else None


BASH = _find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="需要可用的 bash（Windows 用 Git Bash，POSIX 用 bash）")

# 用导出的 shell 函数替代 uv：不联网、不安装依赖，只记录钩子检查时的 git 状态。
# 注意不要用 PIPE 捕获输出：DSH 沙箱里 Node/Python 的管道 stdio 可能被拒绝。
_HOOK_DRIVER = r"""
uv() {
  printf 'CALL %s\n' "$*" >> "$UV_LOG"
  git status --porcelain >> "$UV_LOG"
  printf '%s\n' '---' >> "$UV_LOG"
  if [ "${UV_CONFLICT:-}" = "1" ]; then
    printf 'conflict\n' > b.txt
  fi
}
export -f uv
bash "$HOOK"
"""


def _git(repo, *args):
    subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _init_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "hook-test@example.com")
    _git(repo, "config", "user.name", "Hook Test")
    _git(repo, "config", "commit.gpgsign", "false")
    no_hooks = tmp_path / "no-hooks"
    no_hooks.mkdir()
    _git(repo, "config", "core.hooksPath", no_hooks.as_posix())
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    _git(repo, "add", "a.txt", "b.txt")
    _git(repo, "commit", "-qm", "init")
    return repo


def _run_hook(repo, tmp_path, extra_env=None):
    log = tmp_path / "uv.log"
    out = tmp_path / "hook.out"
    env = os.environ.copy()
    env.pop("GIT_INDEX_FILE", None)  # 外层 git commit -a/-o 的临时 index 不能漏进子仓
    env.update({"HOOK": HOOK.as_posix(), "UV_LOG": log.as_posix()})
    if extra_env:
        env.update(extra_env)
    with out.open("wb") as stream:
        completed = subprocess.run(
            [BASH, "-c", _HOOK_DRIVER],
            cwd=repo,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=60,
        )
    output = out.read_text(encoding="utf-8", errors="replace")
    uv_log = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    return completed.returncode, output, uv_log


def test_stashes_unstaged_changes_before_running_checks(tmp_path):
    """有未暂存改动时先 stash，检查完再恢复；暂存内容保持可见。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("a staged\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    (repo / "b.txt").write_text("b unstaged\n", encoding="utf-8")

    code, output, uv_log = _run_hook(repo, tmp_path)

    assert code == 0, output
    assert "CALL run ruff check ." in uv_log
    assert "CALL run pytest" in uv_log
    assert "M  a.txt" in uv_log
    assert "b.txt" not in uv_log
    assert (repo / "b.txt").read_text(encoding="utf-8").replace("\r\n", "\n") == "b unstaged\n"


def test_without_staged_changes_falls_back_to_worktree(tmp_path):
    """没有暂存内容时不做 stash，按工作树内容检查并在 stderr 说明。"""
    repo = _init_repo(tmp_path)
    (repo / "b.txt").write_text("b unstaged\n", encoding="utf-8")

    code, output, uv_log = _run_hook(repo, tmp_path)

    assert code == 0, output
    assert "没有暂存内容" in output
    assert "CALL run ruff check ." in uv_log
    assert " M b.txt" in uv_log


def test_overlapping_file_falls_back_without_stashing(tmp_path):
    """同一文件既有暂存又有未暂存改动时无法安全 stash，退回工作树检查。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("a staged\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    (repo / "a.txt").write_text("a unstaged\n", encoding="utf-8")

    code, output, uv_log = _run_hook(repo, tmp_path)

    assert code == 0, output
    assert "同时有暂存与未暂存改动" in output
    assert "CALL run ruff check ." in uv_log
    assert "MM a.txt" in uv_log
    assert (repo / "a.txt").read_text(encoding="utf-8").replace("\r\n", "\n") == "a unstaged\n"


def test_stash_restore_conflict_fails_without_losing_stash(tmp_path):
    """恢复 stash 冲突时不能假装成功，改动要留在 stash 里等人工处理。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("a staged\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    (repo / "b.txt").write_text("b unstaged\n", encoding="utf-8")

    code, output, _ = _run_hook(repo, tmp_path, {"UV_CONFLICT": "1"})

    assert code == 1, output
    assert "未能自动恢复未暂存改动" in output
    assert "改动仍在 stash 里" in output


def test_temporary_index_falls_back_to_worktree(tmp_path):
    """git commit -a/-o 的临时 index 无法对应工作树，钩子按工作树检查。"""
    repo = _init_repo(tmp_path)
    (repo / "a.txt").write_text("a staged\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    temp_index = (tmp_path / "tmp-index").as_posix()

    code, output, uv_log = _run_hook(repo, tmp_path, {"GIT_INDEX_FILE": temp_index})

    assert code == 0, output
    assert "使用临时 index" in output
    assert "CALL run ruff check ." in uv_log
