# mini 固定测试数据

加载后有 11 个基因、12 个 reviewed 蛋白、5 个 GO 主术语和 19 条注释历史记录。10 个 DNA 修复基因之外加入 CDKN2A，用两个已核实的蛋白条目演示一对多。基因与蛋白的标识符来自 HGNC / UniProt。歧义别名、注释组合、示例引用、替代 GO ID、批次和账户是手工测试数据。科研引用请使用正式快照。[UniProt 的 CDKN2A 两条记录](https://rest.uniprot.org/uniprotkb/search?query=%28gene_exact%3ACDKN2A%29%20AND%20%28organism_id%3A9606%29%20AND%20%28reviewed%3Atrue%29&fields=accession%2Cgene_primary%2Cxref_hgnc&format=tsv)

| gene_id | symbol | stable_id | protein_id / accession |
| ---: | --- | --- | --- |
| 1 | BRCA1 | HGNC:1100 | 1 / P38398 |
| 2 | BRCA2 | HGNC:1101 | 2 / P51587 |
| 3 | RAD51 | HGNC:9817 | 3 / Q06609 |
| 4 | ATM | HGNC:795 | 4 / Q13315 |
| 5 | ATR | HGNC:882 | 5 / Q13535 |
| 6 | XRCC1 | HGNC:12828 | 6 / P18887 |
| 7 | MLH1 | HGNC:7127 | 7 / P40692 |
| 8 | MSH2 | HGNC:7325 | 8 / P43246 |
| 9 | PARP1 | HGNC:270 | 9 / P09874 |
| 10 | ERCC1 | HGNC:3433 | 10 / P07992 |
| 11 | CDKN2A | HGNC:1787 | 11 / P42771，12 / Q8N726 |

| 测试场景 | 固定输入与预期 |
| --- | --- |
| ① 歧义 | 精确搜 `DEMO_REPAIR` 返回 BRCA1 和 BRCA2。搜 `RNF53`、`672`、`ENSG00000012048`、`P38398` 都只返回 BRCA1。 |
| ② 一对多 / 多来源 | CDKN2A 有 P42771、Q8N726。CDKN2A–P42771 及 BRCA1–P38398 均有 `hgnc_xref`、`uniprot_gene_name` 两个来源。Q8N726 有零条注释。 |
| ③ NOT | 注释 6 是 P38398 对 GO:0003677 的 NOT，保留 form ID `UniProtKB:P38398-2`。19 是 Q13315 对 GO:0005634 的 NOT。 |
| ④ 双 GO 交集 | GO:0006281 × GO:0005634 命中 P38398、P51587、Q06609。限定 experimental 后命中前两个。GO:0006289、GO:0006298 的子术语注释不参与父术语匹配。 |
| ⑤ 同蛋白、同 GO、多证据 | P38398 / GO:0006281 有注释 1（IMP）和 5（IEA），摘要计两条注释、一个术语。 |
| ⑥ 增量与失效 | 注释 1 首见批次 4、最近见于 5。注释 3 首见和最近见于 4，在 5 失效。默认详情列出 P38398 的 2、1、5，含 NOT 时另有 6。 |
| ⑦ 批次 / 问题 | 批次 1 基因、2 UniProt、3 GO、4 旧 GAF、5 新 GAF 均 succeeded。6 是与 5 同版本的 failed 重试。批次 5 读取 21 = 新增 15 + 未变 3 + 重复 1 + 拒绝 1 + 未映射 1，另有失效 1。第 20 行 Q9ZZZ9 未映射、第 21 行 P38398 重复、第 22 行 GO:BAD 被拒。 |
| ⑧ 登录 | user_id 1 `alice`、2 `bob` 为 researcher，3 `admin` 为 maintainer。三个测试账户的密码均为 `password`，库内是各自独立加盐的 Werkzeug 哈希。 |
| ⑨ 集合 | alice 私有集合 1 = {BRCA1, BRCA2, RAD51}，2 = {BRCA2, RAD51, ATM}。交集 2、并集 4，A−B 为 BRCA1，B−A 为 ATM。bob 的公开集合 3 = {XRCC1, CDKN2A}。 |
| ⑩ 本地备注 | note_id 1 指 gene_id 1，2 指 protein_id 1，3 指 annotation_id 1，均由 admin 创建，初始 version=1。 |

注释 19 条中，18 条有效，16 条为有效正向注释。16 条按 aspect 分别为 P 9、C 5、F 2。完整参数和逐列预期见 [Q1–Q6 固定结果](../../queries/expected/)。
