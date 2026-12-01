"""PushPlus 推送。

推送结果分三种：成功、失败、未配置 Token（跳过）。调用方据此决定是否影响退出码。
失败信息一律走 stderr：推送是唯一的通知通道，它挂掉时必须在日志里留得下痕，
而 stdout 承载的是执行结果正文，两者混在一起就没人分得清。
"""

import sys

import httpx

from . import config

PUSHPLUS_URL = "https://www.pushplus.plus/send"
SUCCESS_TITLE = "IP优选DNSCF推送"
FAILURE_TITLE = "cf-yx-dns DNS 更新失败"


# 解析失败的哨兵：response.json() 解析 null 时同样返回 None，用 None 兼作"解析失败"
# 就分不清两种失败，错误文案也会指错方向。
_PARSE_FAILED = object()


def _json_body(response):
    """尽力解析响应 JSON，非法 JSON 返回 _PARSE_FAILED。"""
    try:
        return response.json()
    except Exception:
        return _PARSE_FAILED


def push_plus(content, *, title=SUCCESS_TITLE):
    """发送 PushPlus 消息。

    Args:
        content: 消息正文（markdown）
        title: 消息标题

    Returns:
        bool | None: True 发送成功；False 发送失败；None 未配置 Token（跳过）
    """
    token = config.pushplus_token()
    if not token:
        print("PUSHPLUS_TOKEN 未设置，跳过消息推送")
        return None

    payload = {
        "token": token,
        "title": title,
        "content": content,
        "template": "markdown",
        "channel": "wechat",
    }
    try:
        response = httpx.post(PUSHPLUS_URL, json=payload, timeout=config.DEFAULT_TIMEOUT)
    except Exception as e:
        print(f"消息推送失败: {e}", file=sys.stderr)
        return False

    if response.status_code != 200:
        print(f"消息推送失败: HTTP {response.status_code}", file=sys.stderr)
        return False

    body = _json_body(response)
    if body is _PARSE_FAILED:
        print("消息推送失败: 响应不是合法 JSON", file=sys.stderr)
        return False

    if not isinstance(body, dict):
        print(f"消息推送失败: 响应不是 JSON 对象（{type(body).__name__}）", file=sys.stderr)
        return False

    if str(body.get("code")) != "200":
        print(f"消息推送失败: code={body.get('code')} msg={body.get('msg')}", file=sys.stderr)
        return False

    print("消息推送成功")
    return True


def failure_content(reason):
    """构造失败告警正文。

    告警正文由脚本侧生成，工作流只负责在失败分支调用脚本，避免同一条推送逻辑
    在 YAML 与 Python 里各写一份、标题与模板逐渐漂移。

    Args:
        reason: 失败原因描述

    Returns:
        str: markdown 正文
    """
    lines = [
        "## DNS 更新任务失败",
        "",
        f"- 记录名: {config.cf_dns_name() or '(未设置 CF_DNS_NAME)'}",
        f"- Zone: {config.cf_zone_id() or '(未设置 CF_ZONE_ID)'}",
        f"- 原因: {reason}",
    ]
    return "\n".join(lines)
