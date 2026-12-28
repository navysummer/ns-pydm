"""纯 Python 后端共享定义：异常层级、类型常量、LOB/工具对象。

与 dmPython（DamengDB/dmPython）公开 API 对齐：
- 异常层级：Warning→Error→{Interface,Database,Data,Operational,Integrity,Internal,Programming,NotSupported}Error
- 类型常量：STRING/BINARY/NUMBER/DATETIME/ROWID 及 dmPython 扩展
- LOB / BFILE / ObjectVar 类与 helper 函数
"""

from __future__ import annotations

import datetime as _dt
from typing import Any


# ---------------------------------------------------------------------------
# DB-API 2.0 模块级
# ---------------------------------------------------------------------------

threadsafety = 1
paramstyle = "qmark"
apilevel = "2.0"

version = "2.5.30"
buildtime = "2025-09-03 00:00:00"

# shutdown 模式
SHUTDOWN_DEFAULT = "NORMAL"
SHUTDOWN_ABORT = "ABORT"
SHUTDOWN_IMMEDIATE = "IMMEDIATE"
SHUTDOWN_TRANSACTIONAL = "TRANSACTIONAL"
SHUTDOWN_NORMAL = "NORMAL"

# 调试
DEBUG_CLOSE = 0
DEBUG_OPEN = 1
DEBUG_SWITCH = 2
DEBUG_SIMPLE = 3

# 隔离级别
ISO_LEVEL_READ_DEFAULT = 2
ISO_LEVEL_READ_UNCOMMITTED = 1
ISO_LEVEL_READ_COMMITTED = 2
ISO_LEVEL_REPEATABLE_READ = 4
ISO_LEVEL_SERIALIZABLE = 8

# DSQL 常量（与官方驱动对齐）
DSQL_MODE_READ_ONLY = 1
DSQL_MODE_READ_WRITE = 0
DSQL_AUTOCOMMIT_ON = 1
DSQL_AUTOCOMMIT_OFF = 0
DSQL_TRUE = 1
DSQL_FALSE = 0
DSQL_RWSEPARATE_ON = 1
DSQL_RWSEPARATE_OFF = 0
DSQL_TRX_ACTIVE = 1
DSQL_TRX_COMPLETE = 2
DSQL_MPP_LOGIN_GLOBAL = 0
DSQL_MPP_LOGIN_LOCAL = 1
DSQL_CB_CLOSE = 0
DSQL_CB_PRESERVE = 1

# 字符集
PG_SQL_ASCII = 0
PG_EUC_JP = 2
PG_EUC_KR = 5
PG_GBK = 19
PG_GB18030 = 26
PG_UTF8 = 41
PG_ISO_8859_1 = 1
PG_ISO_8859_9 = 6
PG_ISO_8859_11 = 7
PG_KOI8R = 10
PG_BIG5 = 11

LANGUAGE_CN = 0
LANGUAGE_EN = 1
LANGUAGE_CNT_HK = 2


# ---------------------------------------------------------------------------
# 异常层级
# ---------------------------------------------------------------------------

class Warning(Exception):  # noqa: A001,N818
    """用于重要警告的基类。"""


class Error(Exception):
    """所有异常的基类（DB-API 2.0 要求）。"""


class InterfaceError(Error):
    """数据库接口（而非数据库本身）错误。"""


class DatabaseError(Error):
    """与数据库相关的错误。"""


class DataError(DatabaseError):
    """数据处理错误。"""


class OperationalError(DatabaseError):
    """数据库操作错误。"""


class IntegrityError(DatabaseError):
    """完整性约束错误。"""


class InternalError(DatabaseError):
    """数据库内部错误。"""


class ProgrammingError(DatabaseError):
    """编程错误。"""


class NotSupportedError(DatabaseError):
    """不支持的方法或数据库 API。"""


# ---------------------------------------------------------------------------
# DB-API 2.0 类型对象（dmPython 使用字符串常量）
# ---------------------------------------------------------------------------

STRING = "STRING"
BINARY = "BINARY"
NUMBER = "NUMBER"
DATETIME = "DATETIME"
ROWID = "ROWID"

INTERVAL = "INTERVAL"
YEAR_MONTH_INTERVAL = "YEAR_MONTH_INTERVAL"
BLOB = "BLOB"
CLOB = "CLOB"
LOB = "LOB"
BFILE = "BFILE"
exBFILE = "exBFILE"  # noqa: N816
LONG_BINARY = "LONG_BINARY"
LONG_STRING = "LONG_STRING"
CURSOR = "CURSOR"
FIXED_STRING = "FIXED_STRING"
FIXED_BINARY = "FIXED_BINARY"
UNICODE_STRING = "UNICODE_STRING"
FIXED_UNICODE_STRING = "FIXED_UNICODE_STRING"
OBJECTVAR = "OBJECTVAR"
DOUBLE = "DOUBLE"
REAL = "REAL"
BOOLEAN = "BOOLEAN"
DECIMAL = "DECIMAL"
TIME_WITH_TIMEZONE = "TIME_WITH_TIMEZONE"
TIMESTAMP_WITH_TIMEZONE = "TIMESTAMP_WITH_TIMEZONE"
BIGINT = "BIGINT"
DATE = "DATE"
TIMESTAMP = "TIMESTAMP"
TIME = "TIME"


# ---------------------------------------------------------------------------
# LOB / BFILE / ObjectVar
# ---------------------------------------------------------------------------

class LobObject:
    """达梦 LOB 对象（BLOB / CLOB），内存快照。"""

    def __init__(self, data: bytes | str, is_clob: bool = False) -> None:
        self._data = data
        self._is_clob = is_clob

    def size(self) -> int:
        return len(self._data)

    def read(self, offset: int = 0, amount: int | None = None) -> bytes | str:
        start = max(0, offset - 1) if offset > 0 else 0
        if amount is None:
            return self._data[start:]
        return self._data[start:start + amount]

    def write(self, data: Any, offset: int = 0) -> None:
        raise NotSupportedError("纯 Python 后端暂不支持 LOB write")

    def truncate(self, newSize: int = 0) -> None:  # noqa: N803
        raise NotSupportedError("纯 Python 后端暂不支持 LOB truncate")

    def __str__(self) -> str:
        if self._is_clob:
            return self._data if isinstance(self._data, str) else self._data.decode("utf-8", errors="replace")
        return repr(self._data)

    def __repr__(self) -> str:
        kind = "CLOB" if self._is_clob else "BLOB"
        return f"<LOB {kind} len={len(self._data)}>"

    def __reduce__(self) -> tuple:
        return (self.__class__, (self._data, self._is_clob))


class BFILEObject:
    """达梦 BFILE 对象（只读外部文件引用）。"""

    def __init__(self, data: bytes) -> None:
        if isinstance(data, (bytes, bytearray, memoryview)):
            self._data: bytes = bytes(data)
        else:
            self._data = str(data).encode("utf-8") if data is not None else b""

    def size(self) -> int:
        return len(self._data)

    def read(self, offset: int = 0, amount: int | None = None) -> bytes:
        start = max(0, offset - 1) if offset > 0 else 0
        if amount is None:
            return self._data[start:]
        return self._data[start:start + amount]

    def __str__(self) -> str:
        return repr(self._data)

    def __repr__(self) -> str:
        return f"<BFILE len={len(self._data)}>"


class ObjectVar:
    """达梦对象类型变量。"""

    def __init__(self, values: list[Any] | None = None, object_type: Any = None) -> None:
        self._values: list[Any] = list(values) if values is not None else []
        self._type = object_type

    @property
    def type(self) -> Any:
        return self._type

    @property
    def valuecount(self) -> int:
        return len(self._values)

    def getvalue(self) -> list[Any]:
        return self._values[:]

    def setvalue(self, pos: int, value: Any) -> None:
        while len(self._values) <= pos:
            self._values.append(None)
        self._values[pos] = value

    def __repr__(self) -> str:
        return f"<ObjectVar type={self._type!r} valuecount={len(self._values)}>"


objectvar = ObjectVar


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def Binary(x: bytes | bytearray | memoryview) -> bytes:  # noqa: N802
    return bytes(x)


def Date(year: int, month: int, day: int) -> _dt.date:  # noqa: N802
    return _dt.date(year, month, day)


def DateFromTicks(ticks: float) -> _dt.date:  # noqa: N802
    return _dt.date.fromtimestamp(ticks)


def Time(hour: int, minute: int, second: int) -> _dt.time:  # noqa: N802
    return _dt.time(hour, minute, second)


def TimeFromTicks(ticks: float) -> _dt.time:  # noqa: N802
    return _dt.datetime.fromtimestamp(ticks).time()


def Timestamp(year: int, month: int, day: int, hour: int, minute: int, second: int) -> _dt.datetime:  # noqa: N802
    return _dt.datetime(year, month, day, hour, minute, second)


def TimestampFromTicks(ticks: float) -> _dt.datetime:  # noqa: N802
    return _dt.datetime.fromtimestamp(ticks)


def StringFromBytes(data: bytes | bytearray | memoryview | str) -> str:  # noqa: N802
    if isinstance(data, str):
        return data
    return bytes(data).decode("utf-8", errors="replace")
