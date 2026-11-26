"""Find financial disclosures in PDF-only accounts, preserving page coordinates and source wording."""
import argparse
import hashlib
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from common import fetch, records, table

YEAR = re.compile(r"\b(20\d\d)\s*(?:to|[-–—/])\s*(20\d\d|\d\d)\b",re.I)
ROW = re.compile(r"^\s*(salaries and wages|wages and salaries|gross salaries|staff pension costs|social security costs|"
    r"total staff (?:costs|numbers)|total employment costs|total employee (?:costs|benefits)|secondees? costs|"
    r"contractors? costs|agency staff costs|permanent(?:ly employed)? staff|average (?:number of )?(?:employees|staff)|"
    r"total (?:reported )?losses|total special payments|total operating (?:costs|expenditure|income)|"
    r"net operating (?:cost|income)|net assets|total assets|total liabilities|cash and cash equivalents|"
    r"total comprehensive (?:net expenditure|income)|net cash (?:flow )?(?:from|used in) [a-z ]+?)\s{2,}(.+)",re.I)
FIGURE = re.compile(r"(?:£\s*)?\(?-?\d[\d,]*(?:\.\d+)?\)?%?|^[-–—]$")


def selected(earliest):
    grouped=defaultdict(list)
    for r in records("accounts-files.csv.gz"):
        if r["media_type"]!="application/pdf" or not r["file_url"].startswith("https://assets.publishing.service.gov.uk/"):
            continue
        title=r["publication_title"]
        if not re.search("account|financial statement",title,re.I):
            continue
        periods=[int(a)+1 for a,b in YEAR.findall(title) if str(int(a)+1).endswith(b)]
        if re.search(r"year (?:ended|to) 31 March 20\d\d",title,re.I):
            periods += [int(re.search(r"31 March (20\d\d)",title,re.I)[1])]
        if periods and max(periods)>=earliest:
            grouped[r["publication_url"]].append(r)
    for group in grouped.values():
        def quality(r):
            text=(r["file_title"]+" "+r["file_url"]).lower()
            supplement=any(v in text for v in ["correction slip","audit committee","pension scheme annex","supplementary","welsh language","large print"])
            return (supplement,"accounts" not in r["file_title"].lower(),"print" in text)
        yield min(group,key=quality)


def index(r):
    url=r["file_url"]
    try:
        path=fetch(url)
        with path.open("rb") as f: fingerprint=hashlib.file_digest(f,"sha256").hexdigest()
        result=subprocess.run(["pdftotext","-layout",str(path),"-"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=150)
    except HTTPError as exc:
        if exc.code not in {403,404,410}:raise
        return [r["publication_title"],r["publisher_slugs"],r["publication_url"],url,"",0,f"HTTP {exc.code}"],[]
    except subprocess.TimeoutExpired:
        return [r["publication_title"],r["publisher_slugs"],r["publication_url"],url,fingerprint,0,"text conversion timed out"],[]
    if result.returncode:
        return [r["publication_title"],r["publisher_slugs"],r["publication_url"],url,fingerprint,0,"text unavailable"],[]
    pages=result.stdout.decode("utf-8",errors="replace").split("\f")
    if not pages[-1].strip(): pages.pop()
    observed=[]
    for page_no,page in enumerate(pages,1):
        unit_labels=sorted(set(re.findall(r"£\s?(?:[’']?0{3}|millions?|thousands?|bn|m|billion)\b",page,re.I)))
        for line_no,line in enumerate(page.splitlines(),1):
            match=ROW.match(line)
            if not match:continue
            numeric=[]
            for token in re.split(r"\s{2,}",match[2].strip()):
                if not FIGURE.fullmatch(token.strip()):break
                numeric.append(token.strip())
            if numeric and any(re.search(r"\d",v) for v in numeric):
                observed.append([r["publication_title"],r["publisher_slugs"],r["publication_url"],match[1].strip(),
                    " | ".join(numeric)," | ".join(unit_labels),page_no,line_no,url+f"#page={page_no}"])
    status="matched" if observed else "no matching text rows"
    return [r["publication_title"],r["publisher_slugs"],r["publication_url"],url,fingerprint,len(pages),status],observed


def main(earliest):
    docs=list(selected(earliest))
    print(f"Inspecting {len(docs)} editions",flush=True)
    with ThreadPoolExecutor(4) as pool, table("accounts-pdf-editions.csv.gz",["publication_title","publisher_slugs","publication_url",
            "pdf_url","sha256","pdf_pages","status"]) as log, table("accounts-pdf-financial-rows.csv.gz",["publication_title",
            "publisher_slugs","publication_url","published_row_label","numeric_tokens_in_print_order","unit_labels_on_page",
            "pdf_page","layout_line","source_url"]) as out:
        for entry,rows in pool.map(index,docs):
            log.writerow(entry)
            out.writerows(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--from-end-year",type=int,default=2025)
    main(parser.parse_args().from_end_year)
