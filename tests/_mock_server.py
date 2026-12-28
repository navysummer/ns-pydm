"""Mock DM8 server for protocol testing.

Simulates a minimal DM8 server: greet(200), login(1), prepare(3), execute(5),
fetch(7), commit(8), rollback(9), free(4).  Only used for unit tests.

关键：响应"固定字段"（execRetInfo / greet / login 属性）位于 64 字节头区的
[20,64)，变长数据（ServerVersion、列元数据、行数据）位于体区 [64+)。
"""

import socket
import struct
import threading

# 可配置的结果集（供测试指定多列/多类型）
# 每列: (col_type, prec, scale, nullable, name, type_name)
# 每行: 对应列的 (raw_bytes, is_null)
MOCK_COLUMNS = [(7, 10, 0, 1, "X", "INT")]
MOCK_ROWS = [[(struct.pack("<i", 42), False)]]
MOCK_ROWS_FETCH = [[(struct.pack("<i", 43), False)], [(struct.pack("<i", 44), False)]]
MOCK_ROWCOUNT = 3
MOCK_TOTAL_COLS = 1


def _read_exact(conn, n):
    b = b""
    while len(b) < n:
        chunk = conn.recv(n - len(b))
        if not chunk:
            raise ConnectionError("closed")
        b += chunk
    return b


def _recv_msg(conn):
    (total,) = struct.unpack("<i", _read_exact(conn, 4))
    data = _read_exact(conn, total)
    return data


def _send_msg(conn, data):
    conn.sendall(struct.pack("<i", len(data)) + data)


def _i16(b, off):
    return struct.unpack_from("<h", b, off)[0]


def _xor(b):
    c = 0
    for i in range(19):
        c ^= b[i]
    return c


def _finalize(buf):
    buf[19] = _xor(buf)
    return bytes(buf)


def _header(op, stmt_id=0, msg_id=0, body_len=0):
    buf = bytearray(64)
    struct.pack_into("<i", buf, 0, stmt_id)
    struct.pack_into("<h", buf, 4, op)
    struct.pack_into("<i", buf, 6, body_len)
    struct.pack_into("<i", buf, 10, msg_id)
    return buf


def _greet_reply():
    hdr = _header(200)
    struct.pack_into("<i", hdr, 20, 0)      # sslEncrypt
    struct.pack_into("<i", hdr, 24, 0)      # GlobalServerSeries
    struct.pack_into("<i", hdr, 28, 1)      # serverEncoding=UTF8
    struct.pack_into("<i", hdr, 32, 0)      # compress
    hdr[42] = 0                              # isBdtaRS
    hdr[43] = 0                              # compressID
    hdr[45] = 0                              # crcEnabled
    hdr[47] = 0                              # newClientType
    struct.pack_into("<H", hdr, 48, 6)       # MsgVersion
    body = b"8.1.3.0\x00"                    # ServerVersion
    buf = _finalize(hdr)
    return buf + body


def _login_reply():
    hdr = _header(1)
    struct.pack_into("<i", hdr, 20, 65535)   # MaxRowSize
    hdr[28] = 1                              # DDLAutoCommit
    struct.pack_into("<i", hdr, 29, 2)       # IsoLevel
    hdr[33] = 1                              # caseSensitive
    hdr[34] = 1                              # BackslashEscape
    struct.pack_into("<h", hdr, 35, 0)       # SvrStat
    struct.pack_into("<h", hdr, 36, 0)       # SvrMode
    hdr[37] = 0                              # ConstParaOpt
    struct.pack_into("<h", hdr, 38, 0)       # DbTimezone
    hdr[40] = 1                              # NewLobFlag
    struct.pack_into("<i", hdr, 41, 8192)    # bufPrefetch
    struct.pack_into("<h", hdr, 43, 0)       # LifeTimeRemainder
    hdr[44] = 0                              # dscControl
    # 体区：InstanceName + Schema（各为 i16 长度 + 字节）
    inst = b"DMSERVER"
    sch = b"SYSDBA"
    body = struct.pack("<h", len(inst)) + inst + struct.pack("<h", len(sch)) + sch
    buf = _finalize(hdr)
    return buf + body


def _prepare_reply(stmt_id=1):
    hdr = _header(3, stmt_id=stmt_id)
    hdr[20] = 0  # readBaseColName（未发送 base_name，置 0）
    return _finalize(hdr)


def _execute_reply():
    hdr = _header(5, stmt_id=1)
    struct.pack_into("<h", hdr, 20, 160)     # retSqlType = 查询结果集
    struct.pack_into("<h", hdr, 22, MOCK_TOTAL_COLS)  # colCount
    struct.pack_into("<q", hdr, 24, MOCK_ROWCOUNT)    # updateCount = 总行数
    struct.pack_into("<H", hdr, 32, 0)       # outParamCount
    hdr[34] = 0                              # rsUpdatable
    struct.pack_into("<h", hdr, 35, len(MOCK_ROWS))    # rowFetchCount（本批行数）
    struct.pack_into("<i", hdr, 39, 0)       # printLen
    hdr[43] = 0                              # rsBdta
    struct.pack_into("<i", hdr, 51, 0)       # execId
    struct.pack_into("<i", hdr, 55, 0)       # rsCacheOffset
    hdr[59] = 0                              # flag
    struct.pack_into("<i", hdr, 60, 0)       # trxStatus

    # 体区：列元数据 + 行数据
    col_meta = _build_col_meta()
    row_data = _build_rows(MOCK_ROWS)

    body = bytes(col_meta) + bytes(row_data)
    struct.pack_into("<i", hdr, 6, len(body))
    buf = _finalize(hdr)
    return buf + body


def _build_col_meta():
    col_meta = bytearray()
    for (col_type, prec, scale, nullable, name, type_name) in MOCK_COLUMNS:
        c = bytearray(18)                  # colType..itemFlag + 填充(12-17)
        struct.pack_into("<h", c, 0, col_type)
        struct.pack_into("<h", c, 2, prec)
        struct.pack_into("<h", c, 4, scale)
        struct.pack_into("<h", c, 6, nullable)
        struct.pack_into("<i", c, 8, 0)   # itemFlag (i32, 8-11)
        n = name.encode()
        t = type_name.encode()
        c += struct.pack("<h", len(n))     # nameLen @18
        c += struct.pack("<h", len(t))     # typeNameLen @20
        c += struct.pack("<h", 0)          # tableNameLen @22
        c += struct.pack("<h", 0)          # schemaNameLen @24
        c += n + t                          # name + typeName 字节
        col_meta += c
    return col_meta


def _build_rows(rows):
    row_data = bytearray()
    for row in rows:
        row_data += b"\x00\x00"                  # 行头
        row_data += struct.pack("<q", 1)          # rowid
        row_data += b"\x00" * (2 * MOCK_TOTAL_COLS)  # 列长度数组
        for (raw, is_null) in row:
            if is_null:
                row_data += struct.pack("<H", 0xFFFE)
            else:
                row_data += struct.pack("<H", len(raw))
                row_data += raw
    return row_data


def _fetch_reply(start, end):
    """返回一批行。"""
    hdr = _header(7, stmt_id=1)
    struct.pack_into("<q", hdr, 20, 0)       # updateCount
    # rowCount 在 [28]
    if start == 1:
        vals = MOCK_ROWS_FETCH
    else:
        vals = []
    struct.pack_into("<i", hdr, 28, len(vals))
    row_data = _build_rows(vals)
    struct.pack_into("<i", hdr, 6, len(row_data))
    buf = _finalize(hdr)
    return buf + bytes(row_data)


def _execmany_reply():
    """INSERT 响应：retSqlType=execute(157)，updateCount=受影响行数。"""
    hdr = _header(6, stmt_id=1)
    struct.pack_into("<h", hdr, 20, 157)     # retSqlType = execute
    struct.pack_into("<h", hdr, 22, 0)       # colCount
    struct.pack_into("<q", hdr, 24, 2)       # updateCount = 2 行
    struct.pack_into("<H", hdr, 32, 0)       # outParamCount
    hdr[34] = 0                              # rsUpdatable
    struct.pack_into("<h", hdr, 35, 0)       # rowFetchCount
    struct.pack_into("<i", hdr, 39, 0)       # printLen
    hdr[43] = 0                              # rsBdta
    struct.pack_into("<i", hdr, 51, 0)       # execId
    struct.pack_into("<i", hdr, 55, 0)       # rsCacheOffset
    hdr[59] = 0                              # flag
    struct.pack_into("<i", hdr, 60, 0)       # trxStatus
    buf = bytearray(_finalize(hdr))
    return buf


def _ok_reply(op):
    return _finalize(_header(op))


def handle_conn(conn):
    try:
        while True:
            msg = _recv_msg(conn)
            op = _i16(msg, 4)
            if op == 200:
                _send_msg(conn, _greet_reply())
            elif op == 1:
                _send_msg(conn, _login_reply())
            elif op == 3:
                _send_msg(conn, _prepare_reply())
            elif op == 5:
                _send_msg(conn, _execute_reply())
            elif op == 6 or op == 13:
                r = _execmany_reply()
                # 回显收到的 op
                struct.pack_into("<h", r, 4, op)
                _send_msg(conn, r)
            elif op == 7:
                start = struct.unpack_from("<q", msg, 20)[0]
                _send_msg(conn, _fetch_reply(start, 0))
            elif op == 8:
                _send_msg(conn, _ok_reply(8))
            elif op == 9:
                _send_msg(conn, _ok_reply(9))
            elif op == 4:
                _send_msg(conn, _ok_reply(4))
            else:
                buf = bytearray(64)
                struct.pack_into("<h", buf, 4, op)
                struct.pack_into("<i", buf, 10, -1)
                buf[19] = _xor(buf)
                _send_msg(conn, bytes(buf))
    except Exception:
        pass
    finally:
        conn.close()


def start_server(port=0):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(5)
    port = srv.getsockname()[1]
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                srv.settimeout(0.5)
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=handle_conn, args=(conn,), daemon=True)
            t.start()

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return srv, port, stop
