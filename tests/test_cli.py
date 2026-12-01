"""命令行入口的测试：退出码、演练/检查模式、失败上报与组合根。"""

from types import SimpleNamespace

import httpx
import pytest
from cloudflare import APIError as CloudflareAPIError

from cf_yx_dns import cf_records, cli

NAME = "dns.example.com"


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    """仓库根目录存在 .env，测试统一屏蔽，避免真实配置泄漏进断言。"""
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)


@pytest.fixture(autouse=True)
def store_factory(monkeypatch):
    """记录存储由 CLI 组合根创建：替身工厂记录每次构造的参数，供断言核对配置与复用。"""
    created = []

    def fake_factory(**kwargs):
        created.append(SimpleNamespace(**kwargs))
        return created[-1]

    monkeypatch.setattr(cli.cf_record_store, "CloudflareRecordStore", fake_factory)
    return created


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("CF_API_TOKEN", "token")
    monkeypatch.setenv("CF_ZONE_ID", "zone-id")
    monkeypatch.setenv("CF_DNS_NAME", NAME)
    monkeypatch.setenv("PUSHPLUS_TOKEN", "pp-token")


def stub_source(monkeypatch, target_ips=("104.16.1.1",)):
    monkeypatch.setattr(cli.ips, "fetch_ip_source", lambda: "<html>page</html>")
    monkeypatch.setattr(cli.ips, "parse_ip_addresses", lambda page_text: list(target_ips) or None)


def stub_plan(monkeypatch, plan):
    monkeypatch.setattr(cli.cf_records, "plan_sync", lambda name, target_ips, store: plan)


def make_plan(to_create=(), to_delete=()):
    return cf_records.SyncPlan(to_create=list(to_create), to_delete=list(to_delete), proxied_by_type={})


def _managed_record(content):
    return cf_records.ManagedRecord(id="rec-x", name=NAME, type="A", content=content, proxied=False)


class _DuplicateRecordStore:
    """只实现 apply_sync 用到的两个操作：建记录必报「已存在」，列记录返回那条记录。"""

    def __init__(self, record):
        self.record = record

    def list_records(self, name):
        return [self.record]

    def create_record(self, name, record_type, content, *, proxied=False):
        raise cf_records.RecordAlreadyExists("An identical record already exists.", 81058)


class TestPreconditions:
    def test_dry_run_and_check_are_mutually_exclusive(self, monkeypatch):
        monkeypatch.setattr(cli.notify, "push_plus", _forbid_push)

        with pytest.raises(SystemExit) as exc_info:
            cli.main(["--dry-run", "--check"])

        assert exc_info.value.code == 2

    def test_missing_env_returns_1(self, monkeypatch, capsys):
        for name in ("CF_API_TOKEN", "CF_ZONE_ID", "CF_DNS_NAME"):
            monkeypatch.delenv(name, raising=False)

        assert cli.main([]) == 1
        assert "缺少必要的环境变量" in capsys.readouterr().err

    def test_fetch_failure_returns_1(self, monkeypatch, env, capsys):
        monkeypatch.setattr(cli.ips, "fetch_ip_source", lambda: None)

        assert cli.main([]) == 1
        assert "无法获取优选 IP" in capsys.readouterr().err

    def test_parse_failure_returns_1(self, monkeypatch, env, capsys):
        stub_source(monkeypatch, target_ips=())

        assert cli.main([]) == 1
        assert "未解析到有效 IP 地址" in capsys.readouterr().err

    def test_plan_api_error_returns_1(self, monkeypatch, env, capsys):
        """Cloudflare 接口报错仍走原来的提示（#21：只把未知异常让出去）。"""
        stub_source(monkeypatch)
        monkeypatch.setattr(cli.cf_records, "plan_sync", _raise_api_error)

        assert cli.main([]) == 1
        assert "获取现有 DNS 记录失败" in capsys.readouterr().err

    def test_plan_http_error_returns_1(self, monkeypatch, env, capsys):
        """传输层错误（httpx.HTTPError）同样是「获取现有 DNS 记录失败」。"""
        stub_source(monkeypatch)
        monkeypatch.setattr(cli.cf_records, "plan_sync", _raise_http_error)

        assert cli.main([]) == 1
        assert "获取现有 DNS 记录失败" in capsys.readouterr().err

    def test_unexpected_error_keeps_traceback_on_stderr(self, monkeypatch, env, capsys):
        """编程错误不能被包装成「获取 DNS 记录失败」：traceback 必须留在 stderr（#21）。"""
        stub_source(monkeypatch)
        monkeypatch.setattr(cli.cf_records, "plan_sync", _raise_programming_error)

        assert cli.main([]) == 1

        err = capsys.readouterr().err
        assert "Traceback (most recent call last)" in err
        assert "boom: 编程错误" in err
        assert "获取现有 DNS 记录失败" not in err

    def test_empty_target_guard_returns_1(self, monkeypatch, env, capsys):
        stub_source(monkeypatch)
        monkeypatch.setattr(cli.cf_records, "plan_sync", _raise_sync_error)

        assert cli.main([]) == 1
        assert "拒绝同步" in capsys.readouterr().err


def _raise_api_error(name, target_ips, store):
    raise CloudflareAPIError("api down", request=_request(), body=None)


def _raise_http_error(name, target_ips, store):
    raise httpx.ConnectError("connection refused")


def _raise_programming_error(name, target_ips, store):
    raise RuntimeError("boom: 编程错误")


def _request():
    """构造一个不发出请求的 httpx 请求对象，供 APIError 使用。"""
    return httpx.Request("GET", "https://api.cloudflare.com/client/v4/zones/zone-id/dns_records")


def _raise_sync_error(name, target_ips, store):
    raise cf_records.DnsSyncError("目标 IP 列表为空，拒绝同步")


class TestCompositionRoot:
    def test_creates_one_store_from_config_and_passes_it_to_both_verbs(self, monkeypatch, env, store_factory):
        """组合根只造一个存储（配置在构造时读取），两个同步动词接收同一个实例。"""
        stub_source(monkeypatch)
        seen = {}

        def fake_plan(name, target_ips, store):
            seen["plan"] = store
            return make_plan(["104.16.2.2"])

        def fake_apply(name, plan, store):
            seen["apply"] = store
            return [f"ip:104.16.2.2 解析 {name} 成功"]

        monkeypatch.setattr(cli.cf_records, "plan_sync", fake_plan)
        monkeypatch.setattr(cli.cf_records, "apply_sync", fake_apply)
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: True)

        assert cli.main([]) == 0

        assert len(store_factory) == 1  # 一次运行只构造一个存储
        assert store_factory[0].api_token == "token"
        assert store_factory[0].zone_id == "zone-id"
        assert seen["plan"] is store_factory[0] is seen["apply"]  # 两个动词共用同一个存储


class TestDryRun:
    def test_prints_plan_without_writing_or_pushing(self, monkeypatch, env, capsys):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"], [_managed_record("104.16.9.9")]))
        monkeypatch.setattr(cli.cf_records, "apply_sync", _forbid_call)
        monkeypatch.setattr(cli.notify, "push_plus", _forbid_push)

        assert cli.main(["--dry-run"]) == 0

        out = capsys.readouterr().out
        assert "[演练模式] 将新增 1 条" in out
        assert "[演练模式] 将删除 1 条" in out

    def test_dry_run_without_diff_still_exits_0(self, monkeypatch, env):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan())
        monkeypatch.setattr(cli.cf_records, "apply_sync", _forbid_call)

        assert cli.main(["--dry-run"]) == 0


def _forbid_call(*args, **kwargs):
    pytest.fail("演练/检查模式不应执行写操作")


def _forbid_push(*args, **kwargs):
    pytest.fail("演练/检查模式不应推送")


class TestCheck:
    def test_drift_returns_1_without_writing(self, monkeypatch, env, capsys):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(cli.cf_records, "apply_sync", _forbid_call)
        monkeypatch.setattr(cli.notify, "push_plus", _forbid_push)

        assert cli.main(["--check"]) == 1
        assert "检测到差量" in capsys.readouterr().out

    def test_no_drift_returns_0(self, monkeypatch, env, capsys):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan())
        monkeypatch.setattr(cli.cf_records, "apply_sync", _forbid_call)

        assert cli.main(["--check"]) == 0
        assert "无差量" in capsys.readouterr().out


class TestRealRun:
    def test_success_returns_0_and_pushes_summary(self, monkeypatch, env, capsys):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: [f"ip:104.16.2.2 解析 {name} 成功"],
        )
        pushed = {}
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: pushed.update(content=content))

        assert cli.main([]) == 0
        assert "104.16.2.2 解析 dns.example.com 成功" in pushed["content"]
        assert "失败" not in pushed["content"]

    def test_operation_failure_returns_1_and_reports_failure(self, monkeypatch, env, capsys):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: ["失败: ip:104.16.2.2 新增 dns.example.com 失败 - api down"],
        )
        pushed = {}
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: pushed.update(content=content))

        assert cli.main([]) == 1

        # 失败前缀由 apply_sync 内聚产出，CLI 只拼接推送、不再二次加工
        assert pushed["content"] == "失败: ip:104.16.2.2 新增 dns.example.com 失败 - api down"
        assert "存在 1 项 DNS 操作失败" in capsys.readouterr().err

    def test_failure_detection_follows_the_shared_prefix(self, monkeypatch, env, capsys):
        """退出码判据与消息产出共用同一个常量：改前缀不会让真实失败被当成 exit 0（#2）。"""
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(cf_records, "FAILURE_PREFIX", "ERROR: ")
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: ["ERROR: ip:104.16.2.2 新增 dns.example.com 失败 - api down"],
        )
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: True)

        assert cli.main([]) == 1
        assert "存在 1 项 DNS 操作失败" in capsys.readouterr().err

    def test_success_after_prefix_change_is_not_a_failure(self, monkeypatch, env, capsys):
        """前缀改了也不误判：成功消息不以该前缀开头，退出码仍为 0（#2）。"""
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(cf_records, "FAILURE_PREFIX", "ERROR: ")
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: [f"ip:104.16.2.2 解析 {name} 成功"],
        )
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: True)

        assert cli.main([]) == 0
        assert "DNS 操作失败" not in capsys.readouterr().err

    def test_messages_are_printed_one_per_line(self, monkeypatch, env, capsys):
        """多条结果按行打印，而不是把 list 的 repr 压成一行（#3）。"""
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: [
                f"ip:104.16.2.2 解析 {name} 成功",
                "ip:104.16.1.1 删除旧记录成功",
            ],
        )
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: True)

        assert cli.main([]) == 0

        out = capsys.readouterr().out
        assert f"ip:104.16.2.2 解析 {NAME} 成功\nip:104.16.1.1 删除旧记录成功" in out
        assert "['ip:" not in out

    def test_no_changes_skips_push(self, monkeypatch, env):
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan())
        monkeypatch.setattr(cli.cf_records, "apply_sync", lambda name, plan, store: [])
        monkeypatch.setattr(cli.notify, "push_plus", _forbid_push)

        assert cli.main([]) == 0

    def test_duplicate_record_exits_0(self, monkeypatch, env, capsys):
        """重叠运行撞上「记录已存在」：目标已达成，退出码 0 且推送里没有失败项（issue #9）。"""
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(
            cli.cf_record_store,
            "CloudflareRecordStore",
            lambda **kwargs: _DuplicateRecordStore(_managed_record("104.16.2.2")),
        )
        pushed = {}
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: pushed.update(content=content))

        assert cli.main([]) == 0
        assert "视为成功" in pushed["content"]
        assert "失败" not in pushed["content"]
        assert "DNS 操作失败" not in capsys.readouterr().err

    def test_push_failure_warns_on_stderr_but_exits_0(self, monkeypatch, env, capsys):
        """推送失败不改退出码（GLOSSARY「推送通道」），但必须在 stderr 留一条总结警告。"""
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: [f"ip:104.16.2.2 解析 {name} 成功"],
        )
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: False)

        assert cli.main([]) == 0
        assert "警告: 同步结果推送失败" in capsys.readouterr().err

    def test_push_skip_without_token_prints_no_warning(self, monkeypatch, env, capsys):
        """未配置 Token 是「跳过」不是「失败」，不该产生警告噪音。"""
        stub_source(monkeypatch)
        stub_plan(monkeypatch, make_plan(["104.16.2.2"]))
        monkeypatch.setattr(
            cli.cf_records,
            "apply_sync",
            lambda name, plan, store: [f"ip:104.16.2.2 解析 {name} 成功"],
        )
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: None)

        assert cli.main([]) == 0
        assert "警告" not in capsys.readouterr().err


class TestNotifyFailure:
    def test_sends_alert_and_returns_0(self, monkeypatch, env):
        sent = {}

        def fake_push(content, **kwargs):
            sent.update(content=content, **kwargs)
            return True

        monkeypatch.setattr(cli.notify, "push_plus", fake_push)

        assert cli.main(["--notify-failure", "抓取优选 IP 失败"]) == 0
        assert sent["title"] == cli.notify.FAILURE_TITLE
        assert "抓取优选 IP 失败" in sent["content"]
        assert NAME in sent["content"]

    def test_without_token_still_returns_0(self, monkeypatch, env):
        monkeypatch.delenv("PUSHPLUS_TOKEN")
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: None)

        assert cli.main(["--notify-failure", "boom"]) == 0

    def test_push_failure_returns_1(self, monkeypatch, env):
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: False)

        assert cli.main(["--notify-failure", "boom"]) == 1

    def test_does_not_require_cf_env(self, monkeypatch):
        for name in ("CF_API_TOKEN", "CF_ZONE_ID", "CF_DNS_NAME"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(cli.notify, "push_plus", lambda content, **kwargs: True)

        assert cli.main(["--notify-failure", "boom"]) == 0
