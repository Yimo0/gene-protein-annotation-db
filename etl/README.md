# 数据导入命令

在仓库根目录使用 Python 3.12。fetch 和 subset 生成可复现的日期快照。load 将指定的快照导入 PostgreSQL 16，report 查询批次及问题，rollback 按批次恢复。

~~~sh
python -m pip install -r etl/requirements.txt
python -m etl fetch
python -m etl subset
pytest etl/tests
~~~

课程 gpdb 环境包含 requests、psycopg 3 和 pytest。默认数据目录是仓库内的 data/，快照 ID 默认是 2026-12-08。数据库命令与集成测试从环境变量 DATABASE_URL 读取连接信息。测试在同一实例上创建 gpdb_a2_test，结束后删除该测试库。[快照说明与两次重建的 SHA-256](../data/snapshot/README.md)

## 导入、报告与回滚

~~~sh
python -m etl load --snapshot data/snapshot/2026-12-08 --migrate
python -m etl load --snapshot data/snapshot/2026-12-08
python -m etl report --batch 3
python -m etl report --batch 3 --issues unmapped --format tsv
python -m etl rollback --batch 3
~~~

其中批次号是新建演示库的示例，以本机 load 返回的 ID 为准。新库可用 --migrate 调用仓库的迁移器。每次导入都会检查所需的数据库迁移，并先比对五个文件的 SHA-256。某份文件损坏时，数据库记录该来源的 failed 批次，之前的公开投影保持完整。

按 go_ontology → uniprot → go_gaf → gene_list 执行。数据库会话锁串行化导入与回滚。每批先独立提交 running，随后在一个事务中 COPY 原始行至 etl.stg_*，验证输入、解析标识、更新当前投影、记录问题并结算。导入主事务出错后以另一事务写 failed 和 error_message。进程意外断开时，下次取得排他导入锁的 load 会将遗留的 running 尝试标记失败。

| 来源 | 计数单位与版本行为 |
| --- | --- |
| go_ontology | 术语和边各算一个输入，alt_id 随术语写入。主摘要取术语文件，两个文件都逐一校验。旧版消失的边移出当前图，旧术语若被历史注释引用则保留字典行。 |
| uniprot | 一个蛋白算一行，派生的基因、别名和映射单独存表。gene_list 的摘要也登记在本批，作为多基因条目 HGNC ID/符号配对的证据。缺少 HGNC 的有效蛋白仍入库。 |
| go_gaf | 一个 GAF 输入行算一行。第 2 列典型 accession 优先，未知 accession 在第 17 列具有可解析的 UniProtKB 产物 ID 时可回到典型蛋白，余下记 unmapped。GO alt_id 解析到当前主术语，第 5 列为过时术语的行记 rejected。哈希输入是原始 17 列的 UTF-8 文本，列间单个制表符，保留空尾列并移除行结束符。新版本缺失的注释失效，后来重新出现会取得新的有效期。 |
| gene_list | 逐行核对 HGNC ID、符号及 accession 的实际 hgnc_xref 映射，核对通过算 unchanged，映射不存在算 unmapped。 |

已有自然键的有效输入计入 unchanged，其当前元数据可由新发布更新。相同来源和版本再次导入时验证全部输入摘要后跳过；加 --force 会登记新的审计批次。成功后，旧成功批次由新批次暂时代替。回滚 force 会恢复旧批次的成功状态、数据和最近确认的批次 ID。所有成功批次满足 n_read = n_inserted + n_unchanged + n_duplicate + n_rejected + n_unmapped，n_retired 单独计数。表格报告同时显示摘要和问题，TSV 默认导出一行批次摘要，带 --issues 时导出所选问题的行号、来源 ID、类型和原因。

rollback 在一个事务中逆向恢复该批。存在更新的同来源成功批次时，先回滚后者；回退本体或蛋白前，先回滚依赖它们的更新 GAF 批次。新基因、蛋白和注释逻辑失效，历史实体 ID 可供备注和集合引用。已回滚批次再执行会返回非零退出码。

### 迁移 007 的审计表

| 表 | 列与用途 |
| --- | --- |
| etl.batch_file | batch_id bigint FK、file_name text、sha256 text、row_count bigint。前两列构成主键，摘要为 64 位小写十六进制，行数非负。每个输入文件与辅助映射文件单独登记，import_batch 的 file_name 和 sha256 对应主输入。 |
| etl.batch_undo | batch_id bigint PK/FK、before_state jsonb、supersedes_batch_id bigint 可空 FK、rolled_back_at timestamptz 可空。before_state 保存该来源受管理的目录投影或注释行的前一次映射与确认批次，supersedes_batch_id 指向 force 代替的成功批次。回滚完成后写入 rolled_back_at。 |

两个表与公开数据在同一主事务提交。还原 GO 名称、别名、边和蛋白元数据时保留原有 ID。演示库实际批次、Q1–Q6 结果和分析库测量详见[索引分析与导入验收](../docs/索引分析.md)。

## 获取与复现

1. **fetch** 把 uniprot.tsv、goa_human.gaf.gz 和 go-basic.obo 存入 data/raw/。每成功获取一个文件就更新 raw_manifest.json。清单记录请求 URL、最终 URL、UTC 访问时间、版本、原始字节数和 SHA-256。再次运行会校验长度和 SHA-256，复用合格文件。损坏文件重新获取后必须匹配原校验和。
2. UniProt 使用 stream 的 TSV 输出。HGNC 和 Ensembl 请求完整交叉引用，分别取得 HGNC ID 与符号的配对、Ensembl 基因 ID。stream 缺少 X-Total-Results 时保留该响应头的空值，再用同一查询的 search 接口请求 size=0。程序核对 release、总数与 TSV 实际行数。三项原始响应头及补充查询分别记在 response_headers、result_count_check。[UniProt 字段配置](https://rest.uniprot.org/configure/uniprotkb/result-fields)
3. GO 从官方 metadata/date.txt 取得当前发布日，优先取该日期归档中的两份文件。2026-06-19 起人类文件改名为 annotations/gaf/HUMAN-uniprot.gaf.gz，早期归档使用 annotations/goa_human.gaf.gz。本地统一保留 goa_human.gaf.gz。归档不可用时尝试 current，并逐文件记录 URL、回退原因和可核实的版本。GAF 标出的本体日期与 OBO 声明的日期必须兼容。[当前发布标记](https://current.geneontology.org/metadata/date.txt) · [GO 官方命名说明](https://geneontology.org/docs/faq/)
4. **subset** 只读取 data/raw/ 与原始清单。每次都重新核验三份原始文件，在临时目录生成全部产物，再发布到 data/snapshot/日期/。相同 ID 下的已登记数据受原始与输出校验和保护。gzip 固定 mtime=0、空文件名、压缩级别 9，文本固定 UTF-8 和 LF，按稳定键排序。

请求使用 gpdb-course-project/0.1。连接与读取超时分别为 12 秒和 65 秒，可重试的连接、读取和 HTTP 错误最多尝试三次。data/raw/ 由 Git 忽略。相同原始字节与原始清单可逐字节重建仓库中的快照。UniProt stream 随发布更新，获取新版本时可指定另一数据目录和日期。

~~~sh
python -m etl fetch --data-dir data/raw/next-release
python -m etl subset --data-dir data/raw/next-release --snapshot-id 2026-12-09
~~~

## Loader 字段约定

TSV 使用首行列名，可用 csv.DictReader 按制表符读取。GAF 从第一个非感叹号行开始读，其 17 列、尾部空列与原文相同。所有文件的列顺序、列表分隔符和筛选规则见[快照字段说明](../data/snapshot/README.md)。

| 文件 | 来源标识 | 数据库字段映射 |
| --- | --- | --- |
| gene_list.tsv | gene_list | hgnc_id → ref.gene.stable_id，id_namespace 取 HGNC。symbol 是 HGNC 交叉引用自带的符号。accession 与该基因构成 ref.gene_protein 映射，mapping_source 取 hgnc_xref。基因数按不同 hgnc_id 计。 |
| uniprot_entries.tsv.gz | uniprot | accession、entry_name、reviewed、protein_name、seq_length、entry_version → ref.protein 同名列。taxon_id 经 ref.species 解析 species_id。gene_primary、gene_synonyms、hgnc_ids、ncbi_gene_ids、ensembl_gene_ids 提供名称与别名候选。快照未提供基因全名。 |
| go_terms.tsv.gz | go_ontology | go_id、name、aspect、definition、is_obsolete、replaced_by → ref.go_term，source_version → ontology_version。alt_ids 拆分后写 ref.go_term_alt_id(alt_id, go_id)。 |
| go_term_edges.tsv.gz | go_ontology | child → child_go_id，parent → parent_go_id，rel_type 同名。与术语共享本体批次和版本，先载术语再载边。 |
| goa_subset.gaf.gz | go_gaf | 第 2 列匹配 protein，第 4 列拆成 relation 与 is_not，第 5 列解析 GO 主 ID。第 6/7/8 列分别对应 reference、evidence_code、with_from，第 13 列首个 taxon 为 9606，第 14 列 YYYYMMDD 对应 annotation_date，第 15/16/17 列分别对应 assigned_by、extension、isoform_form_id。 |

同一 accession 可对应多个 HGNC 基因。gene_list.tsv 保留来源给出的确切配对。UniProt 的 NCBI Gene 与 Ensembl ID 列是条目级集合，多基因条目只使用可确认归属的名称和映射。A8MVJ9 的 HGNC 交叉引用为空，该蛋白及其注释已入库，基因映射数为零。Q8N1H7 的 HGNC 符号 C14orf39 与 UniProt 主名 SIX6OS1 均可检索。

导入器保留 GAF 的 NOT 行，将 `is_not` 置为 true。第 2 列若带数字 isoform 后缀，仅在连接典型 accession 时移除后缀。第 17 列按原文保留，可含典型 accession、isoform 或加工产物 ID。with_from 中竖线分隔备选组，逗号连接同组的 ID。导入器按行去重并记录批次计数。MANIFEST 的 row_count 统计全部输入行，包括重复记录和 NOT 行。
