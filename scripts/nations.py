"""Extract devolved budgets, outturn, NICS pay, English council returns and the WGA boundary."""
import base64
import csv
import io
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from python_calamine import CalamineWorkbook
from common import asset, pinned, scalar, table


def rows(sources, name, sheet=0):
    book = CalamineWorkbook.from_filelike(asset(sources[name]).open("rb"))
    return (book.get_sheet_by_index(sheet) if isinstance(sheet, int) else book.get_sheet_by_name(sheet)).to_python()


def budgets(s):
    data = rows(s, "scottish_budget", "Data sheet")
    with table("scottish-budget.csv.gz", ["source_id","source_row","portfolio","level_2","level_3","level_4","financial_year","basis","measure","value_gbp_m"]) as out:
        for n, r in enumerate(data[1:], 2):
            for h,v in zip(data[0][4:], r[4:]):
                if not isinstance(v,(int,float)): continue
                year,*label = h.split()
                basis = {"2024-25":"outturn","2025-26":"autumn budget revision","2026-27":"budget"}[year]
                out.writerow(["scottish_budget",n,*r[:4],year,basis," ".join(label[:-1]),scalar(v)])
    data = rows(s, "scottish_outturn")
    with table("scottish-historical-outturn.csv",["source_id","source_row","line_as_published","financial_year","value_gbp_m"]) as out:
        for n, r in enumerate(data[3:], 4):
            for h,v in zip(data[2][1:],r[1:]):
                if isinstance(v,(int,float)): out.writerow(["scottish_outturn",n,r[0],h[:7],round(v,8)])
    book = CalamineWorkbook.from_filelike(asset(s["welsh_budget"]).open("rb"))
    with table("welsh-budget.csv.gz",["source_id","source_sheet","source_row","financial_year","portfolio","section","line","action","draft_gbp_thousand",
            "transfers_between_groups_gbp_thousand","within_group_transfers_gbp_thousand","from_reserves_gbp_thousand","to_reserves_gbp_thousand","final_gbp_thousand"]) as out:
        for sheet in book.sheet_names[2:]:
            data = book.get_sheet_by_name(sheet).to_python()
            section = ""
            for n, r in enumerate(data,1):
                if len(r) < 8: continue
                if r[0] and not any(r[1:]): section = r[0]
                if isinstance(r[7], (int,float)):
                    out.writerow(["welsh_budget",sheet,n,"2026-27",data[0][0],section,r[0],r[1],*[scalar(x) for x in r[2:8]]])


def workforce_and_directory(s):
    html = BeautifulSoup(asset(s["ni_pay"]).read_bytes(), "lxml")
    with table("northern-ireland-civil-service-pay.csv",["source_id","figure","figure_title","row_label","column_label","value","unit","source_marker"]) as out:
        for link in html.select('a[href^="data:application"]'):
            binary = base64.b64decode(link["href"].split(",",1)[1])
            data = CalamineWorkbook.from_filelike(io.BytesIO(binary)).get_sheet_by_index(0).to_python()
            title = data[0][0]
            figure = re.search(r"Figure (\d+):", title)[1]
            for r in data[3:]:
                for col,v in zip(data[2][1:],r[1:]):
                    percent = "%" in str(v) or "Gap" in col or "Change" in col
                    val = str(scalar(v)).strip().removesuffix("%")
                    numeric = bool(re.fullmatch(r"-?\d+(?:\.\d+)?",val))
                    out.writerow(["ni_pay",figure,title,scalar(r[0]),col,val if numeric else "","percent" if percent else "GBP",v if not numeric else ""])
    with table("devolved-organisations.csv",["jurisdiction","organisation_type","name","source_id","source_url"]) as out:
        source=s["scottish_structure"]
        soup=BeautifulSoup(asset(source).read_bytes(),"lxml")
        seen=set()
        for a in soup.select('a[href*="/about/how-government-is-run/directorates/"]'):
            url=urljoin(source["publication_url"],a["href"])
            if url.rstrip("/").endswith("directorates") or url in seen: continue
            seen.add(url)
            out.writerow(["Scotland","Directorate",a.get_text(" ",strip=True),"scottish_structure",url])
        source=s["ni_structure"]
        soup=BeautifulSoup(asset(source).read_bytes(),"lxml")
        for a in soup.select("main a"):
            name=a.get_text(" ",strip=True)
            if name.startswith("Department ") or name=="The Executive Office":
                out.writerow(["Northern Ireland","Executive department",name,"ni_structure",source["publication_url"]])
        for name in ["Enterprise, Connectivity & Energy Group","Learning, Communities & Culture Group","Health, Care & Prevention Group",
                     "Local Government, Housing, Rural Resilience & Sustainability","First Minister & Cabinet Office","Operational Effectiveness Group"]:
            out.writerow(["Wales","Group in November 2026 structure",name,"welsh_structure",s["welsh_structure"]["download_url"]])


def councils_and_boundary(s):
    dictionary=rows(s,"councils_ods","Data_dictionary")
    with table("english-council-outturn-dictionary.csv",["item","data_type","description","start_period","end_period","form","form_row","form_column","notes"]) as out:
        for r in dictionary[4:]:
            if r[0]: out.writerow([scalar(x) for x in r[:9]])
    # The source has more columns than SQLite's default limit. Retain explicit zeroes and suppression codes.
    with asset(s["councils_csv"]).open(encoding="utf-8-sig",newline="") as file, table("english-council-outturn.csv.gz",
            ["year_ending","ons_code","lgf_code","authority","submission_status","authority_class","authority_subclass","values_json"]) as out:
        reader=csv.reader(file)
        header=next(reader)
        assert header[:7]==["year_ending","ONS_code","LA_LGF_code","LA_name","status","LA_class","LA_subclass"]
        for n,r in enumerate(reader,2):
            if len(r)!=len(header): raise ValueError(f"Council row {n} width changed")
            values={k:v for k,v in zip(header[7:],r[7:]) if v.strip()}
            out.writerow([*r[:7],json.dumps(values,separators=(",",":"))])
    with table("whole-government-accounts-boundary.csv",["source_id","source_row","financial_year","annex","entry_as_published","gross_expenditure_gbp_thousand",
            "property_plant_equipment_gbp_thousand","net_assets_gbp_thousand"]) as out:
        for i, label in enumerate(["consolidated list","exclusions and explanations","minor bodies and values"],1):
            sid=f"wga_{i}"
            for n,r in enumerate(rows(s,sid),1):
                if not r[0]: continue
                vals=[scalar(x) if isinstance(x,(int,float)) else "" for x in r[1:4]]
                entry="\n".join(line.rstrip() for line in str(r[0]).splitlines()).strip()
                out.writerow([sid,n,"2024-25",label,entry,*(vals+[""]*3)[:3]])


if __name__=="__main__":
    sources=pinned()
    budgets(sources)
    workforce_and_directory(sources)
    councils_and_boundary(sources)
