"""DM8 值编解码。

从 Go 驱动 (travelliu/dm) 的 h.go / o.go / i.go 交叉验证提取：
- 日期时间：DM 专有位打包（fast）与 BDTA（逐字节）两种布局
- 十进制：XDEC 打包（每字节 2 位数字）
- 字符串：按服务器字符集（GB18030 / UTF-8 / EUCKR）编解码

Python 侧返回标准类型：
- int → int, float → float, decimal → decimal.Decimal
- 日期 → datetime.date / time / datetime
- 字符串 → str, BINARY → bytes, BLOB/CLOB → bytes/str
"""

from __future__ import annotations

import datetime as _dt
import struct
from typing import Optional

from . import const as C

# ---------------------------------------------------------------------------
# 小端读取工具
# ---------------------------------------------------------------------------

def _i16(b: bytes, off: int) -> int:
    return struct.unpack_from("<h", b, off)[0]

def _i32(b: bytes, off: int) -> int:
    return struct.unpack_from("<i", b, off)[0]

def _i64(b: bytes, off: int) -> int:
    return struct.unpack_from("<q", b, off)[0]

def _u16(b: bytes, off: int) -> int:
    return struct.unpack_from("<H", b, off)[0]

def _u32(b: bytes, off: int) -> int:
    return struct.unpack_from("<I", b, off)[0]

def _f32(b: bytes, off: int) -> float:
    return struct.unpack_from("<f", b, off)[0]

def _f64(b: bytes, off: int) -> float:
    return struct.unpack_from("<d", b, off)[0]

# 类型常量本地别名（避免与模块命名冲突）
_T = C


# ---------------------------------------------------------------------------
# 十进制 (XDEC)
# ---------------------------------------------------------------------------

def _decimal_parts(value) -> tuple:
    """把 Decimal 拆成 (sign, digits_str, weight)，与 Go newDecimal 对齐。

    返回 (sign: 1/-1/0, digits: 偶数长数字串, weight: 10 的幂次)。
    满足 value = sign * int(digits) * 10^weight。
    """
    import decimal

    if isinstance(value, str):
        d = decimal.Decimal(value)
    elif isinstance(value, int):
        d = decimal.Decimal(value)
    elif isinstance(value, decimal.Decimal):
        d = value
    else:
        d = decimal.Decimal(str(value))

    if d == 0:
        return (0, "", 0)

    sign_num, tup_digits, exp = d.as_tuple()
    sign = -1 if sign_num else 1
    s = "".join(map(str, tup_digits))
    # 去掉前导零（保留至少一位）
    s = s.lstrip("0") or "0"
    # 去掉末尾零并累计 weight
    stripped = s.rstrip("0")
    trailing = len(s) - len(stripped)
    s = stripped or "0"
    weight = exp + trailing
    # 归一化：weight 与 len(s) 同奇偶
    if weight % 2 != 0:
        s += "0"
        weight -= 1
    if len(s) % 2 != 0:
        s = "0" + s
    return (sign, s, weight)


def decode_decimal(raw: Optional[bytes], prec: int = 0, scale: int = 0):
    """XDEC → decimal.Decimal（与 Go decodeDecimal 对齐）。"""
    import decimal

    if raw is None or len(raw) == 0:
        return decimal.Decimal(0)
    if raw[0] == C.DEC_FLAG_ZERO or len(raw) == 1:
        return decimal.Decimal(0)

    sign = 1 if (raw[0] & C.DEC_FLAG_ZERO) != 0 else -1
    flag = raw[0]
    if sign > 0:
        exp = flag - C.DEC_FLAG_POSITIVE
    else:
        exp = C.DEC_FLAG_NEGATIVE - flag

    digits = ""
    for b in raw[1:]:
        if sign > 0:
            digit = int(b) - C.DEC_NUM_POSITIVE
        else:
            digit = C.DEC_NUM_NEGATIVE - int(b)
        if digit < 0 or digit > 99:
            break
        if digit < 10:
            digits += "0"
        digits += str(digit)
    weight = exp * 2 - (len(digits) - 2)

    if not digits:
        return decimal.Decimal(0)
    if weight >= 0:
        result = decimal.Decimal(int(digits)) * (10 ** weight)
    else:
        result = decimal.Decimal(int(digits)) / (10 ** (-weight))
    if sign < 0:
        result = -result
    return result


def encode_decimal(value, prec: int, scale: int) -> bytes:
    """decimal/int/str → XDEC 字节（与 Go encodeDecimal 对齐）。"""
    sign, digits, weight = _decimal_parts(value)
    if sign == 0:
        return bytes([C.DEC_FLAG_ZERO])

    exp = (weight + len(digits)) // 2 - 1
    valid_len = len(digits) // 2 + 1
    if sign < 0 and valid_len >= C.XDEC_MAX_SIZE:
        valid_len = C.XDEC_MAX_SIZE - 1
    elif valid_len > C.XDEC_MAX_SIZE:
        valid_len = C.XDEC_MAX_SIZE
    ret_len = valid_len + (1 if sign < 0 else 0)

    out = bytearray(ret_len)
    if sign > 0:
        out[0] = (exp + C.DEC_FLAG_POSITIVE) & 0xFF
    else:
        out[0] = (C.DEC_FLAG_NEGATIVE - exp) & 0xFF

    ib = 1
    ichar = 0
    while ib < valid_len and ichar < len(digits) - 1:
        digit = int(digits[ichar]) * 10 + int(digits[ichar + 1])
        ichar += 2
        if sign > 0:
            out[ib] = (digit + C.DEC_NUM_POSITIVE) & 0xFF
        else:
            out[ib] = (C.DEC_NUM_NEGATIVE - digit) & 0xFF
        ib += 1
    if sign < 0 and ib < ret_len:
        out[ib] = 0x66
        ib += 1
    while ib < ret_len:
        out[ib] = 0
        ib += 1
    return bytes(out)


# ---------------------------------------------------------------------------
# 日期 / 时间 / 时间戳
# ---------------------------------------------------------------------------

_INVALID_TZ = 0x7F

def _build_dt(year, month, day, hour, minute, second, nsec, tz) -> object:
    """由 DM 时间字段构造 Python 对象（tz 单位为分钟）。"""
    try:
        if year == 0 and month == 0 and day == 0 and hour == 0 and minute == 0 and second == 0:
            return _dt.datetime(1, 1, 1)
        m = month if month > 0 else 1
        d = day if day > 0 else 1
        if tz is not None and tz != _INVALID_TZ:
            tzinfo = _dt.timedelta(minutes=tz)
        else:
            tzinfo = None
        return _dt.datetime(year, m, d, hour, minute, second, nsec, tzinfo)
    except ValueError:
        # 越界值降级为 naive
        try:
            return _dt.datetime(year, m, d, hour, minute, second)
        except Exception:
            return None


def decode_date(raw: bytes) -> _dt.date:
    """DATE (3 字节) → date。"""
    year = _i16(raw, 0) & 0x7FFF
    if year > 9999:
        year = _i16(raw, 0)  # 有符号
    month = ((raw[1] >> 7) & 0x1) + ((raw[2] & 0x07) << 1)
    day = ((raw[2] & 0xF8) >> 3) & 0x1F
    try:
        return _dt.date(year, month, day)
    except ValueError:
        return None


def _decode_time_common(raw: bytes, off: int = 0, has_tz: bool = False):
    hour = raw[off] & 0x1F
    minute = ((raw[off] >> 5) & 0x07) + ((raw[off + 1] & 0x07) << 3)
    second = ((raw[off + 1] >> 3) & 0x1F) + ((raw[off + 2] & 0x01) << 5)
    microsecond = (
        ((raw[off + 2] >> 1) & 0x7F)
        + ((raw[off + 3] & 0xFF) << 7)
        + ((raw[off + 4] & 0x1F) << 15)
    )
    tz = None
    if has_tz:
        tz = _i16(raw, off + 5)
    return hour, minute, second, microsecond, tz


def decode_time(raw: bytes) -> _dt.time:
    """TIME (5 字节) → time。"""
    hour, minute, second, microsecond, _ = _decode_time_common(raw, 0, False)
    return _dt.time(hour, minute, second, microsecond)


def decode_time_tz(raw: bytes) -> _dt.time:
    """TIME_TZ (7 字节) → time。"""
    hour, minute, second, microsecond, tz = _decode_time_common(raw, 0, True)
    if tz is not None and tz != _INVALID_TZ:
        return _dt.time(hour, minute, second, microsecond, _dt.timedelta(minutes=tz))
    return _dt.time(hour, minute, second, microsecond)


def _decode_dt_common(raw: bytes, off: int = 0, is_dt2: bool = False, has_tz: bool = False):
    year = _i16(raw, off) & 0x7FFF
    if year > 9999:
        year = _i16(raw, off)
    month = ((raw[off + 1] >> 7) & 0x1) + ((raw[off + 2] & 0x07) << 1)
    day = ((raw[off + 2] & 0xF8) >> 3) & 0x1F
    hour = raw[off + 3] & 0x1F
    minute = ((raw[off + 3] >> 5) & 0x07) + ((raw[off + 4] & 0x07) << 3)
    second = ((raw[off + 4] >> 3) & 0x1F) + ((raw[off + 5] & 0x01) << 5)
    if is_dt2:
        # DATETIME2：29bit 纳秒直接存
        nsec_ns = (
            ((raw[off + 5] >> 1) & 0x7F)
            + ((raw[off + 6] & 0xFF) << 7)
            + ((raw[off + 7] & 0xFF) << 15)
            + ((raw[off + 8] & 0x7F) << 23)
        )
        microsecond = nsec_ns // 1000
    else:
        # DATETIME：20bit 微秒，解码后 ×1000 为纳秒
        microsecond = (
            ((raw[off + 5] >> 1) & 0x7F)
            + ((raw[off + 6] & 0xFF) << 7)
            + ((raw[off + 7] & 0x1F) << 15)
        )
    tz = None
    if has_tz:
        tz = _i16(raw, off + (11 if is_dt2 else 8) - 2)
    return year, month, day, hour, minute, second, microsecond, tz


def decode_datetime(raw: bytes) -> _dt.datetime:
    """DATETIME (8 字节) → datetime。"""
    year, month, day, hour, minute, second, microsecond, tz = _decode_dt_common(raw, 0, False, False)
    if tz is not None and tz != _INVALID_TZ:
        return _dt.datetime(year, month, day, hour, minute, second, microsecond, _dt.timedelta(minutes=tz))
    return _dt.datetime(year, month, day, hour, minute, second, microsecond)


def decode_datetime2(raw: bytes) -> _dt.datetime:
    """DATETIME2 (9 字节) → datetime。"""
    year, month, day, hour, minute, second, microsecond, tz = _decode_dt_common(raw, 0, True, False)
    return _dt.datetime(year, month, day, hour, minute, second, microsecond)


def decode_datetime_tz(raw: bytes) -> _dt.datetime:
    """DATETIME_TZ (10 字节) → datetime。"""
    year, month, day, hour, minute, second, microsecond, tz = _decode_dt_common(raw, 0, False, True)
    if tz is not None and tz != _INVALID_TZ:
        return _dt.datetime(year, month, day, hour, minute, second, microsecond, _dt.timedelta(minutes=tz))
    return _dt.datetime(year, month, day, hour, minute, second, microsecond)


def decode_datetime2_tz(raw: bytes) -> _dt.datetime:
    """DATETIME2_TZ (11 字节) → datetime。"""
    year, month, day, hour, minute, second, microsecond, tz = _decode_dt_common(raw, 0, True, True)
    if tz is not None and tz != _INVALID_TZ:
        return _dt.datetime(year, month, day, hour, minute, second, microsecond, _dt.timedelta(minutes=tz))
    return _dt.datetime(year, month, day, hour, minute, second, microsecond)


# ---------------------------------------------------------------------------
# 日期时间编码（DM fast 位打包，逆运算）
# ---------------------------------------------------------------------------

def encode_datetime(v: _dt.datetime) -> bytes:
    """datetime → DATETIME (8 字节) 位打包。

    布局：year(15b)|month(4b)|day(5b)|hour(5b)|min(7b)|sec(6b)|usec(20b)
    usec 存 20bit 微秒。
    """
    out = bytearray(8)
    year = v.year & 0x7FFF
    out[0] = year & 0xFF
    out[1] = ((year >> 8) & 0x7F) | ((v.month & 0x01) << 7)
    out[2] = ((v.month >> 1) & 0x07) | ((v.day & 0x1F) << 3)
    out[3] = (v.hour & 0x1F) | ((v.minute & 0x07) << 5)
    out[4] = ((v.minute >> 3) & 0x07) | ((v.second & 0x1F) << 3)
    usec = v.microsecond & 0xFFFFF
    out[5] = ((v.second >> 5) & 0x01) | ((usec & 0x7F) << 1)
    out[6] = (usec >> 7) & 0xFF
    out[7] = (usec >> 15) & 0x1F
    return bytes(out)


def encode_datetime2(v: _dt.datetime) -> bytes:
    """datetime → DATETIME2 (9 字节) 位打包（29bit 纳秒）。"""
    out = bytearray(9)
    year = v.year & 0x7FFF
    out[0] = year & 0xFF
    out[1] = ((year >> 8) & 0x7F) | ((v.month & 0x01) << 7)
    out[2] = ((v.month >> 1) & 0x07) | ((v.day & 0x1F) << 3)
    out[3] = (v.hour & 0x1F) | ((v.minute & 0x07) << 5)
    out[4] = ((v.minute >> 3) & 0x07) | ((v.second & 0x1F) << 3)
    nsec = (v.microsecond * 1000) & 0x1FFFFFFF
    out[5] = ((v.second >> 5) & 0x01) | ((nsec & 0x7F) << 1)
    out[6] = (nsec >> 7) & 0xFF
    out[7] = (nsec >> 15) & 0xFF
    out[8] = (nsec >> 23) & 0x7F
    return bytes(out)


def encode_time(v: _dt.time) -> bytes:
    """time → TIME (5 字节) 位打包。"""
    out = bytearray(5)
    out[0] = (v.hour & 0x1F) | ((v.minute & 0x07) << 5)
    out[1] = ((v.minute >> 3) & 0x07) | ((v.second & 0x1F) << 3)
    usec = v.microsecond & 0xFFFFF
    out[2] = ((v.second >> 5) & 0x01) | ((usec & 0x7F) << 1)
    out[3] = (usec >> 7) & 0xFF
    out[4] = (usec >> 15) & 0x1F
    return bytes(out)


def _decode_bdta_datetime(raw: bytes) -> _dt.datetime:
    """BDTA 布局（13 字节）→ datetime。"""
    year = _i16(raw, 0)
    month = raw[2]
    day = raw[3]
    hour = raw[4]
    minute = raw[5]
    second = raw[6]
    nsec = raw[7] + (raw[8] << 8) + (raw[9] << 16)
    if len(raw) > 12:
        nsec += raw[12] << 24
    tz = _i16(raw, 10)
    if tz != _INVALID_TZ and tz != 0:
        return _dt.datetime(year, month, day, hour, minute, second, nsec, _dt.timedelta(minutes=tz))
    return _dt.datetime(year, month, day, hour, minute, second, nsec)


def _decode_blob(raw: bytes, is_bdta: bool = False) -> bytes:
    """BLOB：解析 in-row 头，返回原始字节。

    头布局（zn.go）：inRowFlag(u8)@0 | blobId(u64)@1 | blobLen(u32)@9
    in-row 数据在 offset 13（NBLOB_INROW_HEAD_SIZE）。
    """
    if raw is None:
        return b""
    if len(raw) >= 13 and (raw[0] & 0x1) == 0x1:
        return bytes(raw[13:])
    return bytes(raw)


def _decode_clob(raw: bytes, is_bdta: bool = False, encoding: str = "utf-8") -> str:
    """CLOB：解析 in-row 头，按服务器编码解码。"""
    if raw is None:
        return ""
    data = _decode_blob(raw, is_bdta)
    return data.decode(encoding, "replace")


# ---------------------------------------------------------------------------
# 列值解码入口
# ---------------------------------------------------------------------------

# 固定字节宽度（非变长时）
_FIXED_SIZE = {
    C.T_INT: 4, C.T_TINYINT: 1, C.T_SMALLINT: 2, C.T_BIT: 4,
    C.T_BIGINT: 8, C.T_REAL: 4, C.T_DOUBLE: 8,
    C.T_BOOLEAN: 1,
}


def decode_value(raw: Optional[bytes], col_type: int, prec: int = 0, scale: int = 0,
                mask: int = 0, is_bdta: bool = False, local_tz: int = 0,
                encoding: str = "utf-8") -> object:
    """按列类型解码单个值。raw 为 None 表示 NULL。"""
    if raw is None:
        return None

    t = col_type
    if t in (C.T_INT, C.T_TINYINT, C.T_SMALLINT, C.T_BIT):
        if t == C.T_TINYINT:
            return struct.unpack_from("<b", raw, 0)[0] if len(raw) >= 1 else 0
        if t == C.T_SMALLINT:
            return _i16(raw, 0)
        if t == C.T_BIT:
            return _i32(raw, 0) != 0
        return _i32(raw, 0)
    if t == C.T_BIGINT:
        return _i64(raw, 0)
    if t == C.T_REAL:
        return _f32(raw, 0)
    if t == C.T_DOUBLE:
        return _f64(raw, 0)
    if t == C.T_DECIMAL:
        return decode_decimal(raw, prec, scale)
    if t == C.T_BOOLEAN:
        return raw[0] != 0 if raw else False
    if t in (C.T_CHAR, C.T_VARCHAR, C.T_VARCHAR2, C.T_UNICODE_STRING if hasattr(C, "T_UNICODE_STRING") else -1):
        return raw.decode(encoding, "replace") if raw else ""
    if t in (C.T_BINARY, C.T_VARBINARY):
        return bytes(raw) if raw is not None else b""
    if t == C.T_BLOB:
        return _decode_blob(raw, is_bdta)
    if t == C.T_CLOB:
        return _decode_clob(raw, is_bdta, encoding)
    if t == C.T_DATE:
        return decode_date(raw)
    if t == C.T_TIME:
        return decode_time(raw)
    if t == C.T_TIME_TZ:
        return decode_time_tz(raw)
    if t == C.T_DATETIME:
        return decode_datetime(raw)
    if t == C.T_DATETIME2:
        return decode_datetime2(raw)
    if t == C.T_DATETIME_TZ:
        return decode_datetime_tz(raw)
    if t == C.T_DATETIME2_TZ:
        return decode_datetime2_tz(raw)
    if t == C.T_NULL:
        return None
    # 默认按字节
    return bytes(raw) if raw is not None else None


# ---------------------------------------------------------------------------
# 参数值编码（绑定到发送包）
# ---------------------------------------------------------------------------

def encode_param(value, col_type: int, prec: int = 0, scale: int = 0,
                 encoding: str = "utf-8") -> Optional[bytes]:
    """将 Python 值编码为 DM8 参数字节。value 为 None → 返回 None（NULL）。"""
    if value is None:
        return None

    t = col_type
    if t in (C.T_CHAR, C.T_VARCHAR, C.T_VARCHAR2, C.T_CLOB):
        if isinstance(value, bytes):
            return value
        return str(value).encode(encoding, "replace")
    if t in (C.T_BINARY, C.T_VARBINARY, C.T_BLOB):
        if isinstance(value, bytes):
            return value
        if isinstance(value, str):
            return value.encode("utf-8")
        return bytes(value)
    if t in (C.T_INT, C.T_TINYINT, C.T_SMALLINT, C.T_BIGINT):
        return struct.pack("<i", int(value)) if t != C.T_BIGINT else struct.pack("<q", int(value))
    if t == C.T_REAL:
        return struct.pack("<f", float(value))
    if t == C.T_DOUBLE:
        return struct.pack("<d", float(value))
    if t == C.T_DECIMAL:
        return encode_decimal(value, prec, scale)
    if t == C.T_BOOLEAN:
        return b"\x01" if value else b"\x00"
    # 默认按字符串
    if isinstance(value, bytes):
        return value
    return str(value).encode(encoding, "replace")
