# mini 数据的浏览器端到端验证

前端使用真实 API（`VITE_USE_MOCKS=false`）。浏览器从 Vite 的 5173 端口经同源 `/api/v1/` 访问 Flask 的 5000 端口。mini 数据包含 11 个基因、12 个蛋白，可在独立数据库中依次运行 `python db/migrate.py` 和 `python db/fixtures/load_mini.py` 加载。

健康检查返回 `{"status":"ok","db":"ok"}`。页脚的 gene_list、go_gaf、go_ontology、uniprot 来源分别对应批次 1、5、3、2，GO GAF 的快照为 `mini-2`。[固定样例与预期](../../../db/fixtures/mini/README.md)

## 浏览器操作与结果

| 流程 | 操作与实际结果 | 截图 |
| --- | --- | --- |
| 基因检索与详情 | 精确查 `DEMO_REPAIR` 得到 BRCA1、BRCA2。选择 `HGNC:1100` 后进入 BRCA1，再打开 P38398。`RNF53`、`672`、`ENSG00000012048`、`P38398` 各自只命中 BRCA1，界面给出不同匹配来源 | [歧义候选](01-gene-search.png) |
| 注释与证据 | P38398 有 3 条正向注释、2 个不同 GO 术语、2 条实验证据。`GO:0006281` 有 IMP、IEA 两行。开启 NOT 后出现额外的 `GO:0003677`，再限定 P、experimental 只剩 IMP。CDKN2A 有 P42771、Q8N726 两个条目，后者正确显示零注释 | [蛋白证据](02-protein-evidence.png) |
| 双 GO 与统计 | 用 `DNA rep` 前缀选中 `GO:0006281`，与 `GO:0005634` 组合命中 P38398、P51587、Q06609。限定 experimental 后只剩前两个。全库统计中 P、C、F 的正向注释数为 9、5、2 | [双 GO 结果](03-dual-go.png) |
| 注册、登录与角色 | 从受限批次的深链接进入登录页，注册新账户后自动以研究者身份登录。回到原地址显示权限提示，顶栏隐藏导入入口。alice 登录后可见两个既有私有集合。bob 访问 alice 新建的私有集合得到 403 | [研究者守卫](04-role-guard.png) |
| 创建与维护集合 | alice 新建私有集合 4，粘贴 `ATM P38398 P38398 DEMO_REPAIR MINI_UNMAPPED`。首次新增 2，未知 1，歧义 1。重复提交时已存在 2。补选 `HGNC:1101` 后只加入 BRCA2。从基因详情再加入 RAD51。从成员表移除 ATM，真实接口返回 204 | [批量结果与补选](05-batch-members.png) |
| 比较与导出 | `Repair A`、`Repair B` 各 3 个基因，交集为 BRCA2、RAD51，并集为 4 个基因。A−B 仅 BRCA1，B−A 仅 ATM。实际下载了私有集合 CSV、TSV 和并集 TSV，并逐行读取核对 | [集合并集](06-set-compare.png) |
| 导入与问题文件 | 管理员 admin 登录后回到 `/imports/5?type=duplicate#issues`，显示重复项。批次 5 共读 21 行，新增 15、未变更 3、重复 1、拒绝 1、未映射 1，另有失效 1。三类标签及各自下载文件均命中预期行。按失败状态筛出批次 6，详情显示 `Checksum mismatch` | [批次与问题](07-import-issues.png) |
| 备注与乐观锁 | 两个标签页分别以 admin 登录，打开 P38398 的备注 2。两页都从版本 1 开始编辑，先保存的一页得到版本 2，后保存的一页收到 409 并保留草稿。核对服务器正文、合并后再次提交得到 200 和版本 3。新建备注得到 201。数据库回读两条记录都指向 `protein_id=1` | [版本冲突与草稿](08-note-conflict.png) |

**下载内容**　在变更集合成员前下载的 `gene-set-4.csv` 和 `gene-set-4.tsv` 均包含表头及 ATM、BRCA1、BRCA2 三行，accession 分别为 Q13315、P38398、P51587。`compare-1-2-union.tsv` 有 `stable_id`、`symbol` 两列和 4 行基因。三个问题文件的列为 `line_no, source_id, issue_type, reason`，分别含第 20 行 `Q9ZZZ9/unmapped`、第 21 行 `P38398/duplicate`、第 22 行 `GO:BAD/rejected`。服务端为三个分类均指定 `import-5-issues.tsv`，浏览器在同一下载目录保存重名文件时添加序号。

## 登录回跳与下载

匿名访客打开私有集合时，接口返回 403 和 `forbidden`，前端转入登录并保留路径、查询参数与锚点。通过 `/sets/4?view=members#first` 登录后，所有者 alice 可读成员，其他研究者 bob 在原路由看到权限提示。

模拟接口与真实接口均通过 `Content-Disposition` 指定批次问题附件名 `import-{id}-issues.tsv`，客户端下载时保留该文件名。

## 测试结果与运行方法

| 命令 | 实测结果 |
| --- | --- |
| `npm ci` | 安装 333 个包，审计 334 个包，0 项已知漏洞 |
| `npm run lint` | ESLint 通过，0 警告 |
| `npm run test -- --run` | 4 个 Vitest 文件，82/82 项通过 |
| `npm run build` | TypeScript 检查通过，Vite 转换 100 个模块，生产 JS 为 85.70 kB gzip |
| `npm run e2e` | Edge 无头浏览器经 Vite 访问真实 Flask，5/5 项通过 |

`npm run e2e` 独立于 Vitest。先启动 Flask 和真实模式的 Vite，再在 `frontend/` 执行。默认地址是 `http://127.0.0.1:5173`，可用 `E2E_BASE_URL` 指定已有前端。前两个用例核对数据库版本、BRCA1 蛋白摘要和逐术语证据。另两个用例分别需要研究者和维护者账户。第 5 个用例使用 mini 的 alice 私有集合与 CDKN2A 双 accession 样例。该冒烟套件只读取数据和导出文件。[开发环境](../../../docs/开发环境.md) · [Playwright 用例](../../e2e/real-backend.e2e.ts)

在已安装 Edge 的 Windows 环境，可在 PowerShell 输入下方命令，在凭据框中填写 mini 账户的密码。

```powershell
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:E2E_MINI = '1'
$reader = Get-Credential -UserName alice -Message 'mini 研究者账户'
$env:E2E_RESEARCHER_USERNAME = $reader.UserName
$env:E2E_RESEARCHER_PASSWORD = $reader.GetNetworkCredential().Password
$curator = Get-Credential -UserName admin -Message 'mini 维护者账户'
$env:E2E_MAINTAINER_USERNAME = $curator.UserName
$env:E2E_MAINTAINER_PASSWORD = $curator.GetNetworkCredential().Password
npm run e2e
```

其他环境可运行 `npx playwright install chromium` 并使用默认浏览器。正式快照验证时将 `E2E_MINI` 设为 `0`，使用演示库的账户。缺少相应凭据时，Playwright 会将该角色用例标为跳过。

正式快照的六项业务查询另有页面结果和截图。[正式快照核对](formal-snapshot.md)
