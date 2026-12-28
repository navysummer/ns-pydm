# DM8 线协议实现说明（ns-pydm `_proto`）

`src/nspydm/_proto/` 为纯 Python 实现的达梦 DM8 原生通信协议层，无 C 扩展、无 JVM、
无外部二进制依赖。协议行为参照社区 Go 驱动 [travelliu/dm](https://gitee.com/travelliu/dm)
（`zq.go`/`o.go`/`h.go`/`i.go`/`zn.go` 等）与官方 dmPython C 源码交叉验证。

## 模块

| 模块 | 职责 |
|------|------|
| `const.py` | 协议常量：opcode、类型码、字段偏移、掩码、长度标记 |
| `buffer.py` | `ByteBuffer`：消息帧、顺序/偏移读写、XOR/CRC32 校验 |
| `codec.py` | 值编解码：XDEC 十进制、日期时间位打包、LOB in-row 头 |
| `errors.py` | DM 错误码 → DB-API 异常映射 |
| `protocol.py` | `ProtocolConnection`：TCP + 握手 + SQL 执行 + 结果解析 |

## 消息帧

- 4 字节长度前缀 + 64 字节头 + 体区
- 头字段：`stmtID@0(i32)`、`msgType@4(i16)`、`bodyLen@6(i32)`、`msgId@10(i32)`、`XOR@19`
- 校验：XOR（offset 19）或 CRC32（尾部 4 字节，由服务器 greet 决定）

## 关键 opcode（msgType）

| op | 名称 | 说明 |
|----|------|------|
| 1  | login | 登录 |
| 3  | prepare | 预编译（仅写 `u8@20=1`，SQL 在 execute 发送） |
| 4  | free | 释放语句（stmtId 在头部 `@0`） |
| 5  | execute | 无参执行（含 SQL 文本） |
| 6  | execmany | 批量执行 |
| 7  | fetch | 取一批行 |
| 8  | commit | 提交 |
| 9  | rollback | 回滚 |
| 13 | execmany2 | 批量执行（MsgVersion≥3） |
| 200| greet | 握手 |

## 响应类型码（retSqlType @20）

| 值 | 含义 |
|----|------|
| 157 | execute |
| 158 | executemany |
| 159 | execute2 |
| 160 | 查询结果集 |
| 162 | 查询结果集（带 rowid 列） |

## 列元数据（`dm_build_312`）

每列：`colType(i16)`、`prec(i16)`、`scale(i16)`、`nullable(i16)`、`itemFlag(i32)`、
`skip(4)`、`skip(2)`、`nameLen(i16)`、`typeNameLen(i16)`、`tableNameLen(i16)`、
`schemaNameLen(i16)`、四个字符串字节。

## 行数据（`dm_build_322`）

每行：`skip(2)`、`rowid(8)`、`skip(2*colCount)`、逐列：`colLen(u16)`；
`0xFFFE`=NULL、`0xFFFF`=随后 i16 长度 + 字节、否则读 `colLen` 字节。

## 数据类型码

TINYINT=5、SMALLINT=6、INT=7、BIGINT=8、DECIMAL=9、REAL=10、DOUBLE=11、BLOB=12、
BOOLEAN=13、DATE=14、TIME=15、DATETIME=16、BINARY=17、VARBINARY=18、CLOB=19、
TIME_TZ=22、DATETIME_TZ=23、DATETIME2=26、DATETIME2_TZ=27、NULL=28。

## 十进制（XDEC）

- 最大 21 字节；`byte[0]`=符号+指数（正：`0xC1+exp`，负：`0x3E-exp`）
- `byte[1..]`=每字节 2 位数字（正：`digit+1`，负：`101-digit`）；负值以 `0x66` 填充
- 零：单字节 `0x80`

## 日期时间（fast）

- DATE=3B、TIME=5B、TIME_TZ=7B、DATETIME=8B、DATETIME2=9B、DATETIME_TZ=10B、DATETIME2_TZ=11B
- 位打包：year(15b)、month(4b)、day(5b)、hour(5b)、min(7b)、sec(6b)、nsec(29b×1000)；+int16 时区

## 测试

`tests/_mock_server.py` 模拟 DM8 服务端，`tests/test_pure_protocol.py` 覆盖握手、
SQL 执行、分页 fetch、类型编解码、连接池/异步。运行：

```bash
python3 -m unittest discover -s tests -p "test_*.py"
```
