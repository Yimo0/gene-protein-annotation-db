# 人类 DNA 修复注释快照

[2026-12-08 快照](2026-12-08/)包含 **440 个 HGNC 基因、439 个 reviewed 蛋白和 40,667 条直接注释**。官方查询返回 439 个条目。其中两个条目各对应两个 HGNC 基因，一个条目缺少 HGNC 交叉引用。按小于 450 个基因时保留全部命中的规则，本次收录全部 439 个蛋白。[MANIFEST 与原始来源记录](2026-12-08/MANIFEST.json)

## 筛选规则

1. UniProt 查询为 (organism_id:9606) AND (reviewed:true) AND (go:0006281)，涵盖 DNA repair 及其子术语。基因按不同 HGNC ID 计，ID 与符号取自同一完整 HGNC 交叉引用。450 至 550 个基因时全部保留，少于 450 时也全部保留。蛋白缺少 HGNC 映射时仍可保留其 UniProt 及 GAF 记录。
2. 超过 550 个基因时取前 500 个。每个基因按 DNA 修复子树中的正向实验注释计分，同一 GO 主 ID、证据代码、第 6 列参考文献字段的组合计一次。实验代码含 EXP、IDA、IPI、IMP、IGI、IEP、HTP、HDA、HMP、HGI、HEP。按计数降序，同分按 HGNC ID 数字部分升序。保留这些基因对应的全部候选蛋白以及入选基因的映射。[GO 证据代码指南](https://geneontology.org/docs/guide-go-evidence-codes/)
3. 对入选蛋白保留三个 aspect 的全部 GAF 注释。第 1 列必须为 UniProtKB，第 13 列的首个 taxon 必须是 taxon:9606。用第 2 列匹配 accession，支持其数字 isoform 后缀。保留所有证据代码、NOT、重复行、扩展、产物形式及原始注释头。
4. GO 术语取第 5 列直接目标，以及第 8 和 16 列实际引用的 GO ID。先将 alt_id 解析为主 ID，再沿 is_a、part_of 收全祖先，输出这些术语间的全部同类直接边。GAF 保留原始 GO ID。祖先只进入本体表。

## 文件格式

TSV 采用 UTF-8、LF 和首行列名。带制表符、引号或换行的值按 TSV 引号规则编码，可用 Python csv.DictReader 配合 delimiter="\t"、newline="" 读取。布尔字段为 true/false，空字段表示源数据未提供。row_count 只计算数据记录。所有 gzip 均为固定行序，压缩头时间为零。

| 文件 | 列及顺序 | 排序与取值 |
| --- | --- | --- |
| uniprot_entries.tsv.gz | accession, entry_name, reviewed, taxon_id, gene_primary, gene_synonyms, protein_name, seq_length, entry_version, hgnc_ids, ncbi_gene_ids, ensembl_gene_ids | 按 accession 排序。主基因名与同义名保留 UniProt 原有分组。最后三个字段各自用竖线分隔去重、排序后的 ID。Ensembl 取完整交叉引用中的 ENSG 基因 ID，去掉版本后缀。 |
| goa_subset.gaf.gz | 1 DB，2 DB Object ID，3 Symbol，4 Relation（可含 NOT 前缀），5 GO ID，6 Reference，7 Evidence，8 With/From，9 Aspect，10 Object Name，11 Synonym，12 Object Type，13 Taxon，14 Date，15 Assigned By，16 Annotation Extension，17 Gene Product Form ID | 原始感叹号注释头在前，随后按 17 列字符串的顺序排序。With/From 原样保留竖线和逗号，extension 与 form ID 原样保留。 [GAF 2.2 规范](https://geneontology.org/docs/go-annotation-file-gaf-format-2.2/) |
| go_terms.tsv.gz | go_id, name, aspect, definition, is_obsolete, replaced_by, alt_ids | 按 GO 主 ID 排序。aspect 为 P/F/C，分别表示生物过程、分子功能、细胞组分。最后两个字段有多值时按竖线分隔。 |
| go_term_edges.tsv.gz | child, parent, rel_type | 按子术语、父术语、关系排序。is_a 有 7,303 条，part_of 有 638 条。 |
| gene_list.tsv | hgnc_id, symbol, accession | 一行对应一个已确认的 HGNC 基因与典型 accession 配对，按三列字符串排序。 |
| MANIFEST.json | snapshot_id, generator_version, raw_manifest, selection, quality, files, schema_version | files 为各数据文件记录 source、source_url、source_version、accessed_at、raw_file、raw_sha256、file_sha256、byte_count、row_count。raw_manifest 同时保留了决定选集的三份原始输入和 UniProt 响应头。 |

## 2026-12-08 验收

原始 GAF 共 910,476 行。依次排除非 UniProtKB 的 47,782 行和候选名单外的 822,027 行，保留 40,667 行。所有入选蛋白都有 GAF 记录。

| 核对项 | 实测 |
| --- | ---: |
| NOT 行 | 66 |
| IEA 行 / 全部入选行 | 5,465 / 40,667，约 13.4384% |
| 第 17 列有值 | 40,667 |
| 典型 accession / 数字 isoform / 加工产物 PRO_ ID | 39,920 / 740 / 7 |
| 第 16 列 extension 有值 | 2,298 |
| 第 5 列为过时术语 / 第 8 或 16 列引用过时术语 | 0 / 1 |
| 第 5 列直接 GO 术语 / 加上其祖先 / 再加上下文术语及其祖先 | 2,539 / 4,651 / 4,747 |
| 缺少 HGNC 交叉引用的蛋白 | 1（A8MVJ9） |

唯一的过时术语引用出现在第 16 列，其 GO:0071572 在该版 OBO 中没有 replaced_by。术语标志、原始扩展和所在 GAF 行均可复查。

两次执行 python -m etl subset 的 SHA-256 如下。在空输出目录使用同一份 raw 再建一次，六个文件也逐字节相同。快照目录合计 **774,725 字节**。

| 文件 | 数据行 | 字节 | 第一次 SHA-256 | 第二次 SHA-256 |
| --- | ---: | ---: | --- | --- |
| uniprot_entries.tsv.gz | 439 | 31,836 | 977e601d2e544b436b7fec614ea9c5e25182b55a24d3bf0970f5c767ed199a6b | 977e601d2e544b436b7fec614ea9c5e25182b55a24d3bf0970f5c767ed199a6b |
| goa_subset.gaf.gz | 40,667 | 464,530 | d3a5665355223df221be4c9ebaff525892e7e701c9b776fe270b35c33d85814f | d3a5665355223df221be4c9ebaff525892e7e701c9b776fe270b35c33d85814f |
| go_terms.tsv.gz | 4,747 | 220,027 | 03d8e95fffd4c42ed47cdd81b55ba9039af2b3cfe12ccf84b3ff1f92d0cd4f78 | 03d8e95fffd4c42ed47cdd81b55ba9039af2b3cfe12ccf84b3ff1f92d0cd4f78 |
| go_term_edges.tsv.gz | 7,941 | 38,898 | 5ed46eea005e4f47afa0d980d13ef4b922bc0ec14c74d5900334f3c82d77d512 | 5ed46eea005e4f47afa0d980d13ef4b922bc0ec14c74d5900334f3c82d77d512 |
| gene_list.tsv | 440 | 10,385 | 87d0c92fbe5e672de77cc6a49113544c5671de9f5603f8ce8ba0e3e0f49c69ab | 87d0c92fbe5e672de77cc6a49113544c5671de9f5603f8ce8ba0e3e0f49c69ab |
| MANIFEST.json | 1 份清单 | 9,049 | 6226a80b05ff4c1cd1f60efceed1287e21f891e3da8d9ff75ad73f759e5a96ef | 6226a80b05ff4c1cd1f60efceed1287e21f891e3da8d9ff75ad73f759e5a96ef |

## 数据来源与许可

- 蛋白与基因映射来自 **The UniProt Consortium，UniProtKB/Swiss-Prot 2026_04**，2026-11-04 发布，按 CC BY 4.0 提供。本项目选取人类 DNA 修复子集、整理字段并规范化交叉引用。[UniProt 许可](https://www.uniprot.org/help/license) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- 注释与本体来自 **Gene Ontology Consortium 和注释提供者 UniProt**，使用 GO 2026-08-05 发布归档，DOI 10.5281/zenodo.21844811，按 CC BY 4.0 提供。人类 GAF 于 2026-07-28 生成，本体内部版本为 releases/2026-07-26。本项目筛选注释、提取术语与边并重新排序。[日期归档 GAF](https://release.geneontology.org/2026-08-05/annotations/gaf/HUMAN-uniprot.gaf.gz) · [日期归档 OBO](https://release.geneontology.org/2026-08-05/ontology/go-basic.obo) · [版本 DOI](https://doi.org/10.5281/zenodo.21844811) · [GO 引用与许可](https://geneontology.org/docs/go-citation-policy/)
