"""小端字节缓冲，带顺序/偏移读写与消息校验和。

对应 Go 驱动 Dm_build_1009（c.go）与 C 驱动 Buffer.c 的语义：
- 默认小端序（C 端 Buffer 通过 Dm_build_2973 配置端序，DM8 服务端为小端）
- 顺序读写：_pos 随每次操作前移
- 偏移读写：不移动 _pos（Go 的 Dm_build_12xx 系列）
- 头区 [0, 64) 在每次发消息时整体重写（Go 的 dm_build_495 逻辑）
"""

from __future__ import annotations

import struct
from typing import Optional

from . import const as C


class ByteBuffer:
    """可变长字节缓冲（对应 Dm_build_1009）。"""

    __slots__ = ("buf", "_pos", "encoding")

    def __init__(self, capacity: int = 256, encoding: str = "gb18030"):
        self.buf = bytearray(capacity)
        self._pos = 0
        self.encoding = encoding

    # ---- 尺寸管理 ---------------------------------------------------------
    @property
    def size(self) -> int:
        """有效长度（已写入数据）。"""
        return self._pos

    def resize(self, size: int) -> None:
        """截断/扩展有效数据区。"""
        if size > len(self.buf):
            self.buf.extend(b"\x00" * (size - len(self.buf)))
        self._pos = size

    def pos(self) -> int:
        return self._pos

    def seek(self, offset: int) -> None:
        self._pos = offset

    def advance(self, n: int) -> None:
        self._pos += n

    # ---- 顺序写 -----------------------------------------------------------
    def wbyte(self, v: int) -> "ByteBuffer":
        self._ensure(1)
        self.buf[self._pos] = v & 0xFF
        self._pos += 1
        return self

    def whalf(self, v: int) -> "ByteBuffer":  # uint16
        self._ensure(2)
        struct.pack_into("<H", self.buf, self._pos, v & 0xFFFF)
        self._pos += 2
        return self

    def wi16(self, v: int) -> "ByteBuffer":
        self._ensure(2)
        struct.pack_into("<h", self.buf, self._pos, v)
        self._pos += 2
        return self

    def wi32(self, v: int) -> "ByteBuffer":
        self._ensure(4)
        struct.pack_into("<i", self.buf, self._pos, v)
        self._pos += 4
        return self

    def wi64(self, v: int) -> "ByteBuffer":
        self._ensure(8)
        struct.pack_into("<q", self.buf, self._pos, v)
        self._pos += 8
        return self

    def wf32(self, v: float) -> "ByteBuffer":
        self._ensure(4)
        struct.pack_into("<f", self.buf, self._pos, v)
        self._pos += 4
        return self

    def wf64(self, v: float) -> "ByteBuffer":
        self._ensure(8)
        struct.pack_into("<d", self.buf, self._pos, v)
        self._pos += 8
        return self

    def wbytes(self, b: bytes | bytearray) -> "ByteBuffer":
        self._ensure(len(b))
        self.buf[self._pos:self._pos + len(b)] = b
        self._pos += len(b)
        return self

    def wbytes_len(self, b: bytes | bytearray) -> "ByteBuffer":
        """int32 长度前缀 + 字节（Go Dm_build_1096）。"""
        self.wi32(len(b))
        return self.wbytes(b)

    def wstr(self, s: str) -> "ByteBuffer":
        """按连接字符集编码写字符串（不含 NUL）。"""
        return self.wbytes(s.encode(self.encoding, "replace"))

    def wstr_nul(self, s: str) -> "ByteBuffer":
        """NUL 结尾字符串（Go Dm_build_1126）。"""
        self.wbytes(s.encode(self.encoding, "replace"))
        return self.wbyte(0)

    def wint32_len_str(self, s: str) -> "ByteBuffer":
        """int32 长度前缀 + 编码字节（Go Dm_build_1129）。"""
        data = s.encode(self.encoding, "replace")
        return self.wbytes_len(data)

    # ---- 顺序读 -----------------------------------------------------------
    def rbyte(self) -> int:
        v = self.buf[self._pos]
        self._pos += 1
        return v

    def rhalf(self) -> int:  # uint16（Go Dm_build_1149）
        v = struct.unpack_from("<H", self.buf, self._pos)[0]
        self._pos += 2
        return v

    def ri16(self) -> int:
        v = struct.unpack_from("<h", self.buf, self._pos)[0]
        self._pos += 2
        return v

    def ri32(self) -> int:
        v = struct.unpack_from("<i", self.buf, self._pos)[0]
        self._pos += 4
        return v

    def ri64(self) -> int:
        v = struct.unpack_from("<q", self.buf, self._pos)[0]
        self._pos += 8
        return v

    def rf32(self) -> float:
        v = struct.unpack_from("<f", self.buf, self._pos)[0]
        self._pos += 4
        return v

    def rf64(self) -> float:
        v = struct.unpack_from("<d", self.buf, self._pos)[0]
        self._pos += 8
        return v

    def rbytes(self, n: int) -> bytes:
        d = bytes(self.buf[self._pos:self._pos + n])
        self._pos += n
        return d

    def rstr(self, n: int) -> str:
        """n 字节编码串（Go Dm_build_1184）。"""
        return self.rbytes(n).decode(self.encoding, "replace")

    def rstr_len32(self) -> str:
        """int32 长度前缀 + 编码串（Go Dm_build_1180）。"""
        return self.rstr(self.ri32())

    def rstr_len16(self) -> str:
        """int16 长度前缀 + 编码串（Go Dm_build_1184）。"""
        return self.rstr(self.ri16())

    def rstr_nul(self) -> str:
        """NUL 结尾编码串（Go Dm_build_1188）。"""
        end = self.buf.find(b"\x00", self._pos)
        d = bytes(self.buf[self._pos:end])
        self._pos = end + 1
        return d.decode(self.encoding, "replace")

    # ---- 偏移读（不移动 _pos）-------------------------------------------
    def o_read_u8(self, off: int) -> int:
        return self.buf[off]

    def o_read_i16(self, off: int) -> int:
        return struct.unpack_from("<h", self.buf, off)[0]

    def o_read_u16(self, off: int) -> int:
        return struct.unpack_from("<H", self.buf, off)[0]

    def o_read_i32(self, off: int) -> int:
        return struct.unpack_from("<i", self.buf, off)[0]

    def o_read_i64(self, off: int) -> int:
        return struct.unpack_from("<q", self.buf, off)[0]

    def o_read_f32(self, off: int) -> float:
        return struct.unpack_from("<f", self.buf, off)[0]

    def o_read_f64(self, off: int) -> float:
        return struct.unpack_from("<d", self.buf, off)[0]

    # ---- 偏移写（不移动 _pos）-------------------------------------------
    def o_write_i16(self, off: int, v: int) -> None:
        struct.pack_into("<h", self.buf, off, v)

    def o_write_u16(self, off: int, v: int) -> None:
        struct.pack_into("<H", self.buf, off, v)

    def o_write_i32(self, off: int, v: int) -> None:
        struct.pack_into("<i", self.buf, off, v)

    def o_write_u32(self, off: int, v: int) -> None:
        struct.pack_into("<I", self.buf, off, v)

    def o_write_i64(self, off: int, v: int) -> None:
        struct.pack_into("<q", self.buf, off, v)

    def o_write_u8(self, off: int, v: int) -> None:
        self.buf[off] = v & 0xFF

    # ---- 消息构造/接收 ------------------------------------------------------
    def begin_message(self) -> None:
        """开始构造一条新请求：清空为 64 字节零头，_pos 定位到 64。

        对应 Go 驱动 dm_build_136（Dm_build_1023(0) + Dm_build_1034(64,true,true)）。
        之后用 wbytes/wiXX 追加变长体，用 o_write_* 写 [20,64) 固定字段与 [0,20) 通用头。
        """
        self.buf = bytearray(C.HDR_SIZE)
        self._pos = C.HDR_SIZE

    def load_header(self, header: bytes) -> None:
        """装载 64 字节响应头（接收路径第一步）。"""
        self.buf = bytearray(header[: C.HDR_SIZE].ljust(C.HDR_SIZE, b"\x00"))
        self._pos = C.HDR_SIZE

    def append_body(self, data: bytes) -> None:
        """追加响应体（接收路径第二步）。"""
        self._ensure(len(data))
        self.buf[self._pos: self._pos + len(data)] = data
        self._pos += len(data)

    def start_read_body(self) -> None:
        """解析响应体：读游标定位到 64（跳过头区）。"""
        self._pos = C.HDR_SIZE

    # ---- 其他 -------------------------------------------------------------
    def ensure_header(self, size: int) -> None:
        """保证总容量 ≥ size（发消息前调用）。"""
        self._ensure(size)

    def _ensure(self, n: int) -> None:
        need = self._pos + n
        cap = len(self.buf)
        if need > cap:
            newcap = max(cap * 2, need)
            self.buf.extend(b"\x00" * (newcap - cap))

    def read_all(self) -> bytes:
        return bytes(self.buf[: self._pos])

    def reset_read(self) -> None:
        self._pos = 0

    # ---- 校验和 -----------------------------------------------------------
    def xor_check(self) -> int:
        """XOR(bytes[0:19])。"""
        c = 0
        for i in range(C.OFF_XOR_CHK):
            c ^= self.buf[i]
        return c

    @staticmethod
    def crc32_check(data: bytes) -> int:
        import zlib
        return zlib.crc32(data) & 0xFFFFFFFF

    def set_xor(self) -> "ByteBuffer":
        self.buf[C.OFF_XOR_CHK] = self.xor_check()
        return self

    def set_crc32(self) -> "ByteBuffer":
        # 头区 CRC 覆盖 [0, 19)，但 CRC 字段位置由服务端协商决定；
        # 本驱动默认 XOR，保留接口以便后续启用。
        return self


class Packet:
    """完整线包：64 字节头 + 体 + (可选 CRC)。"""

    __slots__ = ("header", "body")

    def __init__(self, header: ByteBuffer):
        self.header = header
        self.body = bytes(header.read_all())

    def __len__(self) -> int:
        return len(self.body)
