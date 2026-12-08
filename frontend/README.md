# 修复图谱前端

BIO3514 P01 基因—蛋白质功能注释数据库的 React 18 客户端。支持基因和双 GO 检索、蛋白证据追溯、基因集合、注释统计、导入报告与维护者备注。以下前端命令均在 `frontend/` 执行，验收环境为 Node 24、npm 11。

## 使用模拟数据

```powershell
npm ci
$env:VITE_USE_MOCKS = 'true'
npm run dev
```

Git Bash 使用 `VITE_USE_MOCKS=true npm run dev`。打开本地前端，页脚应显示“模拟数据”和各来源的版本。MSW 在开发模式下先于 React 启动。[打开修复图谱](http://127.0.0.1:5173/)

| 身份 | 模拟用户名 | 演示密码 | 可用功能 |
| --- | --- | --- | --- |
| 访客 | 无需登录 | — | 检索、查看备注及证据、读取与比较公开集合 |
| 研究者 | `researcher` | `demo-only` | 创建集合，更改自己的集合、成员及可见性 |
| 维护者 | `maintainer` | `demo-only` | 编辑备注、查看导入批次与问题清单、维护已有的自有集合 |

登录页也可注册研究者。模拟账户、集合和备注保存在当前来源的 `localStorage` 键 `gpdb.mock.data.v1`。该标签页的登录令牌保存在 `sessionStorage`，模拟与真实模式各自使用独立的键。要恢复初始样例，可退出登录、删除上述模拟数据键并刷新。

### 可复现的操作

- 精确检索 `DEMO_REPAIR`，可选 BRCA1 或 BRCA2。点击 `HGNC:1100` 再打开 `P38398`，`GO:0006281` 有 IMP 和 IEA 两行。勾选“包含 NOT 注释”可查看负注释。[浏览器实测截图](docs/mock-search.png)
- 双 GO 查询默认使用 DNA repair（`GO:0006281`）和 nucleus（`GO:0005634`），每个命中蛋白分别显示两项术语的证据。按英文名称前缀或 GO ID 可选取其他术语。
- 研究者创建私有空集合，粘贴 `BRCA1 ATM DEMO_REPAIR UNKNOWN-ID`，选择“跳过歧义标识符”。首次结果为新增 2、未映射 1、歧义 1。选定候选 `HGNC:1101` 并提交即可单独加入 BRCA2。将歧义规则改为“添加全部候选”时，结果仍列出歧义项。
- 维护者打开批次 11。该批次共读取 23 行，其中新增 20 行，未映射、重复、拒绝各 1 行。每个标签均可下载完整 TSV。
- 维护者在同一浏览器的两个标签页编辑同一条蛋白备注。先后保存会触发 409，第二页会显示服务器版本和正文，保留本地草稿。核对并调整草稿后可基于服务器返回的版本再次保存。

mini 数据使用教学别名 `DEMO_REPAIR`。模拟模式支持 `DEMO_REPAIR` 和 `REPAIR` 两个查询。模拟注释、引用组合及批次供界面演示。

## 连接 Flask 后端

1. 在仓库根目录打开第一个 PowerShell，激活 `gpdb` 环境。按后端开发说明设置 `DATABASE_URL` 与 `JWT_SECRET_KEY`。正式快照演示库示例为 `postgresql://postgres@localhost:55432/gpdb_demo`。运行后端开发脚本，Flask 将监听 `5000` 端口。

   ```powershell
   conda activate gpdb
   .\scripts\dev-backend.ps1
   ```

2. 在第二个 PowerShell 中进入 `frontend/`，按锁文件安装并启动开发服务器。

   ```powershell
   npm ci
   $env:VITE_USE_MOCKS = 'false'
   npm run dev
   ```

3. 刷新本地前端。通过前端地址访问 `/api/v1/health`，应得到 `{"status":"ok","db":"ok"}`。页脚版本取自当前演示库。登录 `/login` 时使用连接库中的研究者或维护者账户。可分别核对私有集合和导入报告的访问权限。[本地 API 状态](http://127.0.0.1:5173/api/v1/health)

Git Bash 的真实模式命令为 `VITE_USE_MOCKS=false npm run dev`。切换模式需重启 Vite 并刷新页面。前端全部应用请求走同源 `/api/v1/`，Vite 将 `/api` 代理到 `http://localhost:5000`。生产构建始终连接真实 API，部署端应将 `/api/` 转给后端，页面深链接回落到 `dist/index.html`。

## 前端使用的 API 契约

`npm run gen:api` 由 openapi-typescript 读取 `../docs/api/openapi.yaml`，生成 `src/api/schema.d.ts`。`src/api/types.ts` 从生成的 `components`、`operations` 派生领域类型和查询参数。契约更新后重新运行生成命令、检查差异并执行测试。[OpenAPI 契约](../docs/api/openapi.yaml)

| 场景 | 请求和响应 |
| --- | --- |
| 备注 | `GET/POST /notes` 使用 `target_type` 和内部数字 `target_id`。蛋白页面从详情读取 `protein_id`。备注含 `author_id`、`updated_by`。 |
| 版本冲突 | `PUT /notes/{id}` 提交 `body` 和 `version`。HTTP 409 的 `error.details` 含 `current_version` 与完整的 `current` 记录。 |
| 集合详情 | `n_members` 为成员总数。`members`、`page`、`page_size`、`total` 与集合字段同级，分页描述成员列表。`description` 可为空。 |
| 批量添加 | `added` 和 `already_present` 按不同 `gene_id` 计数。`unmapped` 和 `ambiguous` 按输入顺序返回，歧义项为 `{input,candidates}`。默认 `on_ambiguous=skip`，可按稳定 ID 补选。 |
| 数据版本与健康 | `/meta` 返回数组，每个来源有 `source`、`source_version`、`snapshot_id` 和 `batch_id`。空库返回 `[]`。健康检查成功时返回 `status` 和 `db`。 |
| 集合权限 | 我的集合传 `scope=mine`，可读集合、比较和统计选择器传 `scope=readable`。研究者可以创建集合，所有者可以修改。 |
| 注册 | `POST /auth/register` 接受非空 `username` 和 `password`。成功后返回 201 和研究者账户，随后登录获取令牌。提交 `role` 返回 422。 |
| 基因与蛋白详情 | 基因包含 `gene_sets`、`taxon_id` 和 `id_namespace`。蛋白包含 `protein_id`、`taxon_id` 和 `entry_version`，六项正向注释计数位于 `summary`。 |
| 检索与双 GO | `ambiguous` 按全部匹配的不同基因数判断。`go_all` 是两个不同 GO ID 组成的数组，HTTP 使用单个逗号分隔参数。术语自动补全须传非空 `q`。 |
| 统计与导出 | `/stats/annotations` 返回 `{items}`，前端按每页 50 行分页。集合和问题附件使用 `Content-Disposition` 中的文件名，集合比较导出时读取全部结果页。 |
| 导入与错误 | 导入时间为 ISO 日期时间。问题行号与源标识符可为 `null`。错误对象含 `details`，401 响应包含 Bearer 认证头。 |

## 测试与构建

运行 `npm run lint`、`npm run test -- --run` 和 `npm run build` 可依次检查 ESLint 规则、运行 Vitest 并生成生产构建。构建包含 TypeScript 类型检查。

契约测试读取 OpenAPI YAML，检查 MSW 返回的 HTTP 状态、媒体类型，并按 JSON Schema 2020-12 校验响应体。CSV/TSV 另检查附件头，204 检查空响应。组件测试覆盖 409 保留草稿、过期会话、登录回跳、候选补选、列表翻页、空状态、错误重试和完整导出。[契约测试](src/test/contract.test.ts)

| 浏览器实测页面 | 观察结果 |
| --- | --- |
| `/`、`/?q=DEMO_REPAIR&match=exact`、`/?tab=go` | 基因候选为 BRCA1、BRCA2。默认双 GO 命中 4 个蛋白 |
| `/genes/HGNC:1100`、`/proteins/P38398` | 显示基因到蛋白的映射，默认有 4 条直接正向注释 |
| `/sets?scope=readable`、`/sets?scope=mine`、`/sets/1`、`/sets/3`、`/sets/compare` | 访客看到 2 个公开集合，默认交集为 BRCA1。研究者回跳私有集合后，从 `DEMO_REPAIR` 的两个候选中单独加入 BRCA2 |
| `/stats` | P、C、F 三组分别有 11、4、4 条正向注释 |
| `/login`、`/imports`、`/imports/11?type=rejected#issues` | 访客跳转登录，维护者回到原批次及指定问题标签，看到两批导入数据、拒绝来源标识符 `GO:DEMO` |

真实 Flask 接口的页面验证包括集合权限、备注并发和正式快照的查询结果。[mini 数据验证](docs/e2e/mini-walkthrough.md) · [正式快照验证](docs/e2e/formal-snapshot.md)
