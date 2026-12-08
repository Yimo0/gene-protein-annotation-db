# 正式快照页面一致性核对

快照 `2026-12-08` 装载在 `gpdb_demo`。浏览器通过 Vite（5173）与 Flask（5000）访问真实 API，`VITE_USE_MOCKS=false`。下表六项页面结果均与 SQL 和 API 核对值一致。[SQL 与 API 核对结果](../../../docs/一致性核对.md) · [mini 数据的账户权限与备注冲突](mini-walkthrough.md)

## 六项业务查询的页面结果

| 页面操作 | 浏览器实测 | 对照结果 |
| --- | --- | --- |
| 精确检索 `FACD` | 显示“多个候选”。两行依次为 BRCA2（HGNC:1101）和 FANCD2（HGNC:3585），匹配来源均为别名，各映射 1 个蛋白。[截图](demo/01-facd.png) | **一致** |
| 打开 `P38398`，筛选 F 和 experimental | 默认显示 331 条、7 页。筛选后显示 135 条、3 页，每页 50 条。[截图](demo/02-brca1-filter.png) | **一致** |
| 双 GO 查询 `GO:0006281 × GO:0005634` | 全部证据为 201 个蛋白，experimental 为 57 个，electronic 为 101 个。对应页数为 5、2、3。[截图](demo/03-double-go-electronic.png) | **一致** |
| 比较清单集合 A、B | 两集合各 3 个基因。交集为 BRCA2、RAD51（2），并集为 ATM、BRCA1、BRCA2、RAD51（4）。A−B 只有 BRCA1，B−A 只有 ATM。[截图](demo/04-compare.png) | **一致** |
| 全库与集合 A 注释统计 | 全库 C、F、P 分别为 14,340、18,018、8,243 条，合计 40,601 条。experimental 行为 430 个蛋白、22,656 条注释。集合 A 的 C、F、P 均有 3 个蛋白，注释数依次为 260、364、174。[截图](demo/05-stats-a.png) | **一致** |
| 维护者读取 `go_gaf`、`gene_list` | `#3 go_gaf` 读取、新增均为 40,667，未变更为 0。`#4 gene_list` 读取 440、新增 0、未变更 440。两个批次的未映射、重复、拒绝标签分别显示空清单，失效计数也均为 0。[截图](demo/06-import-gaf.png) | **一致** |

## 演示数据与权限验证

| 演示环节 | 实测 |
| --- | --- |
| 歧义到蛋白 | 精确查 `SLX1` 得到 SLX1A（HGNC:20922）、SLX1B（HGNC:28748）。分别打开两条基因记录，均指向审核过的 Q9BQ83 |
| 证据到批次 | Q9BQ83 摘要为 51 条正向注释、18 个不同 GO、27 条实验证据。限定 P、experimental 后剩 11 条。首行 `GO:0000724` 显示 `involved_in`、`IMP`、`PMID:19595721`、`UniProt`、`2026-08-05` 和批次 `#3`。[截图](demo/slx1-evidence.png) |
| 双 GO | 分别用 `DNA repair`、`nucleus` 自动补全并提交。全部证据的首行是 A4GXA9，两项证据均为 IEA。实验证据的首行是 O14757，两个术语的证据分别为 IMP 和 EXP、IDA |
| 两组候选 | alice 创建私有 `Repair-A`（ID 1）和公开 `Repair-B`（ID 2），新建时成员数均为 0。按两份演示文本提交，A 新增 BRCA1、BRCA2，`SLX1` 留在歧义列表。B 新增 BRCA2、RAD51。两次提交均为已存在 0、未映射 0。独立登录的 bob 只看到 B，直达 A 收到 403 |
| 演示集合比较 | 按演示文本，A、B 各 2 个成员。交集为 BRCA2（1），并集为 BRCA1、BRCA2、RAD51（3），A−B 为 BRCA1，B−A 为 RAD51。下载的 `compare-1-2-intersection.tsv` 有表头及一行 `HGNC:1101 / BRCA2`。集合 A 的 TSV 有两行成员，accession 分别为 P38398、P51587 |
| 扩充集合后比较 | 向 A 加入 RAD51、向 B 加入 ATM，各新增 1 个。此时两集合各有 3 个成员，对应上表的集合比较与集合 A 统计 |
| 全库统计 | 三类 GO 的不同蛋白数分别为 C 437、F 437、P 439。切至证据类别后，experimental 与 electronic 两组均与 SQL 一致。electronic 组有 437 个蛋白、5,465 条注释 |
| 批次与下载 | admin 查看列表并筛选成功，共有 4 批。`#1` GO 本体读取和新增均为 12,688，`#2` UniProt 读取和新增均为 439。`#3` 的输入文件为 `goa_subset.gaf.gz`。实际下载的 `import-3-issues.tsv` 只有 `line_no / source_id / issue_type / reason` 四列表头，零条问题记录 |
| 重导与刷新 | 在正式快照的独立副本上运行 `python -m etl load --snapshot data/snapshot/2026-12-08`，四个来源的 `action` 都是 `skipped`，批次 ID 保持 1 至 4。`python -m etl report --batch 3 --issues unmapped --format tsv` 只有四列表头。刷新正式库的维护页后仍显示 4 个批次 |

来源版本取自页脚 `/meta`。四个来源均显示快照 `2026-12-08`，对应 gene_list `2026_04/#4`、go_gaf `2026-08-05/#3`、go_ontology `releases/2026-07-26/#1`、uniprot `2026_04/#2`。[演示脚本](../../../docs/演示脚本.md)

## 验证结果

删除两个演示集合后，`gpdb_demo` 有 3 个账户（`admin`、`alice`、`bob`）和 4 个导入批次，集合、成员及备注均为 0。

| 验收项 | 结果 |
| --- | --- |
| `npm run lint` | 通过，0 警告 |
| `npm run test -- --run` | 4 个文件，82/82 通过 |
| `npm run build` | TypeScript 通过，Vite 转换 100 个模块，生产 JS 为 85.70 kB gzip |
| `npm run e2e` | 真实 mini 库 5/5 通过。正式库 4 个通用用例全部通过，`E2E_MINI=0` 将 1 个 mini 固定私有集合用例标为跳过。浏览器另行验证了正式快照上的集合创建、比较、导出及删除 |
