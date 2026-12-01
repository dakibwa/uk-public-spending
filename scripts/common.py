"""Read public sources and write deterministic, individually atomic UTF-8 tables."""
import csv
import gzip
import hashlib
import io
import json
import os
import random
import re
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = Path(os.environ.get("UK_SPENDING_CACHE", ROOT / ".cache"))
GOV = "https://www.gov.uk"
csv.field_size_limit(64 * 1024 * 1024)

_HOST_LOCK = threading.Lock()
_HOST_NEXT = {}
_MIN_HOST_GAP = 0.15
_MAX_ATTEMPTS = 8


def _wait_for_host(host):
    with _HOST_LOCK:
        now = time.monotonic()
        target = max(now, _HOST_NEXT.get(host, 0.0))
        _HOST_NEXT[host] = target + _MIN_HOST_GAP
    wait = target - now
    if wait > 0:
        time.sleep(wait)


def _backoff_host(host, delay):
    until = time.monotonic() + delay
    with _HOST_LOCK:
        if until > _HOST_NEXT.get(host, 0.0):
            _HOST_NEXT[host] = until


def _retry_delay(exc, attempt):
    if isinstance(exc, HTTPError) and exc.headers:
        retry = (exc.headers.get("Retry-After") or "").strip()
        if retry.isdigit():
            return max(1.0, float(retry)) + random.uniform(0.25, 1.0)
        if retry:
            try:
                when = parsedate_to_datetime(retry)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                seconds = (when - datetime.now(timezone.utc)).total_seconds()
                if seconds > 0:
                    return seconds + random.uniform(0.25, 1.0)
            except (TypeError, ValueError):
                pass
    base = min(60.0, float(2 ** (attempt + 1)))
    return base + random.uniform(0.5, 2.0)


def fetch(url):
    """Cache public responses for a consistent build. Use a fresh cache to update."""
    CACHE.mkdir(exist_ok=True, parents=True)
    path = CACHE / hashlib.sha256(url.encode()).hexdigest()
    if path.exists():
        return path
    host = urlparse(url).netloc.lower()
    for attempt in range(_MAX_ATTEMPTS):
        if path.exists():
            return path
        _wait_for_host(host)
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
            retryable = not isinstance(exc, HTTPError) or exc.code in {408, 429, 500, 502, 503, 504}
            if attempt == _MAX_ATTEMPTS - 1 or not retryable:
                raise
            delay = _retry_delay(exc, attempt)
            if isinstance(exc, HTTPError) and exc.code in {429, 503}:
                _backoff_host(host, delay)
            else:
                time.sleep(delay)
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
