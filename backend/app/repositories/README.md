# 仓储层接口

HTTP 资源层（`backend/app/resources/`）校验请求并管理事务。仓储层（`backend/app/repositories/`）使用传入的 PostgreSQL 连接执行参数化查询并返回结果。

## 模块与函数命名

- 一个 openapi tag 对应一个模块：`users.py`（auth）、`genes.py`、`proteins.py`（含 go-terms）、`stats.py`、`sets.py`、`imports.py`、`notes.py`。
- 业务查询与写入使用和 OpenAPI `operationId` 同名的函数。`health` 和 `meta` 在资源层直接查询数据库。认证接口使用三个账户函数。
  - `users.get_user_by_username(conn, *, username) -> dict | None` 按用户名查询，返回记录包含 `password_hash`。
  - `users.get_user(conn, *, user_id) -> dict | None` 按用户 ID 查询。
  - `users.create_user(conn, *, username, password_hash, role="researcher") -> dict` 创建账户，用户名重复时抛出 `Conflict`。

  `app/auth.py` 计算和校验密码哈希并签发令牌，仓储层存取哈希值。

## 函数签名

```python
def <operation_id>(conn, *, <openapi 的 path/query/body 参数名，snake_case>, user_id=None, role=None) -> dict | list
```

- `conn`：由资源层传入（`app.db.connection()` 或 `app.db.transaction()`，`dict_row`）。需要原子性的写操作（如批量添加成员）由**资源层**用 `transaction()` 包裹；仓储函数自身不提交、不回滚。
- 资源层负责参数解析、校验格式与上限（`page_size` ≤ 100、identifiers ≤ 500 等），然后以关键字参数传入；仓储层可以相信参数类型已经正确。
- `user_id` / `role`：需要权限判断的操作传入当前用户（公开操作也可传入，用于例如 `get_gene` 返回“当前用户包含该基因的集合”）。**所有者校验在仓储层完成**（SQL 中带 `owner_id` 条件），不满足时抛 `Forbidden` 或 `NotFound`。
- 返回值即 openapi 中对应 200/201 响应体的结构（字段名完全一致）：分页操作返回完整封装 `{items, page, page_size, total}`；`export_gene_set` 返回行的 `list[dict]`，由资源层格式化为 TSV/CSV。
- 异常：只抛 `app.repositories.errors` 中的 `NotFound`、`Forbidden`、`Conflict`、`Invalid`，`details` 内容遵循 openapi（如备注版本冲突时给出 `current_version`、`current`）。
- SQL 一律参数化。能复用 `db/queries/*.sql` 的直接从文件读取（路径相对于仓库根目录），保证“真值 SQL”只有一份。
