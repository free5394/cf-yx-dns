"""优选 IP 抓取、候选提取、校验与规范化的测试。"""

import ipaddress

import httpx
import pytest

from cf_yx_dns import config, ips


class FakeResponse:
    def __init__(self, text="", status_code=200):
        self.text = text
        self.status_code = status_code


HTML_PAGE = """
<html><body>
<div class="ip">104.16.1.1#CF-IPDB_1</div>
<div class="ip">[2606:4700::1]#CF-IPv6_IPDB_1</div>
<div class="ip">[2606:4700::2]#CF-IPv6_IPDB_2</div>
</body></html>
"""


class TestFetchIpSource:
    def test_success_first_attempt(self, monkeypatch):
        calls = []

        def fake_get(url, timeout, follow_redirects):
            calls.append((url, timeout, follow_redirects))
            return FakeResponse("<html>104.16.1.1</html>")

        monkeypatch.setattr(ips.httpx, "get", fake_get)
        assert ips.fetch_ip_source() == "<html>104.16.1.1</html>"
        assert calls == [(config.DEFAULT_CF_YX_URL, config.DEFAULT_TIMEOUT, True)]

    def test_custom_url_and_timeout(self, monkeypatch):
        monkeypatch.setenv("CF_YX_URL", "https://example.com/list")
        seen = {}

        def fake_get(url, timeout, follow_redirects):
            seen["url"] = url
            seen["timeout"] = timeout
            seen["follow_redirects"] = follow_redirects
            return FakeResponse("104.16.1.1")

        monkeypatch.setattr(ips.httpx, "get", fake_get)
        assert ips.fetch_ip_source(timeout=3) == "104.16.1.1"
        assert seen == {"url": "https://example.com/list", "timeout": 3, "follow_redirects": True}

    def test_retries_with_exponential_backoff(self, monkeypatch):
        sleeps = []
        monkeypatch.setattr(ips.httpx, "get", lambda url, timeout, follow_redirects: FakeResponse(status_code=500))
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)
        with pytest.raises(ips.IpSourceError, match="HTTP 500"):
            ips.fetch_ip_source()
        assert sleeps == [1, 2, 4, 8]

    def test_succeeds_after_retry(self, monkeypatch):
        responses = [FakeResponse(status_code=503), FakeResponse("<html>ok</html>")]
        monkeypatch.setattr(ips.httpx, "get", lambda url, timeout, follow_redirects: responses.pop(0))
        monkeypatch.setattr(ips.time, "sleep", lambda seconds: None)
        assert ips.fetch_ip_source() == "<html>ok</html>"

    def test_raises_after_all_attempts_raise(self, monkeypatch):
        def boom(url, timeout, follow_redirects):
            raise httpx.ConnectError("boom")

        monkeypatch.setattr(ips.httpx, "get", boom)
        monkeypatch.setattr(ips.time, "sleep", lambda seconds: None)
        with pytest.raises(ips.IpSourceError, match="boom"):
            ips.fetch_ip_source(max_retries=3)

    def test_programming_error_is_not_retried(self, monkeypatch):
        """非网络异常直接抛出，不重试也不退避：编程错误不该被伪装成「网络不通」。"""
        sleeps = []
        calls = []

        def boom(url, timeout, follow_redirects):
            calls.append(url)
            raise TypeError("参数拼错了")

        monkeypatch.setattr(ips.httpx, "get", boom)
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)
        with pytest.raises(TypeError):
            ips.fetch_ip_source(max_retries=5)
        assert len(calls) == 1  # 只尝试一次
        assert sleeps == []

    def test_source_url_read_once_before_retry(self, monkeypatch):
        """来源地址在进循环前读一次：配置读取失败不会被重试掩盖。"""
        reads = []

        def broken_config():
            reads.append(1)
            raise RuntimeError("配置读不出来")

        monkeypatch.setattr(ips.config, "cf_yx_url", broken_config)
        with pytest.raises(RuntimeError):
            ips.fetch_ip_source(max_retries=5)
        assert len(reads) == 1

    def test_invalid_source_url_raises_without_retry(self, monkeypatch):
        """URL 配置非法属配置错误：不重试，抛出带中文原因的 IpSourceError 交回 CLI。

        文案写「请求 URL 或代理配置无效」而不是独占归因于 ``CF_YX_URL``：``httpx`` 默认
        ``trust_env=True``，非法的 ``HTTP_PROXY`` 同样在构造客户端时抛 ``InvalidURL``。
        """
        sleeps = []
        calls = []

        def boom(url, timeout, follow_redirects):
            calls.append(url)
            raise httpx.InvalidURL("Invalid port: 'abc'")

        monkeypatch.setattr(ips.config, "cf_yx_url", lambda: "http://example.com:abc/ipTop.html")
        monkeypatch.setattr(ips.httpx, "get", boom)
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)
        with pytest.raises(ips.IpSourceError, match="请求 URL 或代理配置无效"):
            ips.fetch_ip_source(max_retries=5)
        assert len(calls) == 1
        assert sleeps == []

    def test_follows_redirects(self, monkeypatch):
        """301/302 是 CDN 边缘与 http→https 升级的常态：请求带 follow_redirects，3xx 之后仍能拿到页面。"""
        seen = []
        responses = [
            FakeResponse(status_code=301),
            FakeResponse(status_code=302),
            FakeResponse("<html>ok</html>"),
        ]

        def fake_get(url, timeout, follow_redirects):
            seen.append(follow_redirects)
            return responses.pop(0)

        monkeypatch.setattr(ips.httpx, "get", fake_get)
        monkeypatch.setattr(ips.time, "sleep", lambda seconds: None)
        assert ips.fetch_ip_source() == "<html>ok</html>"
        assert seen and all(seen)

    @pytest.mark.parametrize("status_code", [408, 429])
    def test_transient_client_error_retries(self, monkeypatch, status_code):
        """408/429 是瞬时状态：应重试，而不是按永久 4xx 立即抛出。"""
        responses = [FakeResponse(status_code=status_code), FakeResponse("<html>ok</html>")]
        calls = []
        sleeps = []

        def fake_get(url, timeout, follow_redirects):
            calls.append(url)
            return responses.pop(0)

        monkeypatch.setattr(ips.httpx, "get", fake_get)
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)

        assert ips.fetch_ip_source(max_retries=3) == "<html>ok</html>"
        assert len(calls) == 2
        assert sleeps == [1]

    @pytest.mark.parametrize("status_code", [400, 403, 404])
    def test_client_error_fails_fast_without_retry(self, monkeypatch, status_code):
        """4xx 是永久性客户端错误：只请求一次、不退避，抛出 IpSourceError 交回 CLI。"""
        sleeps = []
        calls = []

        def fake_get(url, timeout, follow_redirects):
            calls.append(url)
            return FakeResponse(status_code=status_code)

        monkeypatch.setattr(ips.httpx, "get", fake_get)
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)
        with pytest.raises(ips.IpSourceError, match=f"HTTP {status_code}"):
            ips.fetch_ip_source(max_retries=5)
        assert len(calls) == 1
        assert sleeps == []

    def test_server_error_still_retries(self, monkeypatch):
        """5xx 可能是瞬时故障，保持指数退避重试。"""
        sleeps = []
        calls = []

        def fake_get(url, timeout, follow_redirects):
            calls.append(url)
            return FakeResponse(status_code=502)

        monkeypatch.setattr(ips.httpx, "get", fake_get)
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)
        with pytest.raises(ips.IpSourceError, match="HTTP 502"):
            ips.fetch_ip_source(max_retries=3)
        assert len(calls) == 3
        assert sleeps == [1, 2]

    @pytest.mark.parametrize("max_retries", [0, -1])
    def test_invalid_max_retries_raises_without_request(self, monkeypatch, max_retries):
        """max_retries < 1 是调用方参数错误：不请求、不 sleep，并说明原因而不是伪装成网络失败。"""
        calls = []
        sleeps = []
        monkeypatch.setattr(ips.httpx, "get", lambda *args, **kwargs: calls.append(args) or FakeResponse("x"))
        monkeypatch.setattr(ips.time, "sleep", sleeps.append)
        with pytest.raises(ips.IpSourceError, match="max_retries 无效"):
            ips.fetch_ip_source(max_retries=max_retries)
        assert calls == []
        assert sleeps == []



class TestCanonicalize:
    def test_ipv4_passthrough(self):
        assert ips.canonicalize("104.16.1.1") == "104.16.1.1"

    def test_ipv6_expanded_to_compressed(self):
        assert ips.canonicalize("2606:4700:0:9623:0:0:0:82a0") == "2606:4700:0:9623::82a0"

    def test_same_address_two_forms_are_equal(self):
        assert ips.canonicalize("2606:4700:0:9623:0:0:0:82a0") == ips.canonicalize("2606:4700:0:9623::82a0")

    @pytest.mark.parametrize(
        "text",
        ["10.0.0.1", "172.16.0.1", "192.168.1.1", "127.0.0.1", "169.254.1.1", "224.0.0.1", "fc00::1", "::1"],
    )
    def test_rejects_non_public_addresses(self, text):
        assert ips.canonicalize(text) is None

    @pytest.mark.parametrize("text", ["", None, "1.2.3", "999.1.1.1", "not-an-ip", "[2606:4700::1]"])
    def test_rejects_invalid_input(self, text):
        assert ips.canonicalize(text) is None


class TestIsUsableCloudflareIpv6:
    """Cloudflare 公网 IPv6 段的 is_usable 回归钉。

    实证记录见 ``ips.is_usable`` 文档：3.10/3.12/3.14 下各公网段 is_global 均为 True；
    换运行时或升级 Python 时先跑这里，差异不会悄然破坏同步。
    """

    @pytest.mark.parametrize(
        "text",
        [
            "2606:4700::1",              # Cloudflare 主段 2606:4700::/32
            "2606:4700:4700::1111",      # 1.1.1.1 的 IPv6 邻居
            "2400:cb00:2049:1::a29f:1804",  # APNIC 段 2400:cb00::/32
            "2803:f800:50::1",           # LACNIC 段
            "2a06:98c0::1",              # AFRINIC 段
        ],
    )
    def test_cloudflare_public_ipv6_usable(self, text):
        assert ips.is_usable(ipaddress.ip_address(text)) is True


class TestRecordType:
    def test_ipv4(self):
        assert ips.record_type(ipaddress.ip_address("104.16.1.1")) == "A"

    def test_ipv6(self):
        assert ips.record_type(ipaddress.ip_address("2606:4700::1")) == "AAAA"

    def test_non_address(self):
        assert ips.record_type("104.16.1.1") is None


class TestExtractCandidates:
    def test_html_candidates_in_order_and_deduped(self):
        text = "<p>104.16.1.1</p><p>104.16.1.1</p><p>[2606:4700::1]</p>"
        assert ips.extract_candidates(text) == ["104.16.1.1", "2606:4700::1"]

    def test_comment_suffix_is_ignored(self):
        assert ips.extract_candidates("[2606:4700::1]#CF-IPv6_IPDB_1") == ["2606:4700::1"]

    def test_plain_text_list_detects_unbracketed_ipv6(self):
        text = "104.16.1.1,2606:4700::1 , 104.16.2.1"
        assert ips.extract_candidates(text) == ["104.16.1.1", "104.16.2.1", "2606:4700::1"]

    def test_newline_separated_list(self):
        assert ips.extract_candidates("104.16.1.1\n104.16.2.1") == ["104.16.1.1", "104.16.2.1"]

    def test_html_markup_tokens_are_not_candidates(self):
        """HTML 里含冒号但没有 IP 字面量形状的片段（href、时间戳、script 路径）不进候选。"""
        text = (
            '<html>\n<body>\n<a href="https://example.com/ipTop.html">列表</a>\n'
            "<title>20:08:00</title>\n<p>104.16.1.1</p>\n</body>\n</html>"
        )
        assert ips.extract_candidates(text) == ["104.16.1.1"]


class TestParseIpAddresses:
    def test_returns_canonical_list(self):
        assert ips.parse_ip_addresses(HTML_PAGE) == ["104.16.1.1", "2606:4700::1", "2606:4700::2"]

    def test_dedups_two_writings_of_same_ipv6(self):
        text = "<p>[2606:4700:0:9623:0:0:0:82a0]</p><p>[2606:4700:0:9623::82a0]</p>"
        assert ips.parse_ip_addresses(text) == ["2606:4700:0:9623::82a0"]

    def test_skips_non_public_candidates(self, capsys):
        text = "<p>10.0.0.1</p><p>104.16.1.1</p><p>127.0.0.1</p>"
        assert ips.parse_ip_addresses(text) == ["104.16.1.1"]
        assert "已跳过 2 个无效或非公网候选" in capsys.readouterr().out

    def test_none_when_no_candidate_does_not_print_error(self, capsys):
        # 错误归 CLI 报告（stderr）：库层静默返回 None，不打印「错误:」
        assert ips.parse_ip_addresses("<html>no ip here</html>") is None
        assert "错误" not in capsys.readouterr().out

    def test_none_when_all_candidates_filtered(self):
        assert ips.parse_ip_addresses("<p>192.168.1.1</p>") is None

    def test_none_for_empty_input(self):
        assert ips.parse_ip_addresses("") is None

    def test_html_page_does_not_leak_markup_into_skipped(self, capsys):
        """HTML 输入不把标记碎片当候选，因此 skipped 里不会出现 href 之类的片段。"""
        text = (
            "<html>\n<body>\n"
            '<a href="https://example.com">x</a>\n'
            "<title>20:08:00</title>\n"
            "<p>104.16.1.1</p>\n"
            "</body>\n</html>"
        )
        assert ips.parse_ip_addresses(text) == ["104.16.1.1"]
        assert "href" not in capsys.readouterr().out

    def test_skipped_preview_is_capped(self, capsys):
        """skipped 只列前几个，避免整页标记碎片刷屏。"""
        text = "<p>" + "</p><p>".join(f"10.0.0.{i}" for i in range(1, 9)) + "</p><p>104.16.1.1</p>"
        assert ips.parse_ip_addresses(text) == ["104.16.1.1"]
        out = capsys.readouterr().out
        assert "已跳过 8 个无效或非公网候选" in out
        assert out.count("10.0.0.") <= ips.SKIPPED_PREVIEW_LIMIT
        assert "其余 3 个省略" in out

    def test_repeated_same_address_collapses_to_one(self):
        """set 去重：同一地址重复出现（含两种 IPv6 写法）只保留一个。"""
        text = (
            "<p>"
            + "</p><p>".join(["104.16.1.1"] * 10 + ["[2606:4700:0:9623:0:0:0:82a0]", "[2606:4700:0:9623::82a0]"])
            + "</p>"
        )
        assert ips.parse_ip_addresses(text) == ["104.16.1.1", "2606:4700:0:9623::82a0"]
