"""Extract monthly workforce returns with their published payroll and consultancy fields."""
import argparse
import calendar
import csv
import io
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from urllib.parse import urlparse

from python_calamine import CalamineWorkbook

from common import GOV, api, decode_csv, fetch, key, records, scalar, table

TITLES = re.compile(r"workforce management information|headcount and payroll|workforce management data|workforce management transparency|workforce and payroll|monthly workforce|workforce information", re.I)
NUMBERS = ["payroll_aa_ao_headcount","payroll_aa_ao_fte","payroll_eo_headcount","payroll_eo_fte",
    "payroll_heo_seo_headcount","payroll_heo_seo_fte","payroll_g6_g7_headcount","payroll_g6_g7_fte",
    "payroll_scs_headcount","payroll_scs_fte","payroll_other_headcount","payroll_other_fte",
    "payroll_headcount","payroll_fte","nonpayroll_admin_headcount","nonpayroll_admin_fte",
    "nonpayroll_interim_specialist_headcount","nonpayroll_interim_specialist_fte",
    "nonpayroll_other_headcount","nonpayroll_other_fte","contingent_headcount","contingent_fte",
    "consultancy_contracts","total_workforce_headcount","total_workforce_fte","salary_gbp",
    "allowances_gbp","performance_pay_gbp","overtime_gbp","employer_pension_gbp","employer_ni_gbp",
    "payroll_cost_gbp","contingent_cost_gbp","consultancy_cost_gbp","nonpayroll_cost_gbp","total_staff_cost_gbp"]
MONTHS = {n.lower(): i for i,n in enumerate(calendar.month_name) if i}
MONTHS.update({n.lower(): i for i,n in enumerate(calendar.month_abbr) if i})


def documents(since):
    for r in records("govuk-evidence-catalogue.csv.gz"):
        if r["last_public_update"][:4] >= str(since) and TITLES.search(r["title"]) and "disability" not in r["title"].lower():
            yield r


def attachments(doc):
    page = api(doc["content_api_url"])
    result = []
    for a in page.get("details",{}).get("attachments",[]):
        url = a.get("url","")
        ext = PurePosixPath(urlparse(url).path).suffix.lower()
        if not url.startswith("https://assets.publishing.service.gov.uk/") or ext not in {".csv",".ods",".xls",".xlsx"}:
            continue
        result.append((url,ext,a.get("title",""),doc["publication_url"],doc["publisher_slugs"],doc["last_public_update"]))
    return result


def month_number(value):
    if isinstance(value,(date,datetime)):
        return value.month
    text = str(scalar(value)).lower()
    if text.isdigit() and 1 <= int(text) <= 12:
        return int(text)
    return MONTHS.get(text) or MONTHS.get(text[:3])


def money(value):
    text = str(scalar(value)).replace("£","").replace(",","").strip()
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        number = Decimal(text)
        if number.is_finite():
            return format(number,"f"), ""
    except InvalidOperation:
        pass
    return "", str(value).strip()


def source_sheets(url,ext):
    path = fetch(url)
    if ext == ".csv":
        return [("CSV",list(csv.reader(io.StringIO(decode_csv(path), newline=""))))]
    book = CalamineWorkbook.from_filelike(io.BytesIO(path.read_bytes()))
    return [(name,book.get_sheet_by_name(name).to_python()) for name in book.sheet_names
            if "note" not in name.lower() and "guidance" not in name.lower()]


LEGACY = ["legacy_"+group+"_"+unit for group in ["agency","interim","specialist","consultancy","all_nonpayroll"] for unit in ["headcount","fte"]]


def file_month(title,url):
    names = "|".join(sorted(MONTHS,key=len,reverse=True))
    for text in (title,url.rsplit("/",1)[-1]):
        hits = set()
        for month,year in re.findall(r"(?i)\b("+names+r")[\s._-]+(20\d\d)\b",text.replace("_"," ")):
            hits.add((int(year),MONTHS[month.lower()]))
        if len(hits)==1:
            return hits.pop()
    return None


def template(rows):
    # GOV.UK publishes both flat headers and three-line merged spreadsheet headers.
    for i,row in enumerate(rows[:15]):
        cells = [key(str(scalar(v))) for v in row]
        grades = [j for j,t in enumerate(cells) if "ao aa" in t or "aa ao" in t]
        if not grades or grades[0]<3:
            continue
        first = grades[0]
        nearby = rows[max(0,i-1):i+2]
        def column(pos):
            return " ".join(key(str(r[pos])) for r in nearby if len(r)>pos)
        if "headcount" not in column(first) or "total" not in column(first+12):
            continue
        for width in [25,26]:
            salary = first+width
            if "salary" not in column(salary) or "contingent" not in column(salary+7):
                continue
            if "consult" not in column(salary+8) or "total" not in column(salary+10):
                continue
            return i+1,first,salary
    return None


def read_attachment(item,since,through):
    url,ext,title,page,publisher,stamp = item
    extracted = []
    valid_header = False
    conflicts = 0
    identified = file_month(title,url)
    for name,rows in source_sheets(url,ext):
        layout=template(rows)
        if layout is None:
            continue
        valid_header=True
        start,first,salary=layout
        org_col=first-3
        for row_no,row in enumerate(rows[start:],start+1):
            if len(row)<=salary or len(row)<=org_col+2:
                continue
            org=str(row[org_col]).strip()
            if not org or org.lower().startswith(("organi","headcount")) or not str(row[org_col+1]).strip():
                continue
            period=identified
            basis="attachment title or filename"
            if org_col>=2:
                y=str(scalar(row[org_col-2]))
                m=month_number(row[org_col-1])
                if re.fullmatch(r"20\d\d",y) and m:
                    period=(int(y),m)
                    basis="published row"
                    if identified and period!=identified:
                        conflicts+=1
                        continue
            if not period or period[0]<since or period>(through.year,through.month):
                continue
            values=(row+[""]*(salary+11))[first:salary+11]
            legacy=[]
            if salary-first==26:
                legacy=values[14:24]
                values=[*values[:14],*([""]*9),*values[24:]]
            nums=[]
            flags=[]
            for field,v in zip(NUMBERS+LEGACY,values+(legacy or [""]*10)):
                n,flag=money(v)
                nums.append(n)
                if flag:flags.append(field+"="+flag)
            if not any(n!="" for n in nums):
                continue
            extracted.append([f"{period[0]}-{period[1]:02}",org,str(row[org_col+1]).strip(),str(row[org_col+2]).strip(),
                *nums,"|".join(flags),basis,publisher,page,url,name,row_no])
    status="parsed" if extracted else "no qualifying dated rows" if valid_header else "other table layout"
    return extracted,status,conflicts


def main(since,through):
    with ThreadPoolExecutor(4) as pool:
        candidates = {}
        for group in pool.map(attachments,documents(since)):
            for item in group:
                candidates[item[0]] = item
        items = sorted(candidates.values())
        print(f"{len(items)} return attachments selected",flush=True)
        counts = Counter()
        with table("monthly-workforce.csv.gz",["month","organisation","organisation_type","reported_parent",
                   *NUMBERS,*LEGACY,"published_markers","period_basis","publisher_slugs","publication_url","file_url","sheet","source_row"]) as out, table(
                   "monthly-workforce-files.csv",["file_url","title","publication_url","publisher_slugs","publication_updated","status","extracted_rows","conflicting_period_rows"]) as log:
            for item,(rows,status,conflicts) in zip(items,pool.map(lambda a:read_attachment(a,since,through),items)):
                out.writerows(rows)
                url,ext,title,page,publisher,stamp = item
                log.writerow([url,title,page,publisher,stamp,status,len(rows),conflicts])
                counts[status] += 1
        print(counts,flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--since",type=int,default=2024)
    p.add_argument("--through",type=date.fromisoformat,required=True)
    args=p.parse_args()
    main(args.since,args.through)
