"""优选 IP 来源的抓取、候选提取、校验与规范化。

**IP 身份以规范化字符串为准**：同一个地址无论写成压缩形式（``2606:4700::1``）还是
展开形式（``2606:4700:0:0:0:0:0:1``），解析后是同一个地址，因此 diff、去重与写回
DNS 都用同一个表示，避免同一条记录每轮被反复增删。
"""

import ipaddress
import re
import time

import httpx

from . import config

# IPv4 候选：宽松匹配，合法性由 ipaddress 兜底
_IPV4_PATTERN = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# 方括号包裹的 IPv6 候选，例如 [2606:4700::1]#CF-IPv6_IPDB_1
_IPV6_BRACKETED_PATTERN = re.compile(r"\[([0-9a-fA-F:]+)\]")
# 纯文本列表里单条候选的合法形状：只可能是 IP 字面量（十六进制数字、冒号、点）
_PLAIN_CANDIDATE_PATTERN = re.compile(r"[0-9a-fA-F:.]+")
# 判断「这是 HTML 页面」的最小依据：出现标签起始符
_HTML_HINT_PATTERN = re.compile(r"<[a-zA-Z!/]")

# 「已跳过」诊断里最多列出多少个候选，其余只报数量，避免整页标记碎片刷屏
SKIPPED_PREVIEW_LIMIT = 5

RECORD_TYPE_IPV4 = "A"
RECORD_TYPE_IPV6 = "AAAA"


class IpSourceError(RuntimeError):
    """优选 IP 来源抓取失败。

    库层只负责判定失败并携带原因，不打印错误：错误文案归 CLI 统一输出一次，避免同一原因
    被库和入口各报一遍。
    """


def fetch_ip_source(timeout=config.DEFAULT_TIMEOUT, max_retries=5):
    """抓取优选 IP 来源页面。

    请求带 ``follow_redirects=True``：来源地址常见 301/302（短链、CDN 边缘、http→https 升级），
    重定向不是失败，交给 ``httpx`` 跟到终点再判断状态码。

    重试只针对**可能自愈**的失败——``httpx.HTTPError``（连接失败、超时、代理错误等）、5xx
    与 408/429。408（请求超时）与 429（限流）是瞬时状态，按指数退避（1s/2s/4s/8s）重试，
    最后一次失败后不再等待。其余 4xx 是永久性客户端错误（404/403 之类，重试同一个地址不会
    变好），立即抛出 ``IpSourceError``，不进退避。

    ``max_retries < 1`` 是调用方参数错误：不请求、不退避，直接抛出 ``IpSourceError``。

    来源地址或代理配置非法（``httpx.InvalidURL``）属于**配置错误**：重试同一个坏地址不会
    变好，直接抛出 ``IpSourceError``。注意 ``InvalidURL`` 不只有 ``CF_YX_URL`` 会触发：
    ``httpx`` 默认 ``trust_env=True``，非法的 ``HTTP_PROXY`` 同样在构造客户端时抛它，所以
    文案写「请求 URL 或代理配置」，不独家归因到来源地址。

    **其余异常不重试、直接抛出**：重试只对「再试一次可能就好了」的情况有意义，编程错误
    （参数拼错、返回值用错之类）重试五次只会拖慢十几秒，再把它伪装成「网络不通」，最后
    连真正的原因都读不出来。同理，来源地址只在进循环前读一次，配置读取失败也不该被重试掩盖。

    Args:
        timeout: 单次请求超时时间（秒）
        max_retries: 最大尝试次数

    Returns:
        str: 页面文本

    Raises:
        IpSourceError: 参数非法、来源地址/代理配置非法、客户端错误，或重试耗尽
    """
    if max_retries < 1:
        raise IpSourceError(f"max_retries 无效（{max_retries}），至少需要 1 次尝试")

    url = config.cf_yx_url()
    last_error = None
    for attempt in range(max_retries):
        try:
            response = httpx.get(url, timeout=timeout, follow_redirects=True)
            if response.status_code == 200:
                return response.text
            if 400 <= response.status_code < 500 and response.status_code not in (408, 429):
                raise IpSourceError(f"HTTP {response.status_code}（客户端错误，不重试）")
            last_error = f"HTTP {response.status_code}"
        except httpx.InvalidURL as e:
            raise IpSourceError(f"请求 URL 或代理配置无效（CF_YX_URL / HTTP_PROXY）: {e}") from e
        except httpx.HTTPError as e:
            last_error = str(e)
        if attempt < max_retries - 1:
            time.sleep(2**attempt)
    raise IpSourceError(f"重试 {max_retries} 次后仍失败: {last_error}")


def parse_ip(text):
    """把字符串解析为 ipaddress 地址对象。

    Args:
        text: 候选字符串

    Returns:
        IPv4Address | IPv6Address | None: 非法输入返回 None
    """
    if not text:
        return None
    try:
        return ipaddress.ip_address(text.strip())
    except ValueError:
        return None


def record_type(addr):
    """地址对应的 DNS 记录类型。

    Args:
        addr: ipaddress 地址对象

    Returns:
        str | None: 'A'、'AAAA'，非地址对象返回 None
    """
    if isinstance(addr, ipaddress.IPv4Address):
        return RECORD_TYPE_IPV4
    if isinstance(addr, ipaddress.IPv6Address):
        return RECORD_TYPE_IPV6
    return None


def is_usable(addr):
    """地址是否可用作 DNS 记录。

    只接受**公网单播**地址：私有、回环、链路本地、保留等地址写进 DNS 必然不可用；
    组播也要显式排除（``ipaddress`` 的 ``is_global`` 并不覆盖组播段）。

    Python 版本差异实证（2026-10，3.10.20 / 3.12.13 / 3.14 实测）：Cloudflare 各公网
    IPv6 段（2606:4700::/32 等）样本的 ``is_global`` 判定在三个版本下均为 True，本工具
    的输入域是优选来源页面，只可能遇到公网地址或明显非法候选；已知缺口方向是极端特殊
    地址（如 2001::/23 部分保留段）在不同版本间可能被 ``is_global`` 漏放，属于「漏滤
    特殊地址」而非「误滤公网地址」，可接受。升级 Python 或更换 IP 来源时按
    ``test_is_usable_cloudflare_public_ipv6`` 回归钉校验。

    Args:
        addr: ipaddress 地址对象

    Returns:
        bool: 可用返回 True
    """
    if addr is None:
        return False
    return bool(addr.is_global and not addr.is_multicast and not addr.is_reserved and not addr.is_unspecified)


def canonicalize(text):
    """规范化一个 IP 字符串。

    非公网地址与语法非法一视同仁地返回 None（见 ``is_usable``）。

    Args:
        text: 候选字符串

    Returns:
        str | None: 规范化后的地址字符串；非法或不可用返回 None
    """
    addr = parse_ip(text)
    if not is_usable(addr):
        return None
    return str(addr)


def _clean_candidate(text):
    """清理候选字符串：去注释（``#`` 之后）、去方括号、去首尾空白。

    Returns:
        str | None: 清理结果；为空或仍含空白（说明是一整段 HTML 文本）返回 None
    """
    if not text:
        return None
    cleaned = text.strip()
    if "#" in cleaned:
        cleaned = cleaned.split("#")[0].strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    cleaned = cleaned.strip()
    if not cleaned or " " in cleaned:
        return None
    return cleaned


def extract_candidates(text):
    """从来源文本中提取 IP 候选，保持出现顺序并去重。

    两种输入格式各自走一条明确路径：HTML 页面（IPv4 直接匹配、IPv6 取方括号内内容），
    以及纯文本列表（逗号或换行分隔，用于直接喂 IP 列表的场景）。

    HTML 页面不进入纯文本分支：整页标记里有大量「含冒号且不含空格」的碎片
    （``href="https://…"``、时间戳、脚本路径），把它们当候选只会让「已跳过」诊断失真。
    判据是出现标签起始符；纯文本分支还要求单条候选能完整匹配 IP 字面量形状
    （``[0-9a-fA-F:.]+``）。

    Args:
        text: HTML 页面或纯文本

    Returns:
        list[str]: 候选字符串（尚未校验）
    """
    candidates = list(_IPV4_PATTERN.findall(text))
    candidates.extend(_IPV6_BRACKETED_PATTERN.findall(text))

    # 纯文本列表路径：无方括号的 IPv6 也要能识别；HTML 页面不走这条路径
    if not _HTML_HINT_PATTERN.search(text) and ("," in text or "\n" in text):
        for item in text.replace("\n", ",").split(","):
            cleaned = _clean_candidate(item)
            if cleaned and ":" in cleaned and _PLAIN_CANDIDATE_PATTERN.fullmatch(cleaned):
                candidates.append(cleaned)

    return list(dict.fromkeys(candidates))


def parse_ip_addresses(page_text):
    """解析来源文本，返回可用的优选 IP 列表。

    非公网候选（私有/保留/回环等）与语法非法候选一并过滤，并打印跳过数量与最多
    ``SKIPPED_PREVIEW_LIMIT`` 个样例（其余只报数量）。
    错误归 CLI 报告（stderr）：无可用 IP 时不打印错误，静默返回 None，由 CLI 统一报错。

    Args:
        page_text: HTML 页面或纯文本

    Returns:
        list[str] | None: 规范化 IP 列表（去重保序）；无可用 IP 返回 None
    """
    if not page_text:
        return None

    candidates = extract_candidates(page_text)

    usable = []
    seen = set()
    skipped = []
    for candidate in candidates:
        canonical = canonicalize(candidate)
        if canonical is None:
            skipped.append(candidate)
        elif canonical not in seen:
            seen.add(canonical)
            usable.append(canonical)

    if not usable:
        return None

    if skipped:
        preview = skipped[:SKIPPED_PREVIEW_LIMIT]
        omitted = len(skipped) - len(preview)
        message = f"已跳过 {len(skipped)} 个无效或非公网候选: {preview}"
        if omitted:
            message += f"（其余 {omitted} 个省略）"
        print(message)
    print(f"解析到 {len(usable)} 个有效 IP 地址")
    return usable
