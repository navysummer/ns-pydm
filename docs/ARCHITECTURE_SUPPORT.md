# 纯 Python 协议架构

ns-pydm 从 v0.0.16 起改用**纯 Python DM8 原生协议**实现，所有平台（macOS / Linux / Windows）
统一走同一套代码，不再依赖：

- ❌ GraalVM native-image `dmclient` 子进程
- ❌ 官方 `dmPython` C 扩展
- ❌ Java / JVM / JPype

## 分层结构

```
src/nspydm/
├── __init__.py            # 公共 API 导出
├── dbapi.py               # DB-API 2.0 入口（所有平台 → _pure 后端）
├── pool.py                # 线程安全连接池
├── _async/                # 异步 async/await 封装（复用 _pure 后端）
├── _backends/
│   ├── _pure_common.py    # 公共常量 / 异常层级 / 类型对象
│   └── _pure.py           # 纯 Python DB-API 2.0 后端（Connection/Cursor）
└── _proto/                # 纯 Python DM8 协议层（核心）
    ├── const.py           # 协议常量（opcode/类型码/偏移/掩码）
    ├── buffer.py          # ByteBuffer（帧/读写/校验）
    ├── codec.py           # 值编解码（Decimal/DateTime/LOB）
    ├── errors.py          # 错误码 → DB-API 异常映射
    └── protocol.py        # TCP 连接 / Greet·Login·Execute·Fetch 等消息
```

## 协议要点

- **消息帧**：4 字节长度前缀 + 64 字节头（stmtID@0、msgType@4、bodyLen@6、msgId@10、XOR@19）
- **校验**：XOR（offset 19）或 CRC32（尾部 4 字节，由服务器 greet 响应决定）
- **握手**：TCP → Greet(op 200) → Login(op 1)
- **SQL 执行**：Prepare(op 3) → Execute(op 5) / ExecMany(op 6/13) → Fetch(op 7)
- **事务**：Commit(op 8)、Rollback(op 9)
- **结果集**：列元数据（colType/prec/scale/nullable/itemFlag/名称）+ 行数据（分页 fetch）
- **类型编解码**：XDEC 十进制（打包 2 位/字节）、日期时间位打包、LOB in-row 头解析

> 协议行为参照社区 Go 驱动 [travelliu/dm](https://github.com/travelliu/dm) 与官方 dmPython 交叉验证。
> 测试使用 `tests/_mock_server.py` 模拟 DM8 服务端，无需真实数据库即可验证协议。

## 环境变量

纯 Python 实现，无需任何外部二进制环境变量（`DMCLIENT_PATH` 已移除）。
