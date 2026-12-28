"""纯 Python DM8 原生协议后端。

通过自研 _proto 协议层与 DM8 服务端直接交互（无 C 扩展、无 JVM、无外部二进制）。
公开 API 与 dmPython (DamengDB/dmPython) 完全对齐。
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
from typing import Any, Iterable, Iterator, Optional, Sequence

from .._proto import const as C
from .._proto import codec, errors as _perrors
from .._proto.protocol import (
    ColumnInfo,
    ExecResult,
    ProtocolConnection,
    StmtInfo,
)
from ._pure_common import (  # noqa: F401
    BFILE,
    BFILEObject,
    BIGINT,
    BINARY,
    BLOB,
    BOOLEAN,
    CLOB,
    CURSOR,
    DATETIME,
    DEBUG_CLOSE,
    DEBUG_OPEN,
    DEBUG_SIMPLE,
    DEBUG_SWITCH,
    DECIMAL,
    DOUBLE,
    DSQL_AUTOCOMMIT_OFF,
    DSQL_AUTOCOMMIT_ON,
    DSQL_CB_CLOSE,
    DSQL_CB_PRESERVE,
    DSQL_FALSE,
    DSQL_MODE_READ_ONLY,
    DSQL_MODE_READ_WRITE,
    DSQL_MPP_LOGIN_GLOBAL,
    DSQL_MPP_LOGIN_LOCAL,
    DSQL_RWSEPARATE_OFF,
    DSQL_RWSEPARATE_ON,
    DSQL_TRUE,
    DSQL_TRX_ACTIVE,
    DSQL_TRX_COMPLETE,
    DATE,
    FIXED_BINARY,
    FIXED_STRING,
    FIXED_UNICODE_STRING,
    INTERVAL,
    ISO_LEVEL_READ_COMMITTED,
    ISO_LEVEL_READ_DEFAULT,
    ISO_LEVEL_READ_UNCOMMITTED,
    ISO_LEVEL_REPEATABLE_READ,
    ISO_LEVEL_SERIALIZABLE,
    LANGUAGE_CN,
    LANGUAGE_CNT_HK,
    LANGUAGE_EN,
    LOB,
    LONG_BINARY,
    LONG_STRING,
    NUMBER,
    OBJECTVAR,
    PG_BIG5,
    PG_EUC_JP,
    PG_EUC_KR,
    PG_GB18030,
    PG_GBK,
    PG_ISO_8859_1,
    PG_ISO_8859_9,
    PG_ISO_8859_11,
    PG_KOI8R,
    PG_SQL_ASCII,
    PG_UTF8,
    REAL,
    ROWID,
    SHUTDOWN_ABORT,
    SHUTDOWN_DEFAULT,
    SHUTDOWN_IMMEDIATE,
    SHUTDOWN_NORMAL,
    SHUTDOWN_TRANSACTIONAL,
    STRING,
    TIME,
    TIME_WITH_TIMEZONE,
    TIMESTAMP,
    TIMESTAMP_WITH_TIMEZONE,
    UNICODE_STRING,
    YEAR_MONTH_INTERVAL,
    Binary,
    Date,
    DateFromTicks,
    Error,
    InterfaceError,
    LobObject,
    NotSupportedError,
    ObjectVar,
    OperationalError,
    StringFromBytes,
    Time,
    TimeFromTicks,
    Timestamp,
    TimestampFromTicks,
    Warning,
    apilevel,
    buildtime,
    exBFILE,
    objectvar,
    paramstyle,
    threadsafety,
    version,
    DataError,
    DatabaseError,
    IntegrityError,
    InternalError,
    ProgrammingError,
)

__all__ = [
    "apilevel", "threadsafety", "paramstyle", "version", "buildtime",
    "connect", "Connection", "Cursor",
    "Warning", "Error", "InterfaceError", "DatabaseError", "DataError",
    "OperationalError", "IntegrityError", "InternalError", "ProgrammingError",
    "NotSupportedError",
    "STRING", "BINARY", "NUMBER", "DATETIME", "ROWID",
    "BOOLEAN", "BIGINT", "REAL", "DECIMAL", "DOUBLE",
    "DATE", "TIME", "TIMESTAMP", "INTERVAL", "YEAR_MONTH_INTERVAL",
    "TIME_WITH_TIMEZONE", "TIMESTAMP_WITH_TIMEZONE",
    "LOB", "BLOB", "CLOB", "BFILE", "exBFILE",
    "CURSOR", "FIXED_STRING", "FIXED_BINARY", "UNICODE_STRING",
    "FIXED_UNICODE_STRING", "OBJECTVAR",
    "LONG_BINARY", "LONG_STRING",
    "Binary", "Date", "Time", "Timestamp",
    "DateFromTicks", "TimeFromTicks", "TimestampFromTicks", "StringFromBytes",
    "LobObject", "BFILEObject", "ObjectVar", "objectvar",
    "TupleCursor", "DictCursor",    "ISO_LEVEL_READ_DEFAULT", "ISO_LEVEL_READ_UNCOMMITTED",
    "ISO_LEVEL_READ_COMMITTED", "ISO_LEVEL_REPEATABLE_READ",
    "ISO_LEVEL_SERIALIZABLE",
    "DSQL_AUTOCOMMIT_ON", "DSQL_AUTOCOMMIT_OFF",
    "DSQL_TRUE", "DSQL_FALSE", "DSQL_MODE_READ_ONLY", "DSQL_MODE_READ_WRITE",
    "DSQL_RWSEPARATE_ON", "DSQL_RWSEPARATE_OFF",
    "DSQL_TRX_ACTIVE", "DSQL_TRX_COMPLETE",
    "DSQL_MPP_LOGIN_GLOBAL", "DSQL_MPP_LOGIN_LOCAL",
    "DSQL_CB_CLOSE", "DSQL_CB_PRESERVE",
    "PG_SQL_ASCII", "PG_EUC_JP", "PG_EUC_KR", "PG_GBK", "PG_GB18030",
    "PG_UTF8", "PG_ISO_8859_1", "PG_ISO_8859_9", "PG_ISO_8859_11",
    "PG_KOI8R", "PG_BIG5",
    "LANGUAGE_CN", "LANGUAGE_EN", "LANGUAGE_CNT_HK",
    "SHUTDOWN_DEFAULT", "SHUTDOWN_ABORT", "SHUTDOWN_IMMEDIATE",
    "SHUTDOWN_TRANSACTIONAL", "SHUTDOWN_NORMAL",
    "DEBUG_CLOSE", "DEBUG_OPEN", "DEBUG_SWITCH", "DEBUG_SIMPLE",
]


# ---------------------------------------------------------------------------
# 连接
# ---------------------------------------------------------------------------

class Connection:
    """DM8 连接（纯 Python 协议后端）。"""

    def __init__(self, native_conn: ProtocolConnection,
                 client: Any = None, **kwargs: Any) -> None:
        self._conn: ProtocolConnection = native_conn
        self._closed = False
        self._autocommit = False
        self._cursorclass = TupleCursor
        self._read_only = False
        self._isolation_level = C.ISO_LEVEL_READ_COMMITTED
        self._compress = 0
        self._parse_type: Any = None
        self._client = client

        # 连接级属性（dmPython 用属性而非方法）
        self._user = kwargs.get("user", "")
        self._server = kwargs.get("host") or kwargs.get("server", "")
        self._host = kwargs.get("host", "")
        self._port = int(kwargs.get("port", 5236))
        self._dsn = kwargs.get("dsn") or ""
        self._app_name = kwargs.get("app_name", "")
        self._lang_id = kwargs.get("lang_id", LANGUAGE_CN)
        self._local_code = kwargs.get("local_code", 0)
        self._server_code = 0
        self._login_timeout = kwargs.get("login_timeout", 0)
        self._connection_timeout = kwargs.get("connection_timeout", 0)
        self._max_row_size = self._conn.max_row_size
        self._inst_name = self._conn.instance_name

    # ---- DB-API ----
    def __enter__(self) -> Connection:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Optional[bool]:
        self.close()
        return False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._conn.close()
        except Exception:
            pass

    def disconnect(self) -> None:
        self.close()

    def commit(self) -> None:
        self._check_open()
        self._conn.commit()

    def rollback(self) -> None:
        self._check_open()
        self._conn.rollback()

    def cursor(self, cursorclass: Any = None) -> Cursor:
        self._check_open()
        if cursorclass is not None:
            self._cursorclass = cursorclass
        if self._cursorclass is DictCursor or self._cursorclass is dict:
            return DictCursor(self)
        return Cursor(self)

    # ---- dmPython 扩展（方法）----
    def ping(self, reconnect: int = 0) -> None:
        self._check_open()

    def debug(self, level: int = DEBUG_OPEN) -> None:
        pass

    def shutdown(self, mode: str = SHUTDOWN_DEFAULT) -> None:
        self._check_open()

    def explain(self, sql: str) -> str | None:
        self._check_open()
        cur = self.cursor()
        try:
            cur.execute(sql)
            return None
        finally:
            cur.close()

    # ---- 属性（dmPython 用 PyGetSetDef 暴露，非方法）----
    # 可读写
    @property
    def cursor_class(self) -> int:
        return self._cursorclass

    @cursor_class.setter
    def cursor_class(self, value: int) -> None:
        self._cursorclass = value

    @property
    def autocommit(self) -> bool:
        return self._autocommit

    @autocommit.setter
    def autocommit(self, value: bool) -> None:
        self._autocommit = bool(value)

    @property
    def autoCommit(self) -> bool:  # noqa: N802
        return self._autocommit

    @autoCommit.setter
    def autoCommit(self, value: bool) -> None:  # noqa: N802
        self._autocommit = bool(value)

    @property
    def access_mode(self) -> int:
        return DSQL_MODE_READ_ONLY if self._read_only else DSQL_MODE_READ_WRITE

    @access_mode.setter
    def access_mode(self, value: int) -> None:
        self._read_only = bool(value)

    @property
    def txn_isolation(self) -> int:
        return self._isolation_level

    @txn_isolation.setter
    def txn_isolation(self, value: int) -> None:
        self._isolation_level = value

    @property
    def compress_msg(self) -> int:
        return self._compress

    @compress_msg.setter
    def compress_msg(self, value: int) -> None:
        self._compress = value

    @property
    def rwseparate(self) -> int:
        return DSQL_RWSEPARATE_OFF

    @rwseparate.setter
    def rwseparate(self, value: int) -> None:
        pass

    @property
    def rwseparate_percent(self) -> int:
        return 0

    @rwseparate_percent.setter
    def rwseparate_percent(self, value: int) -> None:
        pass

    @property
    def connection_timeout(self) -> int:
        return self._connection_timeout

    @connection_timeout.setter
    def connection_timeout(self, value: int) -> None:
        self._connection_timeout = value

    @property
    def login_timeout(self) -> int:
        return self._login_timeout

    @login_timeout.setter
    def login_timeout(self, value: int) -> None:
        self._login_timeout = value

    @property
    def lang_id(self) -> int:
        return self._lang_id

    @lang_id.setter
    def lang_id(self, value: int) -> None:
        self._lang_id = value

    @property
    def local_code(self) -> int:
        return self._local_code

    @local_code.setter
    def local_code(self, value: int) -> None:
        self._local_code = value

    @property
    def server_code(self) -> int:
        return self._server_code

    @property
    def server_encoding(self) -> str:
        return self._conn.server_encoding

    @property
    def is_bdta_rs(self) -> bool:
        return getattr(self, "_rs_bdta", False)

    @property
    def app_name(self) -> str:
        return self._app_name

    @app_name.setter
    def app_name(self, value: str) -> None:
        self._app_name = value

    @property
    def str_case_sensitive(self) -> int:
        return 1 if self._conn.case_sensitive else 0

    @property
    def max_row_size(self) -> int:
        return self._max_row_size

    @property
    def trx_state(self) -> int:
        return DSQL_TRX_COMPLETE if self._conn.trx_status == 0 else DSQL_TRX_ACTIVE

    @property
    def use_stmt_pool(self) -> int:
        return 0

    @use_stmt_pool.setter
    def use_stmt_pool(self, value: int) -> None:
        pass

    @property
    def mpp_login(self) -> int:
        return DSQL_MPP_LOGIN_GLOBAL

    @mpp_login.setter
    def mpp_login(self, value: int) -> None:
        pass

    @property
    def cursor_rollback_behavior(self) -> int:
        return DSQL_CB_CLOSE

    @property
    def connection_dead(self) -> bool:
        return self._closed

    @connection_dead.setter
    def connection_dead(self, value: bool) -> None:
        pass

    @property
    def ssl_path(self) -> str:
        return ""

    @ssl_path.setter
    def ssl_path(self, value: str) -> None:
        pass

    @property
    def async_enable(self) -> int:
        return 0

    @property
    def auto_ipd(self) -> int:
        return 0

    @property
    def packet_size(self) -> int:
        return 0

    @property
    def max_identifier_length(self) -> int:
        return 128

    # 只读
    @property
    def user(self) -> str:
        return self._user

    @property
    def server(self) -> str:
        return self._server

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        return self._port

    @port.setter
    def port(self, value: int) -> None:
        self._port = int(value)

    @property
    def dsn(self) -> str:
        return self._dsn

    @property
    def version(self) -> str:
        return version

    @property
    def server_version(self) -> str:
        return self._conn.server_version

    @property
    def current_schema(self) -> str:
        return self._conn.schema

    @property
    def current_catalog(self) -> str:
        return self._conn.instance_name

    @property
    def inst_name(self) -> str:
        return self._inst_name

    def __repr__(self) -> str:
        return f"<Connection {self._host}:{self._port} user={self._user}>"

    # ---- 内部 ----
    def _check_open(self) -> None:
        if self._closed:
            raise InterfaceError("connection is closed")


# ---------------------------------------------------------------------------
# 游标
# ---------------------------------------------------------------------------

class Cursor:
    """DM8 游标（纯 Python 协议后端）。"""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection
        self._conn: ProtocolConnection = connection._conn
        self._closed = False

        # DB-API 2.0 标准属性
        self.arraysize = 50
        self._description: Optional[list] = None
        self._column_names: list[str] = []
        self._rowcount = -1
        self._rownumber = 0
        self._lastrowid: Any = None
        self._execid: Any = None
        self._with_rows = False
        self.output_stream = 0
        self.bindarraysize = 1
        self.statement = ""
        self.lazy_rowcount = False

        # 结果集状态
        self._rows: list = []            # 解码后的行
        self._row_index = 0
        self._has_result_set = False
        self._out_params: dict = {}
        self._stmt_id = 0
        self._fetched_count = 0
        self._fetch_done = False

    # ---- DB-API 2.0 ----
    def __enter__(self) -> Cursor:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Optional[bool]:
        self.close()
        return False

    def close(self) -> None:
        self._closed = True
        self._rows = []

    def _check_open(self) -> None:
        if self._closed:
            raise InterfaceError("cursor is closed")

    @property
    def description(self) -> Optional[list]:
        return self._description

    @property
    def column_names(self) -> list[str]:
        return self._column_names

    @property
    def rowcount(self) -> int:
        return self._rowcount

    @property
    def rownumber(self) -> int:
        return self._rownumber

    @property
    def lastrowid(self) -> Any:
        return self._lastrowid

    @property
    def execid(self) -> Any:
        return self._execid

    @property
    def with_rows(self) -> bool:
        return self._with_rows

    def execute(self, operation: str, *parameters: Any, **kwargsParams: Any) -> Cursor:
        self._check_open()
        operation = _adapt_paramstyle(operation)
        self.statement = operation
        self._reset_result()
        params: Optional[list] = None
        if parameters:
            if len(parameters) == 1:
                p = parameters[0]
                if p is None:
                    params = None
                elif isinstance(p, (list, tuple)):
                    params = list(p)
                else:
                    params = [p]
            else:
                params = list(parameters)
        if kwargsParams:
            params = list(kwargsParams.values())

        if params:
            self._conn._stmt_map[self._conn._stmt_seq] = operation
            res = self._conn.execute_many(operation, [params])
            self._apply_exec_result(res)
        else:
            stmt = self._conn.prepare(operation)
            self._conn._last_stmt_id = stmt.stmt_id
            self._conn._stmt_map[stmt.stmt_id] = operation
            self._conn._execute_body(stmt.stmt_id)
            self._conn._last_columns = []
            res = self._conn._parse_exec_result()
            self._apply_exec_result(res)
        return self

    def executedirect(self, operation: str) -> Cursor:
        return self.execute(operation)

    def executemany(self, operation: str, seq_of_parameters: Sequence[Sequence[Any]]) -> Cursor:
        self._check_open()
        operation = _adapt_paramstyle(operation)
        self.statement = operation
        self._reset_result()
        params_list = [list(p) for p in seq_of_parameters]
        self._conn._stmt_map[self._conn._stmt_seq] = operation
        res = self._conn.execute_many(operation, params_list)
        self._apply_exec_result(res)
        return self

    def callproc(self, procname: str, parameters: Sequence[Any] | None = None) -> list[Any]:
        self._check_open()
        sql = f"{{call {procname}}}"
        self.execute(sql, parameters or [])
        return list(parameters or [])

    def callfunc(self, funcname: str, returnType: Any, parameters: Sequence[Any] | None = None) -> Any:  # noqa: N803
        self._check_open()
        sql = f"{{? = call {funcname}}}"
        self.execute(sql, parameters or [])
        row = self.fetchone()
        return row[0] if row else None

    def prepare(self, statement: str) -> Any:
        self._check_open()
        stmt = self._conn.prepare(statement)
        self.statement = statement
        return stmt.stmt_id

    def parse(self, statement: str) -> None:
        self._check_open()
        self.statement = statement

    def var(self, typ: Any, size: int = 0, arraysize: int = 1, **kwargs: Any) -> None:
        pass

    def arrayvar(self, typ: Any, value: Any, size: int = 0) -> None:
        pass

    def bindnames(self) -> list[str]:
        return []

    def setinputsizes(self, sizes: Sequence[Any]) -> None:
        pass

    def setoutputsize(self, size: int, column: int | None = None) -> None:
        pass

    # ---- 取数 ----
    def fetchone(self) -> Any:
        self._check_open()
        if self._row_index >= len(self._rows):
            if self._has_result_set and not self._fetch_done:
                if not self._fetch_more():
                    return None
            else:
                return None
            if self._row_index >= len(self._rows):
                return None
        row = self._rows[self._row_index]
        self._row_index += 1
        self._rownumber += 1
        return row

    def next(self) -> Any:
        row = self.fetchone()
        if row is None:
            raise StopIteration
        return row

    def __next__(self) -> Any:
        return self.next()

    def fetchmany(self, size: int | None = None) -> list[Any]:
        self._check_open()
        if size is None:
            size = self.arraysize
        rows = []
        while len(rows) < size:
            if self._row_index >= len(self._rows):
                if self._has_result_set and not self._fetch_done:
                    if not self._fetch_more():
                        break
                else:
                    break
            end = min(self._row_index + (size - len(rows)), len(self._rows))
            rows.extend(self._rows[self._row_index:end])
            self._row_index = end
        self._rownumber += len(rows)
        return rows

    def fetchall(self) -> list[Any]:
        self._check_open()
        rows = self._rows[self._row_index:]
        self._row_index = len(self._rows)
        while self._has_result_set and not self._fetch_done:
            if not self._fetch_more():
                break
            rows.extend(self._rows)
            self._row_index = len(self._rows)
        self._rownumber += len(rows)
        return rows

    def nextset(self) -> bool | None:
        return None

    def __iter__(self) -> Iterator[Any]:
        return self

    def __repr__(self) -> str:
        return f"<Cursor rows={self._rowcount} open={not self._closed}>"

    # ---- 内部 ----
    def _reset_result(self) -> None:
        self._description = None
        self._column_names = []
        self._rowcount = -1
        self._rownumber = 0
        self._lastrowid = None
        self._execid = None
        self._with_rows = False
        self._rows = []
        self._row_index = 0
        self._has_result_set = False
        self._out_params = {}
        self._stmt_id = 0
        self._fetched_count = 0
        self._fetch_done = False

    def _apply_exec_result(self, res: ExecResult) -> None:
        if res.update_count:
            self._rowcount = res.update_count
        self._lastrowid = res.last_insert_id if res.last_insert_id else res.rowid
        self._execid = res.exec_id
        self._has_result_set = res.has_result_set
        self._with_rows = res.has_result_set
        self._stmt_id = self._conn._last_stmt_id
        self._conn._rs_bdta = res.rs_bdta

        if res.columns:
            self._description = []
            for c in res.columns:
                self._description.append((c.name, self._py_type(c), None, None, c.prec, c.scale, c.nullable))
            self._column_names = [c.name for c in res.columns]
            self._conn._last_columns = res.columns

        # 解码行
        decoded = []
        for raw_row in res.rows:
            row = []
            for idx, raw in enumerate(raw_row[1:], start=0):
                if idx < len(res.columns):
                    col = res.columns[idx]
                    row.append(self._decode_col(raw, col))
                else:
                    row.append(raw)
            decoded.append(tuple(row))
        self._rows = decoded
        self._fetched_count = len(decoded)
        # 若结果集行数尚未取完，标记可继续 fetch
        self._fetch_done = not (res.has_result_set and self._rowcount > self._fetched_count)

    def _fetch_more(self) -> bool:
        """从服务器取下一批行。返回 True 表示有新行。"""
        if self._fetch_done or not self._stmt_id:
            return False
        try:
            res = self._conn.fetch(self._stmt_id, self._fetched_count,
                                   self._fetched_count + self.arraysize, self.arraysize)
        except Exception:
            self._fetch_done = True
            return False
        cols = res.columns or self._conn._last_columns
        decoded = []
        for raw_row in res.rows:
            row = []
            for idx, raw in enumerate(raw_row[1:], start=0):
                if idx < len(cols):
                    row.append(self._decode_col(raw, cols[idx]))
                else:
                    row.append(raw)
            decoded.append(tuple(row))
        self._rows = decoded
        self._row_index = 0
        self._fetched_count += len(decoded)
        self._fetch_done = self._fetched_count >= self._rowcount
        return len(decoded) > 0

    def _decode_col(self, raw: Optional[bytes], col: ColumnInfo) -> Any:
        if raw is None:
            return None
        return codec.decode_value(raw, col.col_type, col.prec, col.scale, col.mask,
                                  is_bdta=self._conn.is_bdta_rs,
                                  encoding=self._conn.server_encoding)

    def _py_type(self, col: ColumnInfo) -> Any:
        t = col.col_type
        if t in (C.T_CHAR, C.T_VARCHAR, C.T_VARCHAR2, C.T_CLOB):
            return STRING
        if t in (C.T_BINARY, C.T_VARBINARY, C.T_BLOB):
            return BINARY
        if t == C.T_DECIMAL:
            return DECIMAL
        if t in (C.T_INT, C.T_SMALLINT, C.T_TINYINT, C.T_BIGINT):
            return NUMBER
        if t == C.T_BOOLEAN:
            return BOOLEAN
        if t == C.T_REAL or t == C.T_DOUBLE:
            return REAL
        if t in (C.T_DATE, C.T_TIME, C.T_DATETIME, C.T_DATETIME2,
                 C.T_TIME_TZ, C.T_DATETIME_TZ, C.T_DATETIME2_TZ):
            return DATETIME
        return None


class DictCursor(Cursor):
    """返回 dict 行的游标。"""

    def fetchone(self) -> Any:
        row = super().fetchone()
        if row is None:
            return None
        return dict(zip(self._column_names, row))

    def fetchmany(self, size: int | None = None) -> list[Any]:
        rows = super().fetchmany(size)
        return [dict(zip(self._column_names, r)) for r in rows]

    def fetchall(self) -> list[Any]:
        rows = super().fetchall()
        return [dict(zip(self._column_names, r)) for r in rows]


class TupleCursor(Cursor):
    """返回 tuple 行的游标（默认）。"""



# ---------------------------------------------------------------------------
# connect
# ---------------------------------------------------------------------------

def _adapt_paramstyle(sql: str) -> str:
    """把 %s / %(name)s / %(name)d 占位符转为 ?（qmark）。

    保留引号内、注释内的文本。
    """
    import re

    result = []
    i = 0
    n = len(sql)
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if in_line_comment:
            result.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            result.append(ch)
            if ch == "*" and nxt == "/":
                result.append("/")
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_single:
            result.append(ch)
            if ch == "'" and nxt != "'":
                in_single = False
            i += 1
            continue
        if in_double:
            result.append(ch)
            if ch == '"' and nxt != '"':
                in_double = False
            i += 1
            continue
        # 注释开始
        if ch == "-" and nxt == "-":
            result.append(ch)
            result.append(nxt)
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            result.append(ch)
            result.append(nxt)
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single = True
            result.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            result.append(ch)
            i += 1
            continue
        # 参数占位符
        if ch == "%":
            if nxt in ("s", "d", "f"):
                result.append("?")
                i += 2
                continue
            if nxt == "(":
                # %(name)s
                m = re.match(r"\%\(([^)]*)\)[sdf]", sql[i:])
                if m:
                    result.append("?")
                    i += len(m.group(0))
                    continue
        result.append(ch)
        i += 1
    return "".join(result)


def connect(
    user: str | None = None,
    password: str | None = None,
    host: str | None = None,
    server: str | None = None,
    port: int = 5236,
    dsn: str | None = None,
    url: str | None = None,
    schema: str | None = None,
    catalog: str | None = None,
    autoCommit: bool | None = None,  # noqa: N803
    autocommit: bool | None = None,
    access_mode: int | None = None,
    connection_timeout: int | None = None,
    login_timeout: int | None = None,
    txn_isolation: int | None = None,
    compress_msg: int | None = None,
    use_stmt_pool: int | None = None,
    cursor_rollback_behavior: int | None = None,
    app_name: str | None = None,
    lang_id: int | None = None,
    local_code: int | None = None,
    ssl_path: str | None = None,
    ssl_pwd: str | None = None,
    mpp_login: int | None = None,
    rwseparate: int | None = None,
    rwseparate_percent: int | None = None,
    ukey_name: str | None = None,
    ukey_pin: str | None = None,
    shake_crypto: str | None = None,
    dmsvc_path: str | None = None,
    cursorclass: int | None = None,
    parse_type: Any = None,
    jars: Sequence[str] | None = None,
    jvm_args: Sequence[str] | None = None,
    driver_class: str = "dm.jdbc.driver.DmDriver",
    properties: Any = None,
) -> Connection:
    """创建 DM8 连接（纯 Python 协议后端）。"""
    if host is not None and server is not None:
        raise InterfaceError("host or server can only set one")
    host_val = host or server or ""
    if not user:
        raise InterfaceError("user is required")
    if password is None:
        password = ""

    _autocommit_flag = False
    if autoCommit is not None:
        _autocommit_flag = bool(autoCommit)
    elif autocommit is not None:
        _autocommit_flag = bool(autocommit)

    iso = C.ISO_LEVEL_READ_COMMITTED
    if txn_isolation is not None:
        iso = txn_isolation

    conn = ProtocolConnection(
        host_val, port, user, password,
        timeout=login_timeout,
        iso_level=iso,
        auto_commit=_autocommit_flag,
    )
    try:
        conn.greet()
        conn.login()
    except Exception:
        conn.close()
        raise

    py_conn = Connection(
        conn,
        user=user,
        host=host_val,
        server=server,
        port=port,
        dsn=dsn,
        app_name=app_name,
        lang_id=lang_id,
        local_code=local_code,
        login_timeout=login_timeout,
        connection_timeout=connection_timeout,
    )
    py_conn._autocommit = _autocommit_flag
    if cursorclass is not None:
        py_conn._cursorclass = cursorclass
    py_conn._parse_type = parse_type
    return py_conn
