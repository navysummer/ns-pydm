"""DM8 协议错误 → DB-API 异常 映射。

msgId（响应头 offset 10）为 0 表示成功；< 0 为 DM 内部错误码。
映射到 DB-API 2.0 异常层级（nspydm._dbapi_base 中定义）。
"""

from __future__ import annotations


class DmProtocolError(Exception):
    """协议层错误（非 DB-API 层级）。"""


def classify(msg_id: int, text: str = "") -> type:
    """把 DM 内部错误码映射为 DB-API 异常类。

    返回 nspydm._dbapi_base 中的异常类；未知码默认 OperationalError。
    """
    from .. import _dbapi_base as base

    # DM 常见错误码区段（示例，按需扩展）
    if msg_id == 0:
        return base.Warning
    if -1000 <= msg_id < -5000:  # 语法/对象类
        return base.ProgrammingError
    if -5000 <= msg_id < -10000:
        return base.IntegrityError
    if -10000 <= msg_id < -15000:
        return base.DataError
    return base.OperationalError


def build_exception(msg_id: int, text: str = ""):
    """构造一个 DB-API 异常实例。"""
    cls = classify(msg_id, text)
    detail = f"[{msg_id}] {text}" if text else f"[{msg_id}]"
    return cls(detail)
