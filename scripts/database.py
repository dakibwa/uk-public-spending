"""Build a queryable SQLite database and a checksum inventory from the distributed CSVs."""
import argparse
import csv
import gzip
import hashlib
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from common import DATA, ROOT


def sql_name(s):
    return re.sub("[^a-z0-9]+","_",s.casefold()).strip("_")


def quoted(s):
    return '"' + s.replace('"','""') + '"'


def columns(headers):
    used=set()
    for h in headers:
        base=sql_name(h) or "column"
        name=base
        i=1
        while name in used:
            i+=1
            name=f"{base}_{i}"
        used.add(name)
        yield name


def affinity(name):
    fixed={"amount","estimated_amount","final_amount","value","number_of_tenderers","amount_awarded","fy_value","headcount","fte","pdf_pages",
           "year","survey_year","source_row","pdf_page","layout_line","months","share_of_baseline_pct","row_count","rows_extracted","multiple_of_median"}
    return "NUMERIC" if name in fixed or re.search(r"_gbp(?:_|$)|_(?:fte|headcount|count|records)$",name) else "TEXT"


def digest(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()


def build(target):
    paths=[ROOT/"sources.csv",*sorted(p for p in DATA.rglob("*") if p.name.endswith((".csv",".csv.gz")))]
    inventory=[]
    db=sqlite3.connect(target)
    try:
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA cache_size=-131072")
        db.execute("CREATE TABLE release_columns (table_name TEXT, position INTEGER, sql_column TEXT, published_column TEXT, PRIMARY KEY(table_name,position))")
        db.execute("CREATE TABLE release_tables (table_name TEXT PRIMARY KEY, file TEXT, records INTEGER, columns INTEGER, sha256 TEXT)")
        for p in paths:
            relative=p.relative_to(ROOT).as_posix()
            name=sql_name(relative.removeprefix("data/").split(".csv")[0])
            with (gzip.open if p.suffix==".gz" else open)(p,"rt",encoding="utf-8-sig",newline="") as f:
                reader=csv.reader(f)
                headers=next(reader)
                names=list(columns(headers))
                definitions=", ".join(quoted(k)+" "+affinity(k) for k in names)
                db.execute("CREATE TABLE "+quoted(name)+" ("+definitions+")")
                db.executemany("INSERT INTO release_columns VALUES (?,?,?,?)",[(name,i,k,h) for i,(k,h) in enumerate(zip(names,headers),1)])
                before=db.total_changes
                db.executemany("INSERT INTO "+quoted(name)+" VALUES ("+",".join("?" for _ in names)+")",
                               ([v if v!="" else None for v in row] for row in reader))
                count=db.total_changes-before
            for k in ["ocid","financial_year","organisation_key","govuk_slug"]:
                if k in names:
                    db.execute("CREATE INDEX "+quoted(name+"__"+k)+" ON "+quoted(name)+"("+quoted(k)+")")
            item=(name,relative,count,len(names),digest(p))
            db.execute("INSERT INTO release_tables VALUES (?,?,?,?,?)",item)
            inventory.append(item)
            db.commit()
            print(name,count,flush=True)
        db.execute("""CREATE VIEW english_council_items AS SELECT a.year_ending,a.ons_code,a.lgf_code,a.authority,a.submission_status,
            j.key AS item,j.value AS value_as_published,d.description,d.data_type FROM english_council_outturn a,
            json_each(a.values_json) j LEFT JOIN english_council_outturn_dictionary d ON d.item=j.key""")
        db.execute("CREATE INDEX council_item ON english_council_outturn_dictionary(item)")
        db.execute("CREATE INDEX payment_file_link ON payment_files(file_url)")
        checks=db.execute("PRAGMA quick_check").fetchall()
        if checks!=[("ok",)]: raise ValueError(checks)
        db.commit()
    finally:
        db.close()
    return inventory


def atomic_file(dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f: return Path(f.name)


def main(target,compress):
    temp=atomic_file(target)
    try:
        inventory=build(temp)
        os.replace(temp,target)
    finally:
        temp.unlink(missing_ok=True)
    dest=ROOT/"tables.csv"
    tmp=atomic_file(dest)
    try:
        with tmp.open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f,lineterminator="\n")
            w.writerow(["table_name","file","records","columns","sha256"])
            w.writerows(inventory)
        os.replace(tmp,dest)
    finally:
        tmp.unlink(missing_ok=True)
    if compress:
        archive=Path(str(target)+".gz")
        tmp=atomic_file(archive)
        try:
            with target.open("rb") as src, tmp.open("wb") as f, gzip.GzipFile(filename="",fileobj=f,mode="wb",compresslevel=5,mtime=0) as out:
                shutil.copyfileobj(src,out,2**20)
            os.replace(tmp,archive)
        finally:
            tmp.unlink(missing_ok=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=ROOT/"uk-public-spending.sqlite")
    parser.add_argument("--gzip",action="store_true")
    args=parser.parse_args()
    main(args.output,args.gzip)
