# 基因_蛋白质功能注释数据库

[![CI](https://github.com/Yimo0/gene-protein-annotation-db/actions/workflows/ci.yml/badge.svg)](https://github.com/Yimo0/gene-protein-annotation-db/actions/workflows/ci.yml)

数据库课程项目（BIO3514 课程项目 P01，小组成员：陈积酋、杨天逸）

开题报告：[docs/开题报告.pdf](docs/开题报告.pdf)（2026-10-25）

## 目标

构建 Web 数据库应用：研究者从基因符号、稳定 ID 或蛋白质 accession 出发，查看蛋白质、GO 注释及证据，并建立、比较候选基因集合。

- 范围：功能主题为 **DNA 修复**（GO:0006281 及子术语，人类 Swiss-Prot reviewed）：UniProt 2026_04 共 439 个蛋白、440 个 HGNC 基因、40,667 条 GO 注释（含 IEA；NOT 注释保留但默认不显示）。GO 祖先传播本期不做。
- 数据源：UniProt、GO 注释公开子集；记录来源、访问日期、版本、校验和，交付可重建的小型快照。
- 角色：研究者（检索、管理自己的集合）；维护者（导入数据、查看导入报告、维护本地备注）。

## 核心流程

- F1 检索：别名/ID → 候选列表 → 基因—蛋白—证据详情
- F2 集合：创建 → 批量加成员 → 与另一集合比较 → 导出
- F3 导入：解析、映射、校验、去重 → 批次报告与未映射清单

## 技术方案（开题约定）

| 层 | 选型 |
| --- | --- |
| 数据库 | PostgreSQL（主外键、唯一、CHECK 约束；3NF 分析；EXPLAIN 索引分析；≥2 个派生视图） |
| 后端 | Python、Flask + Flask-RESTful，psycopg 参数化查询，OpenAPI 约定，≥8 个 API（`/api/v1/`） |
| 前端 | React + Vite，仅经 `/api/v1/` 访问后端 |
| 部署 | Nginx + Gunicorn + PostgreSQL，Docker Compose |

## 快速开始

### 方式一：Docker Compose（一键演示）

```bash
cp .env.example .env          # 修改 JWT_SECRET_KEY 与 POSTGRES_PASSWORD
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
# 一次性服务 migrate 会建表并导入 data/snapshot/2026-12-08；完成后访问 http://localhost:8080
docker compose --env-file .env -f deploy/docker-compose.yml exec backend flask --app wsgi create-user --username admin --role maintainer
```

> 开发机没有安装 Docker；该流程由 GitHub Actions 的 `compose-smoke` job 在每次推送时自动构建并验证。

### 方式二：本机开发（conda + PostgreSQL 16）

```bash
conda activate gpdb                                   # Python 3.12 + PostgreSQL 16
export DATABASE_URL=postgresql://postgres@localhost:55432/gpdb_demo
export JWT_SECRET_KEY=<随机字符串>
python -m etl load --snapshot data/snapshot/2026-12-08 --migrate   # 建表并导入快照（幂等）
(cd backend && flask --app wsgi run -p 5000)          # 后端
(cd frontend && npm ci && VITE_USE_MOCKS=false npm run dev)        # 前端 http://localhost:5173
```

本机演示库 `gpdb_demo` 已建好演示账户 `admin`（维护者）、`alice`、`bob`（研究者），密码均为 `password`，**仅限本机演示**。详见 [docs/开发环境.md](docs/开发环境.md)、[frontend/README.md](frontend/README.md)。

### 测试

```bash
DATABASE_URL=postgresql://postgres@localhost:55432/postgres python -m pytest db/tests etl/tests backend/tests
(cd frontend && npm run lint && npm run test -- --run && npm run build)
```

## 文档

| 文档 | 内容 |
| --- | --- |
| [项目报告](docs/项目报告.md) | 课程项目报告：背景、概念与逻辑设计、范式分析、架构、部署与演示、成员贡献、参考资料 |
| [数据字典](docs/数据字典.md) / [规范化分析](docs/规范化分析.md) | 全部表、列、约束；annotation、gene_protein 的函数依赖与 3NF |
| [索引分析](docs/索引分析.md) | 别名检索、双 GO 查询的 EXPLAIN (ANALYZE, BUFFERS) 前后对比（原始计划在 `db/explain/`） |
| [一致性核对](docs/一致性核对.md) / [页面联调报告](frontend/docs/e2e/formal-snapshot.md) | Q1–Q6 的 SQL ↔ API ↔ 页面结果核对，含截图 |
| [演示脚本](docs/演示脚本.md) | 约 10 分钟演示流程，含真实输入与期望数字（输入在 `docs/demo/`） |
| [API 契约](docs/api/openapi.yaml) | OpenAPI 3.1，27 个操作，前缀 `/api/v1/` |
| [db/README](db/README.md) / [etl/README](etl/README.md) / [data/snapshot/README](data/snapshot/README.md) | 迁移与迷你数据集、导入器命令、快照格式与来源 |

## 数据来源与许可

- UniProtKB（release 2026_04），[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，© UniProt Consortium。
- Gene Ontology 与 GO 注释（2026-08-05 归档版），[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，© Gene Ontology Consortium。
- 快照中每个文件的来源 URL、访问日期、版本和 SHA-256 记录在 `data/snapshot/2026-12-08/MANIFEST.json`。

## 分工

| 成员 | 主要任务 | 交叉任务 |
| --- | --- | --- |
| 陈积酋 | 数据库建模与约束、数据字典、导入、查询与索引分析 | 与杨天逸联调 API 查询 |
| 杨天逸 | Flask API 与权限、React 页面、Nginx/Docker 部署、测试 | 与陈积酋核对查询结果与前端筛选一致性 |
