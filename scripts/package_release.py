"""Package exactly the CSV files inventoried in the database, plus their checksums."""
import argparse
import csv
import hashlib
import re
import tarfile
from pathlib import Path
from common import ROOT, records


def main(dest):
    dest.mkdir(parents=True,exist_ok=True)
    archive=dest/"uk-public-spending-csv.tar.gz"
    with (ROOT/"tables.csv").open(newline="") as f: files=[r["file"] for r in csv.DictReader(f)]
    with tarfile.open(archive,"w:gz",compresslevel=2) as out:
        for file in ["tables.csv",*files]:
            info=out.gettarinfo(str(ROOT/file),arcname=file)
            info.uid=info.gid=info.mtime=0
            info.uname=info.gname=""
            info.mode=0o644
            with (ROOT/file).open("rb") as stream: out.addfile(info,stream)
    leads=dest/"investigation-leads.csv"
    rules={r["rule"]:r for r in records("investigation-rules.csv")}
    reviews={r["lead_id"]:r["document_check"] for r in records("contract-change-review.csv")}
    with leads.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["lead_id","screen","body","period_or_update","subject","reference","observed","comparison","units","evidence","second_source","location",
                    "possible_explanation","next_check","document_review"])
        for r in records("investigation-leads.csv.gz"):
            rule=rules[r["rule"]]
            cells=[r["lead_id"],rule["title"],r["body"],r["reported_period_or_update"],r["subject"],r["record_reference"],r["observed"],r["comparison"],r["units"],
                   r["primary_source"],r["secondary_source"],r["source_location"],rule["alternative_explanations"],rule["next_check"],reviews.get(r["lead_id"],"")]
            w.writerow(["'"+v if v.lstrip().startswith(("=","+","-","@")) and not re.fullmatch(r"[+-]?\d+(?:\.\d+)?",v) else v for v in cells])
    paths=[archive,dest/"uk-public-spending.sqlite.gz",leads]
    with (dest/"SHA256SUMS").open("w") as report:
        for p in sorted(paths):
            with p.open("rb") as stream: h=hashlib.file_digest(stream,"sha256").hexdigest()
            report.write(h+"  "+p.name+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    main(parser.parse_args().directory)
