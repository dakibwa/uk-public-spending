"""Resolve the publisher's current bulk versions and refresh changed registers."""
import csv
import hashlib
import os
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from common import ROOT, fetch, pinned
from procurement import publish


def main():
    sources=pinned()
    changed=[]
    for sid,folder in [("procurement_fts","find-a-tender"),("procurement_cf","contracts-finder")]:
        s=sources[sid]
        location=s["publication_url"]+"/download?name=full.jsonl.gz"
        with urlopen(Request(location,method="HEAD"),timeout=60) as res: final=res.geturl()
        p=urlparse(final)
        if p.scheme!="https" or p.hostname not in {"fastly.data.open-contracting.org","data.open-contracting.org"} or not p.path.endswith("/full.jsonl.gz"):
            raise ValueError("Unrecognised registry download location")
        if final==s["download_url"]:continue
        with fetch(final).open("rb") as f: h=hashlib.file_digest(f,"sha256").hexdigest()
        s.update(download_url=final,sha256=h)
        changed.append((sid,folder))
    if changed:
        dest=ROOT/"sources.csv"
        tmp=dest.with_suffix(".csv.tmp")
        with tmp.open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,list(next(iter(sources.values()))),lineterminator="\n")
            w.writeheader()
            w.writerows(sources.values())
        os.replace(tmp,dest)
        for sid,folder in changed: publish(sid,folder)


if __name__=="__main__":
    main()
