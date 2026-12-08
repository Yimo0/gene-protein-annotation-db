import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import mkstemp

UNIPROT = "uniprot.tsv"
GAF = "goa_human.gaf.gz"
OBO = "go-basic.obo"
RAW_FILES = (UNIPROT, GAF, OBO)
RAW_MANIFEST = "raw_manifest.json"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def matches(path: Path, record: dict) -> bool:
    return (
        path.is_file()
        and path.stat().st_size == record["byte_count"]
        and sha256(path) == record["sha256"]
    )


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_go_versions(files):
    if GAF not in files or OBO not in files:
        return
    annotation_version = files[GAF]["gaf_header"].get("go-version", "")
    ontology_version = files[OBO]["source_version"]
    pattern = r"releases/(\d{4}-\d{2}-\d{2})"
    gaf_date = re.search(pattern, annotation_version)
    obo_date = re.search(pattern, ontology_version)
    if gaf_date and obo_date and gaf_date[1] != obo_date[1]:
        raise ValueError(
            f"GAF references {annotation_version}, but OBO declares {ontology_version}"
        )


def write_json(path: Path, value):
    fd, name = mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
