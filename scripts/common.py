"""Read public sources and write deterministic, individually atomic UTF-8 tables."""
import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = Path(os.environ.get("UK_SPENDING_CACHE", ROOT / ".cache"))
GOV = "https://www.gov.uk"
csv.field_size_limit(64 * 1024 * 1024)


def fetch(url):
    """Cache public responses for a consistent build. Use a fresh cache to update."""
    CACHE.mkdir(exist_ok=True, parents=True)
    path = CACHE / hashlib.sha256(url.encode()).hexdigest()
    if path.exists():
        return path
    for attempt in range(5):
        try:
            req = Request(url, headers={"User-Agent": "UK-Public-Spending research/1.0"})
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
                temp = Path(tmp.name)
                try:
                    with urlopen(req, timeout=90) as response:
                        shutil.copyfileobj(response, tmp, length=1024 * 1024)
                    tmp.flush()
                    os.replace(temp, path)
                finally:
                    temp.unlink(missing_ok=True)
            break
        except (HTTPError, URLError, TimeoutError, ConnectionError) as exc:
            if attempt == 4 or isinstance(exc, HTTPError) and exc.code not in {408, 429, 500, 502, 503, 504}:
                raise
            retry = exc.headers.get("Retry-After", "") if isinstance(exc, HTTPError) else ""
            time.sleep(int(retry) if retry.isdigit() else 2 ** (attempt + 1))
    return path


def api(url):
    return json.loads(fetch(url).read_bytes())


def pinned():
    with (ROOT / "sources.csv").open(newline="") as file:
        return {r["source_id"]: r for r in csv.DictReader(file)}


def asset(source):
    path = fetch(source["download_url"])
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != source["sha256"]:
        raise ValueError(f"Publisher changed {source['source_id']}; review the file and update sources.csv")
    return path


def scalar(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value.strip() if isinstance(value, str) else value


@contextmanager
def table(name, header):
    """Replace a complete file only after the producer exits successfully."""
    dest = DATA / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with temp.open("wb") as raw:
            stream = gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) if name.endswith(".gz") else raw
            with io.TextIOWrapper(stream, encoding="utf-8", newline="") as text:
                writer = csv.writer(text, lineterminator="\n")
                writer.writerow(header)
                yield writer
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def records(name):
    path = DATA / name
    opener = gzip.open if name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def decode_csv(path):
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def key(value):
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold().replace("&", " and ")))
