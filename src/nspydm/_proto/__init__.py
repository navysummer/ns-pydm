"""ns-pydm 自研达梦 DM8 线协议 — 协议层包。

纯 Python 实现，无 C 扩展、无 JVM、无外部二进制依赖。

协议参考来源（逆向提取，见 docs/PROTOCOL.md）：
- DamengDB/dmPython C 源码（官方驱动）
- gitee travelliu/dm Go 驱动（纯 Go 实现，交叉验证）
- DM8 数据库协议社区文档（CSDN 等）
"""

from __future__ import annotations

from . import const, buffer, codec  # noqa: F401
from .protocol import (  # noqa: F401
    ColumnInfo,
    ExecResult,
    ProtocolConnection,
    StmtInfo,
)

__all__ = [
    "const",
    "buffer",
    "codec",
    "ColumnInfo",
    "ExecResult",
    "ProtocolConnection",
    "StmtInfo",
]
