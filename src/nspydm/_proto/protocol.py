"""DM8 纯 Python 协议引擎。

把一条 TCP 连接 + 64 字节头 + 各 opcode 的消息组装/解析封装在此。
参考 travelliu/dm (Go) 的 zq.go（消息定义/解析）、a.go（连接流程）、
c.go（字节缓冲），与 DamengDB/dmPython C 源码交叉验证。

关键布局（Go 语义，均为小端）：
- 消息 = [0,64) 头区 + [64, bodyLen+64) 体区
- 头区：stmtID@0(i32)、msgType@4(i16)、bodyLen@6(i32)、msgId@10(i32)、
        reserved@14、compressFlag@18、XOR@19
- 响应"固定字段"用 **偏移读**（Dm_build_12xx）直接读 [20,64)，
  "变长数据"（printMsg/outParams/columns/rows/rsCache）用 **顺序读**（Dm_build_11xx）
  从 64 起顺序消费。

消息流（连接建立）：Greet(200) → [SSL] → [session-key 加密] → Login(1)
SQL 流：Prepare(3) → Execute(5) / ExecMany(6/13) / OptParamExec(91)
        → Fetch(7) → Free(4)；Commit(8) / Rollback(9)
"""

from __future__ import annotations

import socket
import struct
import threading
from dataclasses import dataclass, field
from typing import Optional

from . import const as C
from .buffer import ByteBuffer


# ---------------------------------------------------------------------------
# 结果结构
# ---------------------------------------------------------------------------

@dataclass
class ColumnInfo:
    col_type: int = -1
    prec: int = 0
    scale: int = 0
    nullable: bool = True
    name: str = ""
    type_name: str = ""
    table_name: str = ""
    schema_name: str = ""
    base_name: str = ""
    lob: bool = False
    identity: bool = False
    readonly: bool = False
    mask: int = 0
    item_flag: int = 0
    lob_tab_id: int = 0
    lob_col_id: int = 0


@dataclass
class ExecResult:
    """Execute / Fetch 的响应解析结果。"""
    ret_sql_type: int = 0
    update_count: int = 0
    update_counts: list = field(default_factory=list)
    row_count: int = 0
    out_param_count: int = 0
    rs_updatable: bool = False
    row_fetch_count: int = 0
    rowid: int = 0
    exec_id: int = 0
    last_insert_id: int = 0
    print_msg: Optional[str] = None
    rs_bdta: bool = False
    rs_cache_offset: int = 0
    flag: int = 0
    trx_status: int = 0
    explain: str = ""
    columns: list = field(default_factory=list)      # list[ColumnInfo]
    out_params: list = field(default_factory=list)   # list[bytes|None]
    rows: list = field(default_factory=list)         # list[list[bytes|None]]
    has_result_set: bool = False
    tb_ids: list = field(default_factory=list)
    tb_tss: list = field(default_factory=list)


@dataclass
class StmtInfo:
    stmt_id: int = 0
    read_base_col_name: bool = False


# ---------------------------------------------------------------------------
# 协议连接
# ---------------------------------------------------------------------------

class ProtocolConnection:
    """一条 DM8 TCP 协议连接（已登录，可执行 SQL）。"""

    def __init__(self, host: str, port: int, user: str, password: str,
                 *, timeout: Optional[float] = None,
                 iso_level: int = C.ISO_LEVEL_READ_COMMITED,
                 auto_commit: bool = False,
                 local_encoding: str = "utf-8"):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.iso_level = iso_level
        self.auto_commit = auto_commit
        self.local_encoding = local_encoding

        # 会话状态
        self.msg_id = 0
        self.server_encoding: str = "gb18030"
        self.server_encoding_code: int = 0
        self.msg_version: int = 0
        self.compress: int = 0
        self.crc_enabled: bool = False
        self.new_lob_flag: bool = False
        self.new_client_type: bool = False
        self.max_row_size: int = 0
        self.instance_name: str = ""
        self.case_sensitive: bool = True
        self.db_timezone: int = 0
        self.server_version: str = ""
        self.read_only: bool = False
        self.schema: str = ""
        self.trx_status: int = 0
        self.local_timezone: int = 0
        self.is_bdta_rs: bool = False
        self.compress_id: int = 0
        self.ssl_encrypt: int = 0

        # 语句缓存
        self._stmt_map: dict = {}
        self._stmt_seq = 0
        self._last_columns: list = []
        self._last_stmt_id: int = 0
        self._stmt_info: StmtInfo = StmtInfo()
        self._rs_cache_offset: int = 0
        self._tb_ids: list = []
        self._tb_tss: list = []

        # 锁
        self._lock = threading.Lock()

        # socket
        self.sock = socket.create_connection((host, port), timeout=timeout)
        if timeout is not None:
            self.sock.settimeout(timeout)

        # 收发缓冲
        self._send = ByteBuffer(1024, local_encoding)
        self._recv = ByteBuffer(8192, local_encoding)
        self._closed = False

    # ------------------------------------------------------------------
    # 底层收发
    # ------------------------------------------------------------------

    def _recv_exact(self, n: int) -> bytes:
        """精确读 n 字节。"""
        chunks = []
        remaining = n
        while remaining > 0:
            d = self.sock.recv(min(remaining, 65536))
            if not d:
                raise ConnectionError("connection closed by server")
            chunks.append(d)
            remaining -= len(d)
        return b"".join(chunks)

    def _send_all(self, data: bytes) -> None:
        """把 4 字节长度前缀 + 数据发出去。"""
        total = len(data)
        head = struct.pack("<i", total)
        self.sock.sendall(head)
        sent = 0
        while sent < total:
            n = self.sock.send(data[sent:])
            if n <= 0:
                raise ConnectionError("send failed")
            sent += n

    # ------------------------------------------------------------------
    # 消息往返（核心）
    # ------------------------------------------------------------------

    def _exchange(self, op: int, stmt_id: int) -> None:
        """写完头区/校验和 → 发送 → 接收响应 → 校验 msgId。

        调用前 _send 已完成 begin_message()+固定字段+体区。
        """
        send = self._send
        total = send.size
        # 通用头
        send.o_write_i32(C.OFF_STMTID, stmt_id)
        send.o_write_i16(C.OFF_MSGTYPE, op)
        send.o_write_i32(C.OFF_LEN, total - C.HDR_SIZE)
        if not self.crc_enabled:
            send.o_write_u8(C.OFF_XOR, send.xor_check())
        else:
            send.set_crc32()

        self._send_all(bytes(send.buf[:total]))

        # 接收：4 字节总长
        total_len = struct.unpack("<i", self._recv_exact(4))[0]
        if total_len <= 0 or total_len > C.MAX_MSG_LEN:
            raise ConnectionError(f"bad message length: {total_len}")
        # 读 64 字节头
        hdr = self._recv_exact(C.HDR_SIZE)
        body = self._recv_exact(total_len - C.HDR_SIZE) if total_len > C.HDR_SIZE else b""

        recv = self._recv
        recv.buf = bytearray(hdr) + bytearray(body)
        recv.start_read_body()

        # 校验消息类型
        resp_op = recv.o_read_i16(C.OFF_MSGTYPE)
        if resp_op != op:
            raise ConnectionError(f"op mismatch: sent {op}, got {resp_op}")

        # 错误检查
        msg_id = recv.o_read_i32(C.OFF_MSGID)
        self.msg_id = msg_id
        if msg_id < 0 and msg_id != C.EC_RN_EXCEED_ROWSET_SIZE:
            from . import errors as E
            raise E.build_exception(msg_id, self._read_error_text(op))

    def _read_error_text(self, op: int) -> str:
        """错误文本：三个 i32 长度 + 字符串（Go dm_build_186）。"""
        try:
            r = self._recv
            r._pos = C.HDR_SIZE
            for _ in range(3):
                r.ri32()
            return r.rstr_len32()
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # Greet / Login
    # ------------------------------------------------------------------

    def greet(self) -> None:
        """op 200。"""
        b = self._send
        b.begin_message()
        b.o_write_i32(20, 0)                    # [20] reserved
        b.o_write_i32(24, self.compress)        # [24] compress
        b.o_write_u8(28, 0)                     # [28] encryptMode
        b.o_write_u8(29, 0)                     # [29] encryptFlag
        b.o_write_u8(30, 0)                     # [30] bdtaRS
        b.o_write_u8(31, 0)                     # [31] compressID
        b.o_write_u8(32, 0)                     # [32] loginCert
        b.o_write_u8(33, 0)                     # [33] flag0
        b.o_write_u8(34, 1)                     # [34] flag1
        b.o_write_u8(35, 0)                     # [35] MsgVersion (u16 实际 [35..36]，高位0)
        b.o_write_u8(36, 0)
        self._exchange(C.OP_GREET, self.msg_id)

        r = self._recv
        self.ssl_encrypt = r.o_read_i32(C.GR_OFF_SSL)
        self.server_encoding_code = r.o_read_i32(C.GR_OFF_ENCCODE)
        self.compress = r.o_read_i32(C.GR_OFF_COMPRESS)
        self.is_bdta_rs = r.o_read_u8(C.GR_OFF_ISBDTA) > 0
        self.compress_id = r.o_read_u8(C.GR_OFF_COMPRESSID)
        self.crc_enabled = r.o_read_u8(C.GR_OFF_CRC) == 1
        self.new_client_type = r.o_read_u8(C.GR_OFF_NEWCLIENT) == 1
        self.msg_version = r.o_read_u16(C.GR_OFF_MSGVER)
        self._pick_encoding()

    def _pick_encoding(self) -> None:
        code = self.server_encoding_code
        if code == 1:
            self.server_encoding = "utf-8"
        elif code == 2:
            self.server_encoding = "euc_kr"
        else:
            self.server_encoding = "gb18030"

    def login(self) -> None:
        """op 1。"""
        b = self._send
        b.begin_message()
        client_type = C.LOGIN_CLIENT_TYPE_NEW if self.new_client_type else C.LOGIN_CLIENT_TYPE_DEFAULT
        b.o_write_i32(20, client_type)                 # [20]
        b.o_write_i32(24, self.iso_level)              # [24]
        b.o_write_i32(28, 0)                           # [28] locale
        b.o_write_i16(32, self.local_timezone)         # [32] localTimezone
        b.o_write_u8(34, 0)                            # [34] sessionTimeout low
        b.o_write_u8(35, 0)
        b.o_write_u8(36, 0)
        b.o_write_u8(37, 0)
        b.o_write_u8(38, 0)
        b.o_write_u8(39, 0)                            # [39] mppLocal low
        b.o_write_u8(40, 0)                            # [40] rwSeparate
        b.o_write_u8(41, 1 if self.new_lob_flag else 0)  # [41] newLobFlag
        b.o_write_u8(42, 0)                            # [42] osAuthType
        b.o_write_u8(43, 0)
        b.o_write_u8(44, 0)
        b.o_write_u8(45, 0)
        b.o_write_u8(46, 0)
        b.o_write_u8(47, 0)
        b.o_write_u8(48, 0)
        b.o_write_u8(49, 0)
        b.o_write_u8(50, 0)
        b.o_write_u8(51, 0)
        b.o_write_u8(52, 0)
        b.o_write_u8(53, 0)
        b.o_write_u8(54, 0)
        b.o_write_u8(55, 0)
        b.o_write_u8(56, 0)
        b.o_write_u8(57, 0)
        b.o_write_u8(58, 0)
        b.o_write_u8(59, 0)
        b.o_write_u8(60, 0)
        b.o_write_u8(61, 0)
        b.o_write_u8(62, 0)
        b.o_write_u8(63, 0)
        # 用户名 + 密码：int32 长度前缀 + 字节（Go Dm_build_1096 于 [64]）
        uname = self.user.encode(self.server_encoding, "replace")
        pwd = self.password.encode(self.server_encoding, "replace")
        b.wbytes_len(uname)
        b.wbytes_len(pwd)
        self._exchange(C.OP_LOGIN, self.msg_id)

        r = self._recv
        # 固定字段（Go dm_build_467）
        self.max_row_size = r.o_read_i32(C.LR_MAX_ROW_SIZE)
        self.ddl_auto_commit = r.o_read_u8(C.LR_DDL_AUTO_COMMIT) == 1
        self.iso_level = r.o_read_i32(C.LR_ISO_LEVEL)
        self.case_sensitive = r.o_read_u8(C.LR_CASE_SENSITIVE) == 1
        self.backslash_escape = r.o_read_u8(C.LR_BACKSLASH_ESCAPE) == 1
        self.svr_stat = r.o_read_i16(C.LR_SVR_STAT)
        self.svr_mode = r.o_read_i16(C.LR_SVR_MODE)
        self.const_para_opt = r.o_read_u8(C.LR_CONST_PARA_OPT) == 1
        self.db_timezone = r.o_read_i16(C.LR_DB_TIMEZONE)
        self.new_lob_flag = r.o_read_u8(C.LR_NEW_LOB_FLAG) == 1
        self.buf_prefetch = r.o_read_i32(C.LR_BUFPREFETCH)
        self.life_time_remainder = r.o_read_i16(C.LR_LIFETIME)
        self.dsc_control = r.o_read_u8(C.LR_DSC_CONTROL) == 1

        # 变长字段：顺序读（Dm_build_1180 = i16 长度 + 字节）
        r.start_read_body()
        self.instance_name = self._read_i16_str(r)
        self.schema = self._read_i16_str(r)

    def _read_i16_str(self, r: ByteBuffer) -> str:
        """Go Dm_build_1163/Dm_build_1180：i16 长度 + 字节。"""
        n = r.ri16()
        if n <= 0:
            return ""
        return r.rbytes(n).decode(self.server_encoding, "replace")

    # ------------------------------------------------------------------
    # SQL：prepare / execute / execmany / fetch / free
    # ------------------------------------------------------------------

    def prepare(self, sql: str) -> StmtInfo:
        """op 3。返回 stmt_id + readBaseColName。"""
        b = self._send
        b.begin_message()
        b.o_write_u8(20, 1)  # prepare flag
        self._exchange(C.OP_PREPARE, self.msg_id)
        r = self._recv
        stmt_id = r.o_read_i32(C.OFF_STMTID)
        read_base = r.o_read_u8(C.LO_OFF_READBASECOLNAME) == 1
        info = StmtInfo(stmt_id=stmt_id, read_base_col_name=read_base)
        self._stmt_info = info
        return info

    def execute(self, sql: str, *, max_rows: int = 0,
                query_timeout: int = 0) -> ExecResult:
        """op 5（无参）。"""
        stmt = self.prepare(sql)
        self._last_stmt_id = stmt.stmt_id
        self._execute_body(stmt.stmt_id, max_rows, query_timeout)
        res = self._parse_exec_result()
        return res

    def _execute_body(self, stmt_id: int, max_rows: int = 0,
                      query_timeout: int = 0) -> None:
        """写 op 5 请求固定字段 + SQL 文本（需先已 prepare，sql 在 stmt 缓存）。"""
        sql = self._stmt_map.get(stmt_id, "")
        b = self._send
        b.begin_message()
        b.o_write_u8(20, 1 if self.auto_commit else 0)   # [20] autoCommit
        b.o_write_u8(21, 1)                              # [21] executeNow
        b.o_write_u8(22, 0)
        b.o_write_u8(23, 1)
        b.o_write_u8(24, 0)
        b.o_write_i16(25, 0)                             # [25] Dm_build_95 = 0
        b.o_write_i64(27, max_rows or 0x7FFFFFFFFFFFFFFF)  # [27] maxRows
        b.o_write_u8(35, 2 if self.is_bdta_rs else 0)    # [35] bdtaFlag (Dm_build_123/122)
        b.o_write_i16(36, 0)                             # [36] 0
        # [38]：MsgVersion>=3 时为 retSqlType（Dm_build_253=0），否则为 1
        b.o_write_u8(38, 0 if self.msg_version >= 3 else 1)
        b.o_write_u8(39, 0)
        b.o_write_u8(40, 0)
        b.o_write_i32(41, query_timeout)                 # [41] queryTimeout
        b.o_write_u8(45, 0)                              # [45] innerExec
        sql_b = sql.encode(self.server_encoding, "replace")
        b.wbytes(sql_b)
        b.wbyte(0)                                       # NUL 结尾
        self._exchange(C.OP_EXECUTE, stmt_id)

    def execute_many(self, sql: str, params: list, *,
                     max_rows: int = 0, query_timeout: int = 0) -> ExecResult:
        """op 6/13（ExecMany / ExecMany2）带参数。"""
        stmt = self.prepare(sql)
        self._last_stmt_id = stmt.stmt_id
        b = self._send
        b.begin_message()
        # 固定字段（dm_build_275）
        b.o_write_u8(20, 1 if self.auto_commit else 0)   # [20]
        b.o_write_u16(21, len(params[0]) if params else 0)  # [21] paramCount
        b.o_write_u8(23, 1)
        b.o_write_i64(24, len(params))                   # [24] rowCount
        b.o_write_i64(32, 0)                             # [32] cursorUpdateRow
        b.o_write_i64(40, max_rows or 0x7FFFFFFFFFFFFFFF)  # [40] maxRows
        b.o_write_u8(48, 1)                              # [48]
        b.o_write_u8(49, 0)                              # [49] continueBatchOnError
        b.o_write_u8(50, 0)
        b.o_write_u8(51, 0)
        b.o_write_i32(52, query_timeout or -1)           # [52]
        b.o_write_i32(56, 0)                             # [56] batchAllowMaxErrors
        b.o_write_u8(60, 0)                              # [60] innerExec
        # [48]：MsgVersion>=3 时被 retSqlType（Dm_build_253=0）覆盖
        if self.msg_version >= 3:
            b.o_write_u8(48, 0)
        # 参数元数据
        self._write_param_meta(b, params[0] if params else [])
        # 每行数据
        for row in params:
            self._write_param_row(b, row)
        self._exchange(C.OP_EXECMANY if self.msg_version < 3 else C.OP_EXECMANY2,
                       stmt.stmt_id)
        return self._parse_exec_result()

    def _write_param_meta(self, b: ByteBuffer, row: list) -> None:
        for v in row:
            col_type = self._infer_type(v)
            prec = C.PREC_DEFAULT
            scale = 0
            b.wbyte(0)      # ioType
            b.wi32(col_type)
            b.wi32(prec)
            b.wi32(scale)

    def _write_param_row(self, b: ByteBuffer, row: list) -> None:
        for v in row:
            if v is None:
                b.whalf(C.LONG_NULL)
            else:
                col_type = self._infer_type(v)
                data = self._encode_value(v, col_type)
                if data is None or len(data) > 0xFFFF:
                    b.whalf(C.LONG_VARLEN)
                    b.wbytes_len(data if data else b"")
                else:
                    b.whalf(len(data))
                    b.wbytes(data)

    def _infer_type(self, v) -> int:
        import datetime as dt
        if isinstance(v, bool):
            return C.T_BOOLEAN
        if isinstance(v, int):
            if abs(v) < 2**31:
                return C.T_INT
            return C.T_BIGINT
        if isinstance(v, float):
            return C.T_DOUBLE
        if isinstance(v, bytes):
            return C.T_BINARY
        if isinstance(v, bytearray):
            return C.T_BINARY
        if isinstance(v, (dt.date, dt.datetime)):
            return C.T_DATETIME
        if isinstance(v, dt.time):
            return C.T_TIME
        return C.T_VARCHAR

    def _encode_value(self, v, col_type: int) -> Optional[bytes]:
        import datetime as dt
        from . import codec
        if v is None:
            return None
        if isinstance(v, bool):
            return b"\x01" if v else b"\x00"
        if isinstance(v, int):
            return struct.pack("<i", v) if col_type != C.T_BIGINT else struct.pack("<q", v)
        if isinstance(v, float):
            return struct.pack("<d", v)
        if isinstance(v, (bytes, bytearray)):
            return bytes(v)
        if isinstance(v, dt.datetime):
            return self._encode_datetime(v)
        if isinstance(v, dt.date):
            return self._encode_datetime(dt.datetime.combine(v, dt.time()))
        if isinstance(v, dt.time):
            return self._encode_time(v)
        return str(v).encode(self.server_encoding, "replace")

    @staticmethod
    def _encode_datetime(v) -> bytes:
        from . import codec
        return codec.encode_datetime(v)

    @staticmethod
    def _encode_time(v) -> bytes:
        from . import codec
        return codec.encode_time(v)

    def fetch(self, stmt_id: int, start: int, end: int,
              prefetch: int = 0) -> ExecResult:
        """op 7。"""
        b = self._send
        b.begin_message()
        b.o_write_i64(20, start)     # [20] fetchStart
        b.o_write_i64(28, end)       # [28] fetchEnd
        b.o_write_i16(36, stmt_id)   # [36] stmtId
        b.o_write_i32(38, prefetch)  # [38] prefetchSize
        self._exchange(C.OP_FETCH, stmt_id)
        return self._parse_fetch_result()

    def free(self, stmt_id: int) -> None:
        """op 4。Go dm_build_635：stmtId 写在头部 @0。"""
        b = self._send
        b.begin_message()
        self._exchange(C.OP_FREE, stmt_id)

    def commit(self) -> None:
        b = self._send
        b.begin_message()
        self._exchange(C.OP_COMMIT, self.msg_id)

    def rollback(self) -> None:
        b = self._send
        b.begin_message()
        self._exchange(C.OP_ROLLBACK, self.msg_id)

    # ------------------------------------------------------------------
    # 结果解析
    # ------------------------------------------------------------------

    def _parse_exec_result(self) -> ExecResult:
        """解析 Execute / ExecMany 响应（Go dm_build_141）。"""
        r = self._recv
        res = ExecResult()
        res.ret_sql_type = r.o_read_i16(20)
        col_count = r.o_read_i16(22)
        res.update_count = r.o_read_i64(24)
        res.out_param_count = r.o_read_u16(32)
        res.rs_updatable = r.o_read_u8(34) != 0
        res.row_fetch_count = r.o_read_i16(35)
        print_len = r.o_read_i32(39)

        if res.ret_sql_type in (C.RS_TYPE_RESULTSET, C.RS_TYPE_RESULTSET_ROWID):
            res.rs_bdta = r.o_read_u8(43) == C.BDTA_FLAG
            res.rowid = 0
            r._pos = 44
            r.ri16()       # dm_build_300
            r.advance(5)   # 填充 5 字节（Go: dm_build_296 += 5）
        else:
            res.rowid = r.o_read_i64(43)

        res.exec_id = r.o_read_i32(51)
        res.rs_cache_offset = r.o_read_i32(55)
        res.flag = r.o_read_u8(59)
        res.trx_status = r.o_read_i32(60)

        # 顺序读：从 64 起
        r.start_read_body()

        if print_len > 0:
            res.print_msg = r.rbytes(print_len).decode(self.server_encoding, "replace")

        if res.out_param_count > 0:
            res.out_params = self._read_out_params(r, res.out_param_count)

        st = res.ret_sql_type
        read_base = getattr(self._stmt_info, "read_base_col_name", False)
        if st == C.RS_TYPE_RESULTSET:
            res.has_result_set = True
            if col_count > 0:
                res.columns = self._read_columns(r, col_count, read_base)
            res.rows = self._read_rows(r, len(res.columns), res.row_fetch_count, res.rs_bdta)
        elif st == C.RS_TYPE_RESULTSET_ROWID:
            res.has_result_set = (col_count > 0 or res.row_fetch_count > 0)
            if col_count > 0:
                res.columns = self._read_columns(r, col_count, read_base)
            res.rows = self._read_rows(r, len(res.columns), res.row_fetch_count, res.rs_bdta)
        elif st in (C.RS_TYPE_EXECMANY, C.RS_TYPE_EXECMANY2, C.RS_TYPE_EXECUTE):
            # updateCounts
            if res.flag & 0x02:
                pass
            res.has_result_set = False
        elif st == C.RS_TYPE_SCHEMA:
            res.has_result_set = False
            r._pos = C.HDR_SIZE
            res.schema = r.rstr_len32()
        elif st == C.RS_TYPE_EXPLAIN:
            res.explain = r.rstr_len32()
        return res

    def _parse_fetch_result(self) -> ExecResult:
        """解析 Fetch 响应（Go dm_build_387）。"""
        r = self._recv
        res = ExecResult()
        res.update_count = r.o_read_i64(20)
        res.row_fetch_count = r.o_read_i32(28)
        res.rs_bdta = self.is_bdta_rs
        # 顺序读 rows（复用之前列的列元数据）
        r.start_read_body()
        cols = getattr(self, "_last_columns", [])
        res.columns = cols
        res.rows = self._read_rows(r, len(cols), res.row_fetch_count, res.rs_bdta)
        res.has_result_set = res.row_fetch_count > 0
        return res

    def _read_out_params(self, r: ByteBuffer, count: int) -> list:
        """Go dm_build_303。"""
        out = []
        for _ in range(count):
            col_len = r.rhalf()   # Dm_build_1153：uint16
            if col_len == C.LONG_NULL:
                out.append(None)
            elif col_len == C.LONG_VARLEN:
                # Dm_build_61：i16 长度 + 字节
                out.append(r.rbytes(r.ri16()))
            else:
                out.append(r.rbytes(col_len))
        return out

    def _read_columns(self, r: ByteBuffer, count: int, read_base_col_name: bool = False) -> list:
        """Go dm_build_312。"""
        cols = []
        enc = self.server_encoding
        for _ in range(count):
            c = ColumnInfo()
            c.col_type = r.ri16()
            c.prec = r.ri16()
            c.scale = r.ri16()
            c.nullable = r.ri16() != 0
            item_flag = r.ri32()
            c.item_flag = item_flag
            c.lob = bool(item_flag & C.ITEM_FLAG_LOB)
            c.identity = bool(item_flag & C.ITEM_FLAG_IDENTITY)
            c.readonly = bool(item_flag & C.ITEM_FLAG_READONLY)
            r.advance(4)  # Dm_build_1034(4)
            r.advance(2)  # Dm_build_1034(2)
            name_len = r.ri16()
            type_name_len = r.ri16()
            table_name_len = r.ri16()
            schema_name_len = r.ri16()
            c.name = self._read_bytes_str(r, name_len, enc)
            c.type_name = self._read_bytes_str(r, type_name_len, enc)
            c.table_name = self._read_bytes_str(r, table_name_len, enc)
            c.schema_name = self._read_bytes_str(r, schema_name_len, enc)
            if read_base_col_name:
                # Dm_build_1188：i32 长度 + 字节
                n = r.ri32()
                c.base_name = self._read_bytes_str(r, n, enc)
            if c.lob:
                c.lob_tab_id = r.ri16()   # Dm_build_1138
                c.lob_col_id = r.ri32()   # Dm_build_1135
            if c.col_type in (C.T_DATETIME, C.T_DATETIME2):
                if c.scale & C.LOCAL_DATETIME_SCALE_MASK:
                    c.scale = c.scale & ~C.LOCAL_DATETIME_SCALE_MASK
                    c.mask = C.MASK_LOCAL_DATETIME
                elif c.scale & C.ORACLE_DATE_SCALE_MASK:
                    c.scale = c.scale & ~C.ORACLE_DATE_SCALE_MASK
                    c.mask = C.MASK_ORACLE_DATE
            cols.append(c)
        return cols

    @staticmethod
    def _read_bytes_str(r: ByteBuffer, n: int, enc: str) -> str:
        if n <= 0:
            return ""
        return r.rbytes(n).decode(enc, "replace")

    def _read_col_str(self, r: ByteBuffer) -> str:
        """兼容旧：i16 长度 + 编码串（保留供其他调用方）。"""
        n = r.ri16()
        if n <= 0:
            return ""
        return r.rbytes(n).decode(self.server_encoding, "replace")

    def _read_rows(self, r: ByteBuffer, col_count: int, row_count: int,
                   rs_bdta: bool) -> list:
        """Go dm_build_322。返回 list[list[bytes|None]]（含 rowid 在 [0]）。"""
        rows = []
        if row_count <= 0:
            return rows
        for _ in range(row_count):
            r.advance(2)  # 行头
            rowid = r.rbytes(8)
            r.advance(2 * col_count)  # 列长度数组
            row = [rowid]
            for _j in range(col_count):
                col_len = r.rhalf()
                if col_len == C.LONG_NULL:
                    row.append(None)
                elif col_len != C.LONG_VARLEN:
                    row.append(r.rbytes(col_len))
                else:
                    # Dm_build_1163：i16 长度 + 字节
                    row.append(r.rbytes(r.ri16()))
            rows.append(row)
        return rows

    def _rs_cache(self, r: ByteBuffer) -> None:
        """Go dm_build_328：rsCacheOffset>0 时读表缓存。"""
        if self._rs_cache_offset <= 0:
            return
        tb_count = r.ri16()
        self._tb_ids = [r.ri32() for _ in range(tb_count)]
        self._tb_tss = [r.ri64() for _ in range(tb_count)]

    # ------------------------------------------------------------------
    # 关闭
    # ------------------------------------------------------------------

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.sock.close()
        except Exception:
            pass
