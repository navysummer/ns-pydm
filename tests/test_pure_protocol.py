"""纯 Python 协议后端测试（使用 mock DM8 服务器，不依赖真实数据库）。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).parent))

from _mock_server import start_server  # noqa: E402


class PureBackendTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._srv, cls._port, cls._stop = start_server(0)
        cls._server = cls._srv

    @classmethod
    def tearDownClass(cls):
        cls._stop.set()
        cls._server.close()

    def _connect(self):
        import nspydm
        return nspydm.connect(user="SYSDBA", password="pwd",
                              host="127.0.0.1", port=self._port)


class TestProtocolHandshake(PureBackendTestCase):
    def test_connect(self):
        conn = self._connect()
        self.assertEqual(conn.user, "SYSDBA")
        self.assertEqual(conn.server, "127.0.0.1")
        self.assertEqual(conn.port, self._port)
        self.assertEqual(conn.apilevel if hasattr(conn, "apilevel") else "2.0", "2.0")
        conn.close()

    def test_connection_attributes(self):
        conn = self._connect()
        # dmPython 以属性暴露
        self.assertIsInstance(conn.user, str)
        self.assertIsInstance(conn.server, str)
        self.assertIsInstance(conn.port, int)
        self.assertIsInstance(conn.dsn, str)
        conn.close()

    def test_commit_rollback(self):
        conn = self._connect()
        conn.commit()
        conn.rollback()
        conn.close()


class TestCursorBasics(PureBackendTestCase):
    def test_select(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.execute("SELECT X FROM T")
        self.assertEqual(cur.column_names, ["X"])
        self.assertIsNotNone(cur.description)
        self.assertEqual(cur.description[0][0], "X")
        self.assertEqual(cur.fetchone(), (42,))
        # 其余行通过 fetch 分页获取
        self.assertEqual(cur.fetchall(), [(43,), (44,)])
        cur.close()
        conn.close()

    def test_select_fetch_many(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.execute("SELECT X FROM T")
        self.assertEqual(cur.fetchmany(2), [(42,), (43,)])
        self.assertEqual(cur.fetchone(), (44,))
        self.assertEqual(cur.fetchone(), None)
        cur.close()
        conn.close()

    def test_execute_params(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.execute("INSERT INTO T VALUES (?,?)", [1, "a"])
        self.assertEqual(cur.rowcount, 2)
        cur.close()
        conn.close()

    def test_executemany(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.executemany("INSERT INTO T VALUES (?,?)", [(1, "a"), (2, "b")])
        self.assertEqual(cur.rowcount, 2)
        cur.close()
        conn.close()

    def test_context_manager(self):
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("SELECT X FROM T")
            self.assertEqual(cur.fetchone(), (42,))
        conn.close()

    def test_dict_cursor(self):
        import nspydm
        conn = self._connect()
        cur = conn.cursor(cursorclass=nspydm.DictCursor)
        cur.execute("SELECT X FROM T")
        row = cur.fetchone()
        self.assertEqual(row, {"X": 42})
        cur.close()
        conn.close()

    def test_iteration(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.execute("SELECT X FROM T")
        rows = list(cur)
        self.assertEqual(rows, [(42,), (43,), (44,)])
        cur.close()
        conn.close()


class TestTypedColumns(unittest.TestCase):
    """多类型列端到端解码测试。"""

    @classmethod
    def setUpClass(cls):
        import struct as _s
        import _mock_server as M

        # 列：(col_type, prec, scale, nullable, name, type_name)
        M.MOCK_COLUMNS = [
            (7, 10, 0, 1, "ID", "INT"),          # INT
            (8, 20, 0, 1, "BIG", "BIGINT"),       # BIGINT
            (9, 12, 4, 1, "DEC", "DECIMAL"),     # DECIMAL
            (19, 100, 0, 1, "TXT", "CLOB"),      # CLOB
            (15, 5, 0, 1, "TM", "TIME"),         # TIME
            (16, 8, 0, 1, "DT", "DATETIME"),     # DATETIME
            (12, 0, 0, 1, "BL", "BLOB"),         # BLOB
        ]
        from nspydm._proto import codec as _codec
        import datetime as _dt
        dec = _codec.encode_decimal(_decimal("123.45"), 12, 4)
        blob = b"\x01" + _s.pack("<Q", 1) + _s.pack("<I", 3) + b"abc"  # in-row BLOB
        M.MOCK_ROWS = [[
            (_s.pack("<i", 7), False),
            (_s.pack("<q", 2**40), False),
            (dec, False),
            ("hello".encode(), False),
            (_codec.encode_time(_dt.time(1, 2, 3)), False),
            (_codec.encode_datetime(_dt.datetime(2024, 1, 2, 3, 4, 5)), False),
            (blob, False),
        ]]
        M.MOCK_ROWS_FETCH = []
        M.MOCK_ROWCOUNT = 1
        M.MOCK_TOTAL_COLS = 7
        cls._srv, cls._port, cls._stop = start_server(0)
        cls._server = cls._srv

    @classmethod
    def tearDownClass(cls):
        cls._stop.set()
        cls._server.close()

    def test_typed_columns(self):
        import nspydm
        import datetime as _dt
        conn = nspydm.connect(user="SYSDBA", password="pwd",
                              host="127.0.0.1", port=self._port)
        cur = conn.cursor()
        cur.execute("SELECT * FROM T")
        self.assertEqual(cur.column_names, ["ID", "BIG", "DEC", "TXT", "TM", "DT", "BL"])
        row = cur.fetchone()
        self.assertEqual(row[0], 7)
        self.assertEqual(row[1], 2**40)
        self.assertEqual(row[2], _decimal("123.45"))
        self.assertEqual(row[3], "hello")
        self.assertEqual(row[4], _dt.time(1, 2, 3))
        self.assertEqual(row[5], _dt.datetime(2024, 1, 2, 3, 4, 5))
        self.assertEqual(row[6], b"abc")
        cur.close()
        conn.close()


def _decimal(s):
    import decimal
    return decimal.Decimal(s)


class TestCodec(unittest.TestCase):
    """编解码器单元测试。"""

    def test_decimal_roundtrip(self):
        import decimal

        from nspydm._proto import codec
        for v in ["123.45", "-987.65", "0", "42", "1200", "0.0012", "-0.0012"]:
            d = decimal.Decimal(v)
            enc = codec.encode_decimal(d, 10, 2)
            self.assertEqual(codec.decode_decimal(enc), d)

    def test_datetime_roundtrip(self):
        import datetime

        from nspydm._proto import codec
        for v in [
            datetime.datetime(2024, 5, 15, 14, 30, 45, 123456),
            datetime.datetime(1999, 1, 1, 0, 0, 0),
            datetime.datetime(2020, 2, 29, 23, 59, 59, 999999),
        ]:
            enc = codec.encode_datetime(v)
            self.assertEqual(codec.decode_datetime(enc), v)

    def test_time_roundtrip(self):
        import datetime

        from nspydm._proto import codec
        for t in [datetime.time(14, 30, 45, 123456), datetime.time(0, 0, 0)]:
            enc = codec.encode_time(t)
            self.assertEqual(codec.decode_time(enc), t)


class TestConstants(unittest.TestCase):
    def test_type_codes(self):
        from nspydm._proto import const as C
        self.assertEqual(C.T_INT, 7)
        self.assertEqual(C.T_BIGINT, 8)
        self.assertEqual(C.T_DECIMAL, 9)
        self.assertEqual(C.T_DATETIME, 16)
        self.assertEqual(C.T_BLOB, 12)
        self.assertEqual(C.T_CLOB, 19)
        self.assertEqual(C.T_VARCHAR, 2)
        self.assertEqual(C.T_BOOLEAN, 13)


if __name__ == "__main__":
    unittest.main()
