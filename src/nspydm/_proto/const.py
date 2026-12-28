"""DM8 线协议常量。

数值全部从官方 dmPython C 源码与 Go 驱动 (travelliu/dm) 交叉验证提取，
字段布局与来源见 docs/PROTOCOL.md。
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 消息头（zq.go Dm_build_43..51）
# ---------------------------------------------------------------------------
HDR_SIZE = 64          # 固定头区长度
PAYLOAD_BASE = 20      # 消息专属字段起始偏移
OFF_STMT_ID = 0        # int32 stmtId
OFF_MSG_TYPE = 4       # int16 op
OFF_BODY_LEN = 6       # int32 bodyLen = len(buf) - 64
OFF_MSG_ID = 10        # int32 msgId（响应 <0 表示错误码）
OFF_RESERVED_14 = 14   # int32（0）
OFF_COMPRESS = 18      # byte 压缩标志（本驱动恒 0）
OFF_XOR_CHK = 19       # byte XOR(bytes[0:19])
MAX_MSG_SIZE = 0x20000000   # 消息最大长度
CRC_EXTRA = 4           # CRC32 附加长度（本驱动恒用 XOR 校验）

# ---------------------------------------------------------------------------
# 消息类型（op，int16）—— zq.go Dm_build_16..Dm_build_42
# ---------------------------------------------------------------------------
OP_HANDSHAKE = 200     # 握手/协商（连接建立后第一个消息）
OP_PING = 2
OP_PREPARE = 3         # 预编译
OP_FREE = 4            # 释放语句
OP_EXECUTE = 5         # 执行（携带 SQL 文本；executeNow 区分 prepare/execute）
OP_EXECMANY = 6        # 批量执行
OP_FETCH = 7           # 取下一批行
OP_COMMIT = 8
OP_ROLLBACK = 9
OP_CLOSE = 24
OP_EXECMANY2 = 13      # 批量执行（Execute2 模式）
OP_OPT_PARAM = 14
OP_CURSOR_OPEN = 15
OP_EXECUTE_DIRECT = 27
OP_LOB_CLOSE = 29
OP_LOB_DATA = 32       # LOB 数据分片
OP_44 = 44
OP_SET_ISO = 52
OP_71 = 71
OP_90 = 90
OP_OPT_PARAM_EXEC = 91

# ---------------------------------------------------------------------------
# 数据类型 —— zzn.go
# ---------------------------------------------------------------------------
T_CHAR = 0
T_VARCHAR2 = 1
T_VARCHAR = 2
T_BIT = 3
T_TINYINT = 5
T_SMALLINT = 6
T_INT = 7
T_BIGINT = 8
T_DECIMAL = 9
T_REAL = 10
T_DOUBLE = 11
T_BLOB = 12
T_BOOLEAN = 13
T_DATE = 14
T_TIME = 15
T_DATETIME = 16
T_BINARY = 17
T_VARBINARY = 18
T_CLOB = 19
T_INTERVAL_YM = 20
T_INTERVAL_DT = 21
T_TIME_TZ = 22
T_DATETIME_TZ = 23
T_XDEC_INT32 = 24
T_XDEC_INT64 = 25
T_DATETIME2 = 26
T_DATETIME2_TZ = 27
T_NULL = 28
T_RECORD = 40
T_ARRAY = 117
T_CLASS = 119
T_CURSOR = 120
T_PLTYPE_RECORD = 121
T_SARRAY = 122
T_CURSOR_ORACLE = -10

# 类型精度常量（zzn.go *_PREC）
PREC_DATE = 3
PREC_TIME = 5
PREC_DATETIME = 8
PREC_DATETIME2 = 9
PREC_TIME_TZ = 7
PREC_DATETIME_TZ = 10
PREC_INTERVAL_YM = 12
PREC_INTERVAL_DT = 24

# retSqlType —— Dm_build_100 基 = 127
RT_BASE = 127
RT_147 = 147   # print 消息
RT_148 = 148
RT_149 = 149   # explain
RT_151 = 151
RT_152 = 152
RT_153 = 153   # schema
RT_157 = 157   # execute
RT_158 = 158   # executemany
RT_159 = 159   # execute2
RT_160 = 160   # 查询结果集
RT_162 = 162   # 查询结果集（带 rowid 列）
RT_165 = 165
RT_166 = 166   # iso/readonly 设置响应
RT_178 = 178
RT_198 = 198   # format 日期/时间
RT_199 = 199   # format timestamp
RT_200 = 200   # format timestamp_tz
RT_197 = 197   # format time
RT_196 = 196   # format time_tz
RT_195 = 195   # oracle_date_language
RT_251 = 251

RT_QUERY = (RT_160, RT_162)
RT_EXEC = (RT_157, RT_158, RT_159)

# ---------------------------------------------------------------------------
# IO 类型 / 掩码（zb.go）
# ---------------------------------------------------------------------------
IO_TYPE_IN = 0
IO_TYPE_OUT = 1
IO_TYPE_INOUT = 2
IO_TYPE_UNKNOWN = -1

MASK_ORACLE_DATE = 1
MASK_ORACLE_FLOAT = 2
MASK_BFILE = 3
MASK_LOCAL_DATETIME = 4

ORACLE_DATE_SCALE_MASK = 0x00002000
LOCAL_DATETIME_SCALE_MASK = 0x00001000
ORACLE_FLOAT_SCALE_MASK = 0x81
BFILE_PREC = 512
BFILE_SCALE = 6
PARAM_COUNT_LIMIT = 65536

# 参数/行数据长度标记（zq.go Dm_build_57..65）
LEN_NULL = 0xFFFE       # 空值
LEN_VAR = 0xFFFF        # 随后 int32 长度
LEN_LOB_CTL = 0xFFFB    # LOB 控制块
LEN_0xFFF9 = 0xFFF9
LONG_DATA_THRESHOLD = 0xFF00  # 超出则需服务器支持 MsgVersion>=6

# 列/参数描述符 itemFlag 位
ITEMF_IDENTITY = 0x01
ITEMF_LOB = 0x02
ITEMF_READONLY = 0x04
ITEMF_TYPE_RECOMMEND = 0x08
ITEMF_HAS_DEFAULT = 0x0100

RSBDTA_FLAG = 2        # rsBdta 标志值
RSBDTA_OFF = 0

# 特殊响应 msgId（za.go EC_*）
MSG_OK = 0
MSG_RN_EXCEED_ROWSET = -7036    # 不视为错误（结果集超限，需 fetch）
MSG_BP_WITH_ERROR = -7017       # 批量部分行失败（可继续）

# ---------------------------------------------------------------------------
# 登录（zq.go Dm_build_430..454）
# ---------------------------------------------------------------------------
CLIENT_TYPE_OLD = 2
CLIENT_TYPE_NEW = 5
MAX_USER_PASS_LEN = 128

LANGUAGE_CN = 0
LANGUAGE_EN = 1
LANGUAGE_CNT_HK = 2

# 线上 iso 级别值（g2dbIsoLevel）
ISO_WIRE_DEFAULT = 0
ISO_WIRE_UNCOMMITTED = 1
ISO_WIRE_COMMITTED = 2
ISO_WIRE_REPEATABLE = 3

# 请求固定偏移
LOGIN_CLIENT_TYPE = 20
LOGIN_ISO_LEVEL = 24
LOGIN_LOCALE = 28
LOGIN_READ_ONLY = 32
LOGIN_TIMEZONE = 33
LOGIN_SESSION_TIMEOUT = 35
LOGIN_MPP = 39
LOGIN_RW_SEPARATE = 40
LOGIN_NEW_LOB_FLAG = 41
LOGIN_OS_AUTH = 42

# 响应固定偏移
LR_MAX_ROW_SIZE = 20
LR_DDL_AUTO_COMMIT = 28
LR_ISO_LEVEL = 29
LR_CASE_SENSITIVE = 33
LR_BACKSLASH_ESCAPE = 34
LR_SVR_STAT = 35
LR_SVR_MODE = 36
LR_CONST_PARA_OPT = 37
LR_DB_TIMEZONE = 38
LR_NEW_LOB_FLAG = 40
LR_BUFPREFETCH = 41
LR_LIFETIME = 43
LR_DSC_CONTROL = 44
LR_BUF_PREFETCH = 41
LR_LIFE_TIME = 43
LR_DSC_CONTROL = 44
LR_INSTANCE_NAME = 45

# 握手（op 200）偏移（Dm_build_568..590）
HS_C_REQ0 = 20
HS_C_COMPRESS = 24
HS_C_ENCRYPT_FLAG = 28
HS_C_ENCRYPT_MODE = 29
HS_C_BDATA_RS = 30
HS_C_COMPRESS_ID = 31
HS_C_LOGIN_CERT = 32
HS_C_FLAG0 = 33
HS_C_FLAG1 = 34
HS_C_MSG_VERSION = 35
HS_R_SSL_ENCRYPT = 20
HS_R_GLOBAL_SERIES = 24
HS_R_ENCODING_TYPE = 28   # 1=UTF8, 2=EUCKR, 其他=GB18030
HS_R_COMPRESS = 32
HS_R_RESERVED_36 = 36
HS_R_BDATA_RS = 40
HS_R_COMPRESS_ID = 41
HS_R_RESERVED_43 = 43
HS_R_CRC_ENABLED = 44
HS_R_NEW_CLIENT_TYPE = 45
HS_R_MSG_VERSION = 47

# 执行消息固定偏移
EXEC_FLAG_RET_SQL_TYPE = 38   # Dm_build_493
EXEC_FLAG_BDATA = 48          # Dm_build_257

# exec 响应 execRetInfo 固定偏移
ER_RET_SQL_TYPE = 20
ER_COL_COUNT = 22
ER_UPDATE_COUNT = 24
ER_OUT_PARAM_COUNT = 32
ER_RS_UPDATABLE = 34
ER_ROW_FETCH_COUNT = 35
ER_PRINT_LEN = 39
ER_RS_BDATA = 43
ER_RS_FLAG2 = 44
ER_ROWID = 43
ER_EXEC_ID = 51
ER_RS_CACHE_OFFSET = 55
ER_FLAG = 59
ER_TRX_STATUS = 60

# prepare 响应固定偏移
PR_RET_SQL_TYPE = 20
PR_PARAM_COUNT = 22
PR_COL_COUNT = 24
PR_TRX_STATUS = 34

# fetch 请求/响应固定偏移
FETCH_START_ROW = 20
FETCH_END_ROW = 28
FETCH_STMT_ID = 36
FETCH_PREFETCH = 38
FETCH_PREFETCH_MIN = 32
FETCH_PREFETCH_MAX = 65536
FR_UPDATE_COUNT = 20
FR_ROW_COUNT = 28

# LOB 头（k.go / zn.go）
NBLOB_HEAD_IN_ROW_FLAG = 0
NBLOB_HEAD_BLOBID = 1

# DECIMAL（XDEC）编码
XDEC_MAX_SIZE = 21
DEC_FLAG_ZERO = 0x80
DEC_FLAG_POSITIVE = 0xC1
DEC_FLAG_NEGATIVE = 0x3E
DEC_NUM_POSITIVE = 1
DEC_NUM_NEGATIVE = 101

# ---------------------------------------------------------------------------
# 别名（协议引擎统一命名）
# ---------------------------------------------------------------------------
# 头区
OFF_MSGTYPE = OFF_MSG_TYPE
OFF_LEN = OFF_BODY_LEN
OFF_MSGID = OFF_MSG_ID
OFF_XOR = OFF_XOR_CHK
OFF_STMTID = OFF_STMT_ID
MAX_MSG_LEN = MAX_MSG_SIZE

# op 别名
OP_GREET = OP_HANDSHAKE
OP_LOGIN = 1

# 错误码别名
EC_RN_EXCEED_ROWSET_SIZE = MSG_RN_EXCEED_ROWSET

# 响应子类型别名
RS_TYPE_RESULTSET = RT_160
RS_TYPE_RESULTSET_ROWID = RT_162
RS_TYPE_EXECUTE = RT_157
RS_TYPE_EXECMANY = RT_158
RS_TYPE_EXECMANY2 = RT_159
RS_TYPE_SCHEMA = RT_153
RS_TYPE_EXPLAIN = RT_149
RS_TYPE_ISOLEVEL = RT_166

BDTA_FLAG = RSBDTA_FLAG

# 登录客户端类型别名
LOGIN_CLIENT_TYPE_DEFAULT = CLIENT_TYPE_NEW
LOGIN_CLIENT_TYPE_NEW = CLIENT_TYPE_NEW
LOGIN_CLIENT_TYPE_OLD = CLIENT_TYPE_OLD

# itemFlag 别名
ITEM_FLAG_IDENTITY = ITEMF_IDENTITY
ITEM_FLAG_LOB = ITEMF_LOB
ITEM_FLAG_READONLY = ITEMF_READONLY

# 长度标记别名
LONG_NULL = LEN_NULL
LONG_VARLEN = LEN_VAR

# 默认精度
PREC_DEFAULT = 0

# ISO 级别（DB-API 语义值）
ISO_LEVEL_READ_UNCOMMITTED = 1
ISO_LEVEL_READ_COMMITED = 2
ISO_LEVEL_READ_COMMITTED = 2
ISO_LEVEL_REPEATABLE_READ = 3

# greet 响应偏移别名（Go zq.go Dm_build_578..590 精确值）
GR_OFF_SSL = HS_R_SSL_ENCRYPT          # 20 (i32)
GR_OFF_SERIES = HS_R_GLOBAL_SERIES      # 24 (i32)
GR_OFF_ENCCODE = HS_R_ENCODING_TYPE     # 28 (i32)
GR_OFF_COMPRESS = HS_R_COMPRESS         # 32 (i32)
GR_OFF_BDTA = 40                        # 40 (byte) bdtaRS 回显
GR_OFF_COMPRESSID = 43                  # 43 (byte) 实际 compressID
GR_OFF_ISBDTA = 42                      # 42 (byte) isBdtaRS
GR_OFF_CRC = 45                         # 45 (byte) crcEnabled
GR_OFF_NEWCLIENT = 47                   # 47 (byte) newClientType
GR_OFF_MSGVER = 48                      # 48 (u16) MsgVersion

# login 响应偏移别名
LO_OFF_MAXROWSIZE = LR_MAX_ROW_SIZE
LO_OFF_READONLY = LOGIN_READ_ONLY
LO_OFF_CASE = LR_CASE_SENSITIVE
LO_OFF_TZ = LR_DB_TIMEZONE
LO_OFF_INST = LR_INSTANCE_NAME
LO_OFF_READBASECOLNAME = 20
