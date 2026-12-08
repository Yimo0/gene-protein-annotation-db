"""Fetch official data once, checkpointing each verified download in the raw manifest."""

import gzip
import hashlib
import os
import time
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

import requests

from . import __version__
from .manifest import (
    GAF,
    OBO,
    RAW_FILES,
    RAW_MANIFEST,
    UNIPROT,
    check_go_versions,
    matches,
    read_json,
    write_json,
)
from .parsers.uniprot_tsv import FIELDS, QUERY

STREAM_URL = "https://rest.uniprot.org/uniprotkb/stream?" + urlencode(
    {"query": QUERY, "format": "tsv", "fields": ",".join(FIELDS)}
)
COUNT_URL = "https://rest.uniprot.org/uniprotkb/search?" + urlencode(
    {"query": QUERY, "format": "list", "size": 0}
)
UNIPROT_HEADERS = ("X-UniProt-Release", "X-UniProt-Release-Date", "X-Total-Results")
CURRENT = "https://current.geneontology.org"
ARCHIVE = "https://release.geneontology.org"
RELEASE_POINTER = f"{CURRENT}/metadata/date.txt"
RETRY_CODES = {408, 429, 500, 502, 503, 504}


@contextmanager
def fetch_lock(raw: Path):
    # A process exit releases the OS lock, including after an interrupted transfer.
    with (raw / ".fetch.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"Another fetch is using {raw}") from exc
        yield


def request(session, url, consume):
    """Retry connection or payload failures, including errors during streamed reads."""
    for attempt in range(3):
        try:
            with session.get(url, stream=True, timeout=(12, 65)) as response:
                response.raise_for_status()
                return consume(response)
        except requests.RequestException as exc:
            if attempt == 2 or (
                exc.response is not None and exc.response.status_code not in RETRY_CODES
            ):
                raise
            time.sleep(2**attempt)


def download_to(session, url, path: Path):
    def consume(response):
        digest = hashlib.sha256()
        size = 0
        with path.open("wb") as output:
            for chunk in response.iter_content(256 * 1024):
                output.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        length = response.headers.get("Content-Length")
        if (
            length
            and not response.headers.get("Content-Encoding")
            and size != int(length)
        ):
            raise requests.ConnectionError(
                f"Incomplete download from {url}: {size}/{length}"
            )
        return {
            "source_url": url,
            "resolved_url": response.url,
            "accessed_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "sha256": digest.hexdigest(),
            "byte_count": size,
        }, response.headers

    return request(session, url, consume)


def go_path(name, release):
    if name == OBO:
        return "ontology/go-basic.obo"
    # GO moved its species files in the June 2026 release. The old current URL can be stale.
    if release is None or release >= "2026-06-19":
        return "annotations/gaf/HUMAN-uniprot.gaf.gz"
    return "annotations/goa_human.gaf.gz"


def latest_release(session):
    text = request(
        session, RELEASE_POINTER, lambda r: r.content.decode("ascii").strip()
    )
    if date.fromisoformat(text).isoformat() != text:
        raise ValueError(f"Invalid GO release date: {text!r}")
    return text


def file_metadata(name, path, headers, release):
    if name == UNIPROT:
        with path.open(encoding="utf-8") as stream:
            if stream.readline().rstrip("\r\n").split("\t") != list(FIELDS.values()):
                raise ValueError("UniProt TSV header differs from the requested fields")
            rows = sum(1 for _ in stream)
        http_headers = {key: headers.get(key) for key in UNIPROT_HEADERS}
        total = http_headers["X-Total-Results"]
        if (
            not rows
            or not http_headers["X-UniProt-Release"]
            or (total is not None and int(total) != rows)
        ):
            raise ValueError(
                f"Incomplete UniProt TSV: {rows} rows, headers {http_headers}"
            )
        return {
            "source": "uniprot",
            "source_version": http_headers["X-UniProt-Release"],
            "response_headers": http_headers,
            "tsv_row_count": rows,
        }
    if name == GAF:
        info = {}
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                if not line.startswith("!"):
                    break
                key, _, value = line[1:].partition(":")
                if key in {
                    "gaf-version",
                    "date-generated",
                    "go-version",
                    "generated-by",
                }:
                    info[key] = value.strip()
            if info.get("gaf-version") != "2.2":
                raise ValueError(f"Expected a GAF 2.2 header: {info}")
            while stream.read(1024 * 1024):
                pass  # Check gzip trailer/CRC before the artifact is marked complete.
        version = release or info.get("date-generated") or info.get("go-version")
        if not version:
            raise ValueError("GAF release information is missing")
        return {"source": "go_gaf", "source_version": version, "gaf_header": info}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.startswith("data-version: "):
                return {
                    "source": "go_ontology",
                    "source_version": line.split(":", 1)[1].strip(),
                }
            if line.startswith("["):
                break
    raise ValueError("GO Basic OBO has no data-version header")


def verify_uniprot_total(session, record):
    # The stream endpoint can omit X-Total-Results. size=0 returns only the search metadata.
    if (
        record["response_headers"]["X-Total-Results"] is not None
        or "result_count_check" in record
    ):
        return False
    headers = request(
        session,
        COUNT_URL,
        lambda r: {key: r.headers.get(key) for key in UNIPROT_HEADERS},
    )
    if headers["X-UniProt-Release"] != record["source_version"] or headers[
        "X-Total-Results"
    ] != str(record["tsv_row_count"]):
        raise ValueError(
            f"UniProt search and stream disagree: {headers}, TSV rows={record['tsv_row_count']}"
        )
    record["result_count_check"] = {
        "source_url": COUNT_URL,
        "response_headers": headers,
        "accessed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return True


def acquire(session, name, temp, manifest):
    if name == UNIPROT:
        return download_to(session, STREAM_URL, temp), {}
    release = manifest["go_release"]
    relative = go_path(name, release)
    archive_url = f"{ARCHIVE}/{release}/{relative}"
    current_url = f"{CURRENT}/{relative}"
    current_release = None
    if release:
        try:
            return download_to(session, archive_url, temp), {
                "go_location": "dated_archive"
            }
        except requests.RequestException as exc:
            reason = f"{archive_url} unavailable: {exc}"
            # Avoid assigning a previous release date to a newer current file.
            try:
                current_release = latest_release(session)
            except (requests.RequestException, ValueError) as lookup_error:
                reason += f"; current release metadata unavailable: {lookup_error}"
            if current_release and current_release != release:
                raise ValueError(
                    f"Current GO release no longer matches {release}; use a new --data-dir"
                ) from exc
    else:
        reason = manifest["go_release_lookup_error"]
    try:
        result = download_to(session, current_url, temp)
    except requests.HTTPError as exc:
        if release or name != GAF or exc.response.status_code not in (404, 410):
            raise
        reason += f"; {current_url} unavailable: {exc}"
        result = download_to(session, f"{CURRENT}/annotations/goa_human.gaf.gz", temp)
    return result, {
        "go_location": "current",
        "fallback_reason": reason,
        "current_release": current_release,
    }


def fetch(raw: Path):
    raw.mkdir(parents=True, exist_ok=True)
    manifest_path = raw / RAW_MANIFEST
    with fetch_lock(raw), requests.Session() as session:
        session.headers.update(
            {"User-Agent": "gpdb-course-project/0.1", "Accept-Encoding": "identity"}
        )
        if manifest_path.exists():
            manifest = read_json(manifest_path)
            if manifest["uniprot_query"] != QUERY or manifest["uniprot_fields"] != list(
                FIELDS
            ):
                raise ValueError("Cached UniProt request differs; use a new --data-dir")
        else:
            manifest = {
                "schema_version": 1,
                "generator_version": __version__,
                "uniprot_query": QUERY,
                "uniprot_fields": list(FIELDS),
                "go_release_pointer": RELEASE_POINTER,
                "files": {},
            }
        for name in RAW_FILES:
            previous = manifest["files"].get(name)
            if previous and matches(raw / name, previous):
                if name == UNIPROT and verify_uniprot_total(session, previous):
                    write_json(manifest_path, manifest)
                print(f"cached {name}  {previous['sha256']}", flush=True)
                continue
            if name != UNIPROT and "go_release" not in manifest:
                try:
                    manifest["go_release"] = latest_release(session)
                except (requests.RequestException, ValueError) as exc:
                    manifest.update(
                        go_release=None,
                        go_release_lookup_error=f"{RELEASE_POINTER}: {exc}",
                    )
            with NamedTemporaryFile(
                dir=raw, prefix=name + ".", suffix=".part", delete=False
            ) as dest:
                temp = Path(dest.name)
            try:
                (record, headers), location = acquire(session, name, temp, manifest)
                if previous and previous["sha256"] != record["sha256"]:
                    raise ValueError(
                        f"Recovered {name} differs from pinned raw SHA-256; use a new --data-dir"
                    )
                release = location.get("current_release", manifest.get("go_release"))
                record.update(file_metadata(name, temp, headers, release))
                record.update(location)
                check_go_versions({**manifest["files"], name: record})
                temp.replace(raw / name)
                manifest["files"][name] = record
                write_json(manifest_path, manifest)
                if name == UNIPROT and verify_uniprot_total(session, record):
                    write_json(manifest_path, manifest)
                print(
                    f"fetched {name}  {record['byte_count']} bytes  {record['sha256']}",
                    flush=True,
                )
            finally:
                temp.unlink(missing_ok=True)
        check_go_versions(manifest["files"])
