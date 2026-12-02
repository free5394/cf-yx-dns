"""Cloudflare DNS 记录的差量计算与同步。

本工具只管辖 A/AAAA 两类记录（见 ``docs/adr/0001-dns-record-management-scope.md``）：
查询按类型收敛，同名的其他类型记录（CNAME/TXT/MX…）既不会被读取，也不会被删除。

两个同步动词（``plan_sync`` / ``apply_sync``）把**记录存储**作为显式依赖接收，自己不再
创建 Cloudflare 客户端：它们只认识「列出记录名下的管辖记录、新建一条记录、删除一条记录」
这三个业务操作与 ``ManagedRecord`` 值类型，不认识 SDK、Zone、Token 与 TTL。谁接触网络由
传入的实现决定 —— Cloudflare 实现在 ``cf_record_store``，测试注入替身即可。

失败语义：记录存储的写操作失败即抛异常，由 ``apply_sync`` 统一收集成成功/失败消息 ——
不存在「返回错误字符串却被当成成功」的中间态；新增阶段出现失败时删除阶段整体跳过，
避免这次同步对记录名做减法。

例外是「内容完全相同的记录已存在」（Cloudflare 81058）：那说明目标状态已经达成，
记录存储把它翻成 ``RecordAlreadyExists``，同步层复查到设置一致的记录后按成功处理。
"""

import sys
from dataclasses import dataclass, field

from . import ips

# 本工具管辖的记录类型
MANAGED_TYPES = (ips.RECORD_TYPE_IPV4, ips.RECORD_TYPE_IPV6)

# 失败消息的统一前缀：消息在这里产出、CLI 在这里判定，两边共用同一个常量。
# 分开各写一份字面量时，改文案就会让真实失败被漏判成成功（退出码 0）。
FAILURE_PREFIX = "失败: "


class DnsSyncError(RuntimeError):
    """同步前置条件不满足（区别于 Cloudflare API 报错）。"""


class RecordAlreadyExists(RuntimeError):
    """记录存储报告「内容完全相同的记录已存在」（Cloudflare 81058）。

    由记录存储实现抛出（它才认识 SDK 的错误码），同步层据此判断「目标状态已达成」而不是
    「新增失败」——重叠运行下这一轮算出的新增，另一轮可能已经建好了。

    Args:
        message: 原始报错文本
        code: Cloudflare 错误码（81058）
    """

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


class RecordNotFound(RuntimeError):
    """记录存储报告「要删的记录已不存在」。

    由记录存储实现抛出（它才认识 SDK 的状态码），同步层据此把删除按成功处理：目标状态
    「这条旧记录不在了」已经达成，重叠运行或人工在控制台删过都会走到这里。
    """


@dataclass(frozen=True)
class ManagedRecord:
    """一条受管辖的现有 DNS 记录。

    Args:
        id: Cloudflare 记录 ID
        name: 记录名
        type: 记录类型（A/AAAA）
        content: 记录内容（IP 字符串）
        proxied: 是否走 Cloudflare 代理
    """

    id: str
    name: str
    type: str
    content: str
    proxied: bool


@dataclass(frozen=True)
class SyncPlan:
    """一次差量同步的计划（只读计算结果，不含任何写操作）。

    Args:
        to_create: 待新增的规范化 IP 列表
        to_delete: 待删除的现有记录列表
        proxied_by_type: 新建记录按记录类型应沿用的 proxied 值
    """

    to_create: list = field(default_factory=list)
    to_delete: list = field(default_factory=list)
    proxied_by_type: dict = field(default_factory=dict)

    @property
    def is_empty(self):
        """是否没有任何待办（记录已与优选 IP 一致）。"""
        return not self.to_create and not self.to_delete


def _validate_record_name(name):
    """校验 DNS 记录名，返回原值。

    只做同步层必须自己保证的结构校验：SDK 对 name 的校验要发一次请求才会报错，而且
    新增阶段逐条处理 IP 时，错误容易被误读成 IP 问题。这里先拒掉空名、首尾空白、过长
    名称与空 label，不猜允许字符集（记录名可能含 ``*``、``_`` 等合法字符）。末尾的根点
    （``example.com.``）是合法的绝对名，校验 label 时先去掉，返回值保持原样。

    Args:
        name: DNS 记录名

    Returns:
        str: 原记录名（未做改写）

    Raises:
        DnsSyncError: 记录名不是非空字符串、首尾有空白、总长超过 253、label 为空或超过 63，
            或含空白/控制字符
    """
    if not isinstance(name, str) or not name.strip():
        raise DnsSyncError(f"记录名非法: {name!r}")
    if name != name.strip():
        raise DnsSyncError(f"记录名非法（首尾含空白）: {name!r}")
    bare = name[:-1] if name.endswith(".") else name
    if len(bare) > 253:
        raise DnsSyncError(f"记录名非法（长度超过 253）: {name!r}")
    for label in bare.split("."):
        if not label:
            raise DnsSyncError(f"记录名非法（存在空 label）: {name!r}")
        if len(label) > 63:
            raise DnsSyncError(f"记录名非法（label 超过 63）: {name!r}")
        if any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in label):
            raise DnsSyncError(f"记录名非法（含空白或控制字符）: {name!r}")
    return name


def _canonical_create_target(name, ip):
    """把一条待新增的 IP 校验并规范化成记录存储要写入的字段。

    校验与规范化属于同步层：记录存储的实现只管写入，不必各自重复一次业务判断。

    Args:
        name: DNS 记录名
        ip: IP 地址（写入前规范化）

    Returns:
        tuple[str, str]: (记录类型, 规范化 IP)

    Raises:
        DnsSyncError: 记录名非法，或 IP 非法
    """
    _validate_record_name(name)
    addr = ips.parse_ip(ip)
    if addr is None:
        raise DnsSyncError(f"IP 非法: {ip!r}")
    return ips.record_type(addr), str(addr)


def _content_key(value):
    """内容在身份键里的规范化形式：合法 IP 取规范写法，非 IP（历史遗留）退回原始字符串。"""
    return ips.canonicalize(value) or value


def _comparison_key(record):
    """记录的身份键：记录类型 + 规范化 IP。

    身份里必须带类型，因为 A 与 AAAA 是两条彼此独立的记录。若历史或外部数据里存在
    「A 记录存 IPv6」这种类型与内容族不匹配的记录，只按内容比较会把目标 IPv6 判成
    「已存在」：AAAA 不创建、这条异常记录也不删除，目标状态永远不达成。

    内容不是公网 IP（异常数据、历史遗留）时退化为原始字符串，仍会被判为「需要删除」。

    Args:
        record: 一条受管辖的记录

    Returns:
        tuple: (记录类型, 规范化内容)
    """
    return (record.type, _content_key(record.content))


def _target_key(ip):
    """目标 IP 的身份键：类型由地址族推导，内容也规范化，与 ``_comparison_key`` 对齐。

    两边都做规范化，键才真正可比：调用方即使传进来 IPv6 的展开写法，也能与现有记录的
    压缩写法命中同一条目，不会凭空多出一次「新增 + 删除」。

    Args:
        ip: 目标 IP 字符串

    Returns:
        tuple: (记录类型, 规范化 IP)；IP 非法时类型为 None，不会匹配任何现有记录，
            随后在建记录阶段被 ``_canonical_create_target`` 判为失败
    """
    return (ips.record_type(ips.parse_ip(ip)), _content_key(ip))


def compute_diff(existing_records, target_ips):
    """计算差量。

    目标 IP 在这里统一规范化：``SyncPlan.to_create`` 承诺是「规范化 IP 列表」，这个承诺
    必须由本函数自己兑现——否则调用方传 IPv6 展开写法时，``--dry-run`` 会打印未规范化
    的字符串，同一地址的两种写法也去不了重。写入阶段本来也会规范化，落到 Cloudflare 的
    值不受影响。

    Args:
        existing_records: 受管辖类型下的现有记录
        target_ips: 目标 IP 列表（允许含非规范写法的合法地址）

    Returns:
        tuple[list[str], list[ManagedRecord]]: (待新增 IP 列表, 待删除记录列表)
    """
    target = list(dict.fromkeys(_content_key(ip) for ip in target_ips))
    target_keys = {_target_key(ip) for ip in target}
    existing_keys = {_comparison_key(record) for record in existing_records}
    to_create = [ip for ip in target if _target_key(ip) not in existing_keys]
    to_delete = [record for record in existing_records if _comparison_key(record) not in target_keys]
    return to_create, to_delete


def _resolve_proxied(existing_records, record_type):
    """新建该类型记录时应沿用的 proxied 值。

    现有同类记录的取值一致时沿用；没有同类记录时用 False（Cloudflare 默认值）；取值
    不一致时不猜测，退回 False 并告警。
    """
    values = {record.proxied for record in existing_records if record.type == record_type}
    if len(values) == 1:
        return values.pop()
    if len(values) > 1:
        print(f"警告: 现有 {record_type} 记录的 proxied 取值不一致，新建记录使用 False", file=sys.stderr)
    return False


def plan_sync(name, target_ips, store):
    """算出本次同步计划，不做任何写操作。

    Args:
        name: DNS 记录名
        target_ips: 目标 IP 列表（允许含非规范写法的合法地址，函数内部统一规范化）
        store: 记录存储（只用到「列出记录名下的管辖记录」这一操作）

    Returns:
        SyncPlan: 差量计划

    Raises:
        DnsSyncError: 记录名非法，或目标 IP 列表为空 —— 空列表时拒绝同步，绝不执行删除，
            避免上游解析异常把该记录名的解析清空
    """
    name = _validate_record_name(name)
    if not target_ips:
        raise DnsSyncError("目标 IP 列表为空，拒绝同步（不执行任何新增或删除）")

    existing_records = store.list_records(name)
    to_create, to_delete = compute_diff(existing_records, target_ips)

    proxied_by_type = {}
    for record_type in MANAGED_TYPES:
        if any(ips.record_type(ips.parse_ip(ip)) == record_type for ip in to_create):
            proxied_by_type[record_type] = _resolve_proxied(existing_records, record_type)

    print(f"待新增 {len(to_create)} 条，待删除 {len(to_delete)} 条")
    if not to_create and not to_delete:
        print(f"{name} 的 DNS 记录已与优选 IP 一致，无需更新")

    return SyncPlan(to_create=to_create, to_delete=to_delete, proxied_by_type=proxied_by_type)


def _has_identical_record(store, name, record_type, content, proxied):
    """复查记录名下的现有记录里，有没有与目标完全一致（类型 + 内容 + proxied）的一条。

    ``RecordAlreadyExists`` 只说明「有一条同内容记录」，Cloudflare 81058 的文案虽然写着
    "identical settings"，但错误码契约不等于设置一定一致：若 API 对「内容相同、proxied 不同」
    也回同一个码，直接当成功就会掩盖「目标其实没达成」。所以吞掉之前先看一眼实际记录。

    复查本身失败（列记录报错）时返回 False —— 无法确认就按失败处理（fail-closed），宁可
    报红一次，也不要把未知状态记成成功。失败原因打到 stderr：否则「按失败处理」的结果
    看起来和「设置确实不一致」一模一样，排查时无从下手。

    Args:
        store: 记录存储（用到「列出记录名下的管辖记录」这一操作）
        name: DNS 记录名
        record_type: 目标记录类型（A/AAAA）
        content: 目标记录内容（已规范化）
        proxied: 目标记录的 proxied 取值

    Returns:
        bool: 存在完全一致的记录时为 True
    """
    target = (record_type, _content_key(content), proxied)
    try:
        records = store.list_records(name)
    except Exception as error:
        print(f"警告: 复查 {name} 现有记录失败，本次按新增失败处理: {error}", file=sys.stderr)
        return False
    return any((record.type, _content_key(record.content), record.proxied) == target for record in records)


@dataclass
class _ApplyState:
    """``apply_sync`` 两个阶段共享的收集状态。"""

    messages: list[str] = field(default_factory=list)
    create_failed: bool = False


def _execute_creates(name, plan, store, state):
    """执行新增阶段，把消息与失败标记写进 ``state``。"""
    for ip in plan.to_create:
        try:
            record_type, content = _canonical_create_target(name, ip)
        except Exception as e:
            state.messages.append(f"{FAILURE_PREFIX}ip:{ip} 新增 {name} 失败 - {e}")
            state.create_failed = True
            continue
        proxied = plan.proxied_by_type.get(record_type, False)
        try:
            store.create_record(name, record_type, content, proxied=proxied)
        except RecordAlreadyExists as error:
            if not _has_identical_record(store, name, record_type, content, proxied):
                state.messages.append(f"{FAILURE_PREFIX}ip:{ip} 新增 {name} 失败 - {error}")
                state.create_failed = True
                continue
            state.messages.append(f"ip:{content} 已存在 {name}（Cloudflare {error.code}），视为成功")
            continue
        except Exception as e:
            state.messages.append(f"{FAILURE_PREFIX}ip:{ip} 新增 {name} 失败 - {e}")
            state.create_failed = True
            continue
        state.messages.append(f"ip:{content} 解析 {name} 成功")


def _execute_deletes(plan, store, state):
    """执行删除阶段，把消息写进 ``state``。"""
    for record in plan.to_delete:
        try:
            store.delete_record(record.id)
        except RecordNotFound:
            # 记录已经不在了：删除的意图已达成，按成功记账（重叠运行、人工删过都会到这里）
            state.messages.append(f"ip:{record.content} 删除旧记录成功（记录已不存在）")
            continue
        except Exception as e:
            state.messages.append(f"{FAILURE_PREFIX}ip:{record.content} 删除旧记录失败 - {e}")
            continue
        state.messages.append(f"ip:{record.content} 删除旧记录成功")


def apply_sync(name, plan, store):
    """按计划执行同步：先新增缺失记录，再删除多余旧记录。

    先增后删保证同步过程中该记录名始终保有可用的解析记录（见
    ``docs/adr/0002-create-before-delete-sync-order.md``）；单条失败不中断其余条目，
    也不做事务回滚。

    **新增阶段只要有一条失败，就整体跳过删除阶段**：删除是减法，此刻执行会让记录名
    从「新旧并存的超集」缩成子集，极端情况下（唯一一条旧记录被删、新增又失败）会把
    该记录名的解析清空 —— 正是先增后删要避免的中断。跳过删除后旧记录仍在，下一次
    执行会重新收敛；因此不做按记录类型的部分删除，避免出现「A 删了、AAAA 留着」这种
    更难解释的半收敛状态。

    消息在此一次性产出最终文案（失败消息自带 ``FAILURE_PREFIX`` 前缀），推送内容只有一个来源，
    CLI 不再二次加工。

    例外是「内容完全相同的记录已存在」（Cloudflare 81058，由记录存储翻成
    ``RecordAlreadyExists``）：那说明目标状态已经达成 —— 重叠运行下这一轮要新增的记录，
    另一轮可能刚建好。此时复查到设置一致的记录就按成功处理、不置 ``create_failed``，
    删除阶段照常执行，让这一轮就收敛，而不是白等一轮。复查不通过（记录不存在或设置不同）
    仍按失败处理：吞掉它才是真丢信息。

    Args:
        name: DNS 记录名
        plan: ``plan_sync`` 算出的计划
        store: 记录存储（用到「列出记录名下的管辖记录」「新建一条记录」「删除一条记录」三个操作）

    Returns:
        list[str]: 最终消息列表（成功与失败按发生顺序混排，失败自带前缀；
            跳过删除时追加一条「跳过: …」说明）
    """
    state = _ApplyState()
    _execute_creates(name, plan, store, state)

    if state.create_failed and plan.to_delete:
        state.messages.append(
            f"跳过: 新增阶段存在失败，本次不删除 {len(plan.to_delete)} 条旧记录"
            "（保持现有解析，待下次执行收敛）"
        )
        return state.messages

    _execute_deletes(plan, store, state)
    return state.messages
