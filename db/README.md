# PostgreSQL 数据库

在仓库根目录运行以下命令。环境为 PostgreSQL 16、Python 3.12、psycopg 3。验收测试另需 pytest、Werkzeug。开发机已有的 `gpdb` conda 环境包含这些依赖。

## 建库、迁移和加载 mini

以下 PowerShell 命令在本机 PostgreSQL 上创建示例开发库 `gpdb_dev`。首次建库需要 CREATEDB 权限，示例连接使用本机 trust 认证。

```powershell
conda activate gpdb
$env:DATABASE_URL = 'postgresql://postgres@localhost:55432/postgres'
createdb --maintenance-db=$env:DATABASE_URL --template=template0 --encoding=UTF8 gpdb_dev

$env:DATABASE_URL = 'postgresql://postgres@localhost:55432/gpdb_dev'
python db/migrate.py
python db/fixtures/load_mini.py
python -m pytest db/tests -q
```

已激活的 Bash 环境使用同样的命令，将两处赋值写成 `export DATABASE_URL='…'`，建库命令中的参数使用 `--maintenance-db="$DATABASE_URL"`。迁移和 mini 脚本始终使用环境变量指定的目标数据库。数据库已存在时，可直接从迁移开始。

空库按编号依次应用 001–007，再次运行输出 `0 migration(s) applied.`。每个 SQL 文件及其 `public.schema_migrations` 登记处于同一事务，文件执行失败后可修复并重跑。数据库会话级 advisory lock 串行化并发迁移。

**加载 mini 会替换目标库中的业务数据**，包括账户、集合、备注、批次、注释与暂存行。清空、身份序列重置和加载在同一事务内完成。species、evidence_code 和迁移记录保留。相同输入会得到相同的业务数据和 ID。固定测试账号为 alice、bob 和 admin，均使用密码 `password`。[mini 场景与 ID](fixtures/mini/README.md)

pytest 用 DATABASE_URL 的主机、凭据与连接选项连接维护库 postgres，自建 UTF-8 的 `gpdb_a1_test`，会话结束时删除。它只对自己成功创建的库执行删除。如果同名库已被其他用途占用，CREATE DATABASE 会报告冲突。每项反例通过事务回滚相互隔离。

## 仓储与导入接口

Python 可直接调用 `db.migrate.migrate(database_url)`、`db.fixtures.load_mini.load_mini(database_url)`。四张暂存表统一使用 `(line_no bigint, raw_line text)`，适合通过 psycopg 的 COPY write_row 写入带制表符的原始文本。导入计数、行哈希与历史字段定义见[数据字典](../docs/数据字典.md)，候选键推导见[规范化分析](../docs/规范化分析.md)。

GAF 的冲突目标为 `ON CONFLICT (row_hash) WHERE is_active`。命中时刷新 last_seen_batch_id，首见版本保存在原行。失效时同时写入 is_active=false 和 retired_batch_id，恢复时同时写入 true 和 NULL。同版本的 failed 与 succeeded 批次可以共存。

每个查询文件是一条只读 SELECT。psycopg 直接接受文件全文和参数字典。调用时传入表中的所有参数，可选筛选传 Python 的 None。Q4 和带 set_id 的 Q5 由调用方先验证集合的存在与可读权限。API 层负责参数校验和分页。

| 查询 | 必传参数键 | 结果 |
| --- | --- | --- |
| [Q1 基因检索](queries/q1.sql) | q、match（exact / prefix） | 每基因最佳匹配一行。按完整结果的不同基因数判断 ambiguous。 |
| [Q2 蛋白注释](queries/q2.sql) | accession、aspect、evidence_category、evidence_code、include_not | 默认筛选取 None、include_not 传 False。每条当前注释含最近确认的 source_version 和 batch_id。 |
| [Q3 双 GO](queries/q3.sql) | go_a、go_b、evidence_category | 两个不同 GO 主 ID。返回 protein_name、accession、genes 和逐术语证据。[INTERSECT 对照](queries/q3_intersect.sql) |
| [Q4 集合比较](queries/q4.sql) | a、b、op | 交、并、两个方向的差取 intersection、union、a_minus_b、b_minus_a。单行 counts、items，即使交集为空也有计数。 |
| [Q5 分组统计](queries/q5.sql) | group_by、set_id | aspect / evidence_category / evidence_code。set_id 传 None 表示全局。 |
| [Q6 批次报告](queries/q6.sql) | batch_id、issue_type | 批次全部字段、三类问题实际计数、unmapped_ids、issues。issue_type 传 None 取全清单。 |

例如复用 Q1 时，工作目录为仓库根目录。

```python
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

statement = Path("db/queries/q1.sql").read_text(encoding="utf-8")
with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
    rows = conn.execute(statement, {"q": "DEMO_REPAIR", "match": "exact"}).fetchall()
    print([row["symbol"] for row in rows])  # ['BRCA1', 'BRCA2']
```

[固定期望结果](queries/expected/)按查询记录列名、输入参数与有序结果行。Q3 的两个文件共用一组期望。日期按 ISO 格式比较，测试连接使用 UTC。

## 数据库验证

数据库测试在 PostgreSQL 16 上验证迁移可重复执行、mini 可重复加载，且加载失败会回滚。查询测试逐列比对固定结果，包含 Q3 的两种写法和 Q4 的四种集合运算。约束测试通过非法输入验证 CHECK、外键、主键、唯一约束和部分唯一索引，并与 PostgreSQL 系统目录核对覆盖情况。数据字典测试逐表核对列名与类型。[数据库测试](tests/) · [正式快照一致性核对](../docs/一致性核对.md)
