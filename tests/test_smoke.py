"""基础冒烟测试 — 不依赖真实数据库。"""

import unittest


class TestParamstyle(unittest.TestCase):
    """参数风格适配测试。"""

    def _adapt(self, sql):
        from nspydm._backends._pure import _adapt_paramstyle
        return _adapt_paramstyle(sql)

    def test_percent_s_to_qmark(self):
        self.assertEqual(
            self._adapt("select * from t where a=%s and b=%s"),
            "select * from t where a=? and b=?",
        )

    def test_percent_s_inside_quotes_preserved(self):
        self.assertEqual(
            self._adapt("select '%s' as x, col from t where a=%s"),
            "select '%s' as x, col from t where a=?",
        )

    def test_qmark_unchanged(self):
        self.assertEqual(
            self._adapt("select * from t where a=? and b=?"),
            "select * from t where a=? and b=?",
        )

    def test_no_placeholder_unchanged(self):
        self.assertEqual(self._adapt("select 1"), "select 1")

    def test_percent_s_in_double_quotes_preserved(self):
        self.assertEqual(
            self._adapt('select "%s" as x from t where a=%s'),
            'select "%s" as x from t where a=?',
        )


class TestCodec(unittest.TestCase):
    """编解码单元测试。"""

    def test_decimal_roundtrip(self):
        import decimal

        from nspydm._proto import codec
        for v in ["123.45", "-987.65", "0", "42", "1200", "0.0012"]:
            d = decimal.Decimal(v)
            self.assertEqual(codec.decode_decimal(codec.encode_decimal(d, 10, 2)), d)

    def test_datetime_roundtrip(self):
        import datetime

        from nspydm._proto import codec
        v = datetime.datetime(2024, 5, 15, 14, 30, 45, 123456)
        self.assertEqual(codec.decode_datetime(codec.encode_datetime(v)), v)


class TestDbapiImports(unittest.TestCase):
    """DB-API 2.0 接口导入测试。"""

    def test_import_nspydm(self):
        import nspydm
        self.assertEqual(nspydm.apilevel, "2.0")
        self.assertEqual(nspydm.paramstyle, "qmark")

    def test_connect_callable(self):
        import nspydm
        self.assertTrue(callable(nspydm.connect))

    def test_exception_hierarchy(self):
        import nspydm
        self.assertTrue(issubclass(nspydm.OperationalError, nspydm.DatabaseError))
        self.assertTrue(issubclass(nspydm.DatabaseError, nspydm.Error))
        self.assertTrue(issubclass(nspydm.InterfaceError, nspydm.Error))

    def test_type_objects(self):
        import nspydm
        self.assertEqual(nspydm.STRING, "STRING")
        self.assertEqual(nspydm.BINARY, "BINARY")
        self.assertEqual(nspydm.NUMBER, "NUMBER")
        self.assertEqual(nspydm.DATETIME, "DATETIME")
        self.assertEqual(nspydm.ROWID, "ROWID")

    def test_pool_imports(self):
        from nspydm import ConnectionPool, create_pool
        self.assertTrue(callable(create_pool))
        self.assertTrue(callable(ConnectionPool))

    def test_cursor_classes(self):
        import nspydm
        self.assertTrue(issubclass(nspydm.TupleCursor, nspydm.Cursor))
        self.assertTrue(issubclass(nspydm.DictCursor, nspydm.Cursor))


if __name__ == "__main__":
    unittest.main()
