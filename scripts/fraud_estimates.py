"""Preserve DWP survey estimates and HMRC tax-gap estimates with source classifications."""
import json
import re
from common import scalar, table
from releases import book


def benefits():
    wb=book("dwp_fraud26")
    with table("benefit-fraud-and-error.csv.gz",["source_id","source_sheet","source_row","table_title","row_label","column_label","year_ending",
               "revision","value","raw_value_unit","source_marker"]) as out:
        for n in range(1,15):
            name=f"Table_{n}"
            rows=wb.get_sheet_by_name(name).to_python()
            start=next(i for i,r in enumerate(rows[:15]) if len(r)>1 and r[1])
            section=rows[0][0]
            headers=rows[start]
            for i,r in enumerate(rows[start+1:],start+2):
                if re.match(r"^(?:Table|Worksheet) \d+[a-z]?\s*:",str(r[0]),re.I):
                    section=r[0]
                    continue
                if not r[0] or not any(v!="" for v in r[1:]):continue
                if r[0]==rows[start][0] or str(r[1]).startswith(("FYE ","All Ages")):
                    headers=r
                    continue
                for h,v in zip(headers[1:],r[1:]):
                    if not h or v=="":continue
                    heading=" ".join(h.split())
                    year=re.search(r"FYE (20\d\d)",heading)
                    if "Statistically Significant" in heading:unit="significance marker"
                    elif n in (1,3,6,8):unit="GBP"
                    elif n in (2,4,7,9,11,12,13):unit="percent"
                    elif n in (5,10):unit="GBP" if "amount" in heading.lower() else "percent" if "percentage" in heading.lower() else "see column heading"
                    else:unit="percent" if "%" in str(r[0]) or "percentage" in str(r[0]).lower() else "GBP"
                    numeric=isinstance(v,(float,int))
                    out.writerow(["dwp_fraud26",name,i,section,r[0],heading,year[1] if year else "",
                                  "revised" if "revised" in heading.lower() else "",round(v,8) if numeric else "",unit,"" if numeric else v])
    with table("benefit-fraud-method-notes.csv",["source_id","source_sheet","source_row","note","text"]) as out:
        for sheet in ["Notes","Last_measured_dates"]:
            for i,r in enumerate(wb.get_sheet_by_name(sheet).to_python()[3:],4):
                if len(r)>1 and r[0] and r[1]:
                    note="\n".join(line.rstrip() for line in str(r[1]).splitlines()).strip()
                    out.writerow(["dwp_fraud26",sheet,i,r[0],note])


def taxes():
    wb=book("hmrc_taxgap26")
    with table("tax-gap-tables.csv.gz",["source_id","source_sheet","source_row","cells_in_print_order_json"]) as out:
        for name in wb.sheet_names:
            if not name.startswith("Table "):continue
            sheet=wb.get_sheet_by_name(name)
            for i,r in enumerate(sheet.to_python(),1):
                if any(v!="" for v in r):out.writerow(["hmrc_taxgap26",name,i,json.dumps([scalar(v) for v in r],default=str,ensure_ascii=False)])
    rows=wb.get_sheet_by_name("Table 7.1").to_python()
    header=next(i for i,r in enumerate(rows) if r[:2]==["Behaviour","Component"])
    with table("illustrative-tax-gap-by-behaviour.csv",["source_id","source_row","financial_year","behaviour","measure","value","unit","source_marker"]) as out:
        for i,r in enumerate(rows[header+1:],header+2):
            if not r[0] or not r[1]:continue
            for h,v in zip(rows[header][2:],r[2:]):
                fy=re.search(r"20\d\d-\d\d",str(h))
                if not fy:continue
                text=str(scalar(v)).strip().removesuffix("%")
                num=bool(re.fullmatch(r"\d+(\.\d+)?",text))
                out.writerow(["hmrc_taxgap26",i,fy[0],r[0],r[1],text if num else "","GBP billion" if "£bn" in r[1] else "percent","" if num else v])


if __name__=="__main__":
    benefits()
    taxes()
