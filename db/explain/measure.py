"""Measure Q1 and Q3 execution plans on the demo or full analysis database."""

import csv
import hashlib
import json
import os
import re
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

HERE = Path(__file__).resolve().parent
QUERIES = HERE.parent / "queries"
PAIR = {"go_a": "GO:0006281", "go_b": "GO:0005634", "evidence_category": None}
CASES = {"q1": {"q": "SLX1", "match": "exact"}, "q3": PAIR, "q3_intersect": PAIR}
INDEXES = (
    "gene_alias_norm_idx",
    "gene_alias_norm_prefix_idx",
    "annotation_positive_go_protein_idx",
    "annotation_active_protein_idx",
    "gene_protein_protein_idx",
)


def statement(name):
    return (QUERIES / (name + ".sql")).read_text(encoding="utf-8")


def demo_queries(conn):
    def query(name, params):
        with conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(statement(name), params).fetchall()

    output = {}
    for term in ("BRCA1", "SLX1"):
        output["q1_" + term] = query("q1", {"q": term, "match": "exact"})
    for include_not in (False, True):
        rows = query(
            "q2",
            {
                "accession": "P38398",
                "aspect": None,
                "evidence_code": None,
                "evidence_category": None,
                "include_not": include_not,
            },
        )
        output[f"q2_include_not_{include_not}"] = {
            "count": len(rows),
            "example": rows[:1],
        }
    for name in ("q3", "q3_intersect"):
        rows = query(name, PAIR)
        output[name] = {
            "count": len(rows),
            "first_five": [r["accession"] for r in rows[:5]],
            "includes_BRCA1": any(r["accession"] == "P38398" for r in rows),
        }
    # Explicit temporary IDs keep the application's identity sequences intact.
    conn.execute("BEGIN")
    try:
        conn.execute("""INSERT INTO app.app_user(user_id,username,password_hash)
            VALUES(-901,'__a2_measure__','benchmark$temporary$00')""")
        conn.execute("""INSERT INTO app.gene_set(set_id,owner_id,name) VALUES
            (-901,-901,'demo set A'),(-902,-901,'demo set B')""")
        for number, symbols in ((-901, ["BRCA1", "BRCA2"]), (-902, ["BRCA2", "RAD51"])):
            conn.execute(
                """INSERT INTO app.gene_set_member(set_id,gene_id,input_identifier)
                SELECT %s,gene_id,symbol FROM ref.gene WHERE symbol=ANY(%s) AND is_active""",
                (number, symbols),
            )
        output["q4"] = query("q4", {"a": -901, "b": -902, "op": "intersection"})
    finally:
        conn.execute("ROLLBACK")
    output["q5"] = query("q5", {"group_by": "aspect", "set_id": None})
    batch = conn.execute(
        "SELECT max(batch_id) FROM etl.import_batch WHERE source='go_gaf' AND status='succeeded'"
    ).fetchone()[0]
    output["q6"] = query("q6", {"batch_id": batch, "issue_type": None})
    (HERE / "demo_queries.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def run(url):
    with psycopg.connect(url, autocommit=True, prepare_threshold=None) as conn:
        db, pg = conn.execute(
            "SELECT current_database(),current_setting('server_version')"
        ).fetchone()
        if db not in ("gpdb_demo", "gpdb_a2_analysis"):
            raise ValueError("Expected gpdb_demo or gpdb_a2_analysis")
        label = "demo" if db == "gpdb_demo" else "analysis"
        if label == "demo":
            demo_queries(conn)
        for table in (
            "gene",
            "gene_alias",
            "gene_protein",
            "protein",
            "annotation",
            "evidence_code",
        ):
            conn.execute(
                sql.SQL("VACUUM (ANALYZE) {}").format(sql.Identifier("ref", table))
            )
        stats = []
        hashes = {}
        for mode in ("without", "with"):
            raw = [f"database={db} postgres={pg} mode={mode}"]
            raw.append("target_indexes=" + ",".join(INDEXES))
            for setting in (
                "shared_buffers",
                "work_mem",
                "random_page_cost",
                "seq_page_cost",
                "max_parallel_workers_per_gather",
                "jit",
                "enable_seqscan",
                "enable_indexscan",
                "enable_bitmapscan",
            ):
                raw.append(
                    f"{setting}="
                    + conn.execute("SELECT current_setting(%s)", (setting,)).fetchone()[
                        0
                    ]
                )
            conn.execute("BEGIN")
            try:
                if mode == "without":
                    for index in INDEXES:
                        conn.execute(
                            sql.SQL("DROP INDEX {}").format(
                                sql.Identifier("ref", index)
                            )
                        )
                for name, params in CASES.items():
                    query = statement(name)
                    # One full execution warms this exact query and independently verifies result equality.
                    rows = conn.execute(query, params).fetchall()
                    result = hashlib.sha256(
                        json.dumps(
                            rows, ensure_ascii=False, sort_keys=True, default=str
                        ).encode()
                    ).hexdigest()
                    comparable = "q1" if name == "q1" else "q3"
                    if hashes.setdefault(comparable, result) != result:
                        raise ValueError(f"Different result for {db}, {name}, {mode}")
                    raw.append(
                        f"\n{name} parameters={json.dumps(params, sort_keys=True)} rows={len(rows)} result_sha256={result}"
                    )
                    for run_id in range(1, 4):
                        plan = [
                            line
                            for (line,) in conn.execute(
                                "EXPLAIN (ANALYZE, BUFFERS) " + query, params
                            )
                        ]
                        raw.extend([f"\n{name} run={run_id}", *plan])
                        buffers = next(
                            (line for line in plan if line.startswith("  Buffers:")), ""
                        )
                        shared = re.search(
                            r"shared ([^a-z]*(?:(?:hit|read|dirtied|written)=\d+\s*)+)",
                            buffers,
                        )
                        blocks = (
                            dict(re.findall(r"(\w+)=(\d+)", shared[1]))
                            if shared
                            else {}
                        )
                        elapsed = next(
                            line.split()[2]
                            for line in plan
                            if line.startswith("Execution Time:")
                        )
                        stats.append(
                            (
                                db,
                                mode,
                                name,
                                run_id,
                                len(rows),
                                elapsed,
                                blocks.get("hit", 0),
                                blocks.get("read", 0),
                                result,
                            )
                        )
            finally:
                conn.execute("ROLLBACK")
            (HERE / f"{label}_{mode}.txt").write_text(
                "\n".join(raw) + "\n", encoding="utf-8", newline="\n"
            )
        with (HERE / f"{label}_metrics.tsv").open(
            "w", encoding="utf-8", newline=""
        ) as output:
            writer = csv.writer(output, delimiter="\t", lineterminator="\n")
            writer.writerow(
                (
                    "database",
                    "indexes",
                    "query",
                    "run",
                    "rows",
                    "execution_ms",
                    "shared_hit",
                    "shared_read",
                    "result_sha256",
                )
            )
            writer.writerows(stats)
        print(
            f"{db}: {len(stats)} plans recorded; result sets matched; indexes restored"
        )


if __name__ == "__main__":
    run(os.environ["DATABASE_URL"])
