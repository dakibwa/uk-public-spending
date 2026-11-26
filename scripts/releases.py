"""Extract specific official releases. Column meanings and sheet identities stay with the data."""
import csv
import io
import json
import re
import subprocess
from decimal import Decimal
from itertools import islice
from bs4 import BeautifulSoup
from python_calamine import CalamineWorkbook
from common import asset, decode_csv, pinned, scalar, table

SOURCES = pinned()
GRADES = ["SCS","G6/G7","SEO/HEO","EO","AO/AA","Unreported","All grades"]


def book(sid):
    return CalamineWorkbook.from_filelike(io.BytesIO(asset(SOURCES[sid]).read_bytes()))


def numeric(v):
    if isinstance(v,(float,int)):
        return scalar(v),""
    return "",str(v).strip()


def finance():
    for i in range(5):
        sid=f"oscar_{i}"
        sheet=book(sid).get_sheet_by_index(0)
        rows=iter(sheet.iter_rows())
        header=[str(x).lower() for x in next(rows)]
        if header[:2]!=["year_no","year_short_name"] or "amount" not in header or len(set(header))!=len(header):
            raise ValueError(f"Unexpected OSCAR columns in {sid}")
        with table(f"treasury/oscar-{2021+i}-{str(22+i)}.csv.gz",["source_id","source_row",*header]) as out:
            for n,r in enumerate(rows,2):
                if any(v!="" for v in r):
                    out.writerow([sid,n,*map(scalar,r)])
    sid="region_0"
    sheet=book(sid).get_sheet_by_name("CRA 2026 database")
    rows=iter(sheet.iter_rows())
    header=next(rows)
    assert header[0]=="Department Name" and header[-1]=="2025-26"
    dims=["department","organisation","segment_code","segment","cofog_function","treasury_function",
          "cofog_subfunction","treasury_subfunction","identifiability","capital_current","sector","allocated_by","region","country"]
    assert len(header)==len(dims)+5
    with table("regional-expenditure.csv.gz",["source_id","source_row",*dims,"financial_year","nominal_gbp_thousand","source_marker"]) as out:
        for n,r in enumerate(rows,2):
            for year,v in zip(header[14:],r[14:]):
                out.writerow([sid,n,*r[:14],year,*numeric(v)])
    with table("treasury/budget-tables.csv.gz",["source_id","source_table","source_row","measure","row_label","financial_year","unit","basis","value","source_marker"]) as out:
        b=book("spending_0")
        for name in b.sheet_names:
            r=b.get_sheet_by_name(name).to_python()
            years=next((i for i,x in enumerate(r[:12]) if len(x)>1 and re.fullmatch(r"20\d\d-\d\d",str(x[1]))),None)
            if years is None:
                continue
            unit=next((str(v).strip() for line in r[:years] for v in line if "million" in str(v).lower() or "per cent" in str(v).lower()),"See source table")
            for num,row in enumerate(r[years+2:],years+3):
                if not row[0] or not any(isinstance(v,(float,int)) for v in row[1:]):
                    continue
                for y,basis,v in zip(r[years][1:],r[years+1][1:],row[1:]):
                    if re.fullmatch(r"20\d\d-\d\d",str(y)):
                        out.writerow(["spending_0",name,num,r[0][0],str(row[0]).strip(),y,unit,basis,*numeric(v)])


def workforce():
    with table("civil-service-grade-pay.csv.gz",["as_at","parent_department","organisation","scope","grade","metric","value","source_marker","source_id","source_table","source_row"]) as grades, table(
            "civil-service-organisation-measures.csv.gz",["survey_year","parent_department","organisation","scope","measure","value","source_marker","source_id","source_table","source_row"]) as measures:
        for year in range(2019,2027):
            sid=f"civil{year}_0"
            b=book(sid)
            for name in b.sheet_names:
                selected=re.fullmatch(r"table[ _](20|21|25)",name,re.I)
                if year<2022 and not selected or not name.lower().startswith("table"):
                    continue
                rows=b.get_sheet_by_name(name).to_python()
                if year<2022:
                    h=rows[4]
                    cols=[i for i,v in enumerate(h) if i>0 and v]
                    if len(cols) not in (6,7):
                        raise ValueError((sid,name,h))
                    parent=""
                    for n,row in enumerate(rows[8:],9):
                        label=str(row[0]).strip()
                        if not label:
                            continue
                        if not any(v!="" for v in row[1:]):
                            parent=label
                            continue
                        clean=re.sub(r"(?:\s+\d+)+$","",label).casefold()
                        scope="civil_service" if clean=="all employees" else "department_total" if clean.endswith(" overall") else "organisation"
                        grade_names=GRADES if len(cols)==7 else [*GRADES[:5],GRADES[-1]]
                        for g,col in zip(grade_names,cols):
                            grades.writerow([f"{year}-03-31",parent if scope=="organisation" else "Overall Civil Service",label,scope,g,
                                {"20":"headcount","21":"fte","25":"median_annual_salary_gbp"}[selected[1]],*numeric(row[col]),sid,name,n])
                        if scope=="civil_service":
                            break
                    continue
                start=next((i for i,r in enumerate(rows[:14]) if r[:2]==["Civil Service parent department","Civil Service organisation"]),None)
                if start is None:
                    continue
                header=rows[start]
                if len(set(header))!=len(header) or any(not x for x in header):
                    continue
                for n,row in enumerate(rows[start+1:],start+2):
                    if not row[0] or not row[1]:
                        continue
                    parent,org=map(str,row[:2])
                    scope="civil_service" if org.casefold()=="overall civil service" else "department_total" if org.casefold().endswith(" overall") else "organisation"
                    for pos,(heading,v) in enumerate(zip(header[2:],row[2:])):
                        measures.writerow([year,parent,org,scope,heading,*numeric(v),sid,name,n])
                        if selected:
                            if len(header)!=9:
                                raise ValueError((sid,name,header))
                            grades.writerow([f"{year}-03-31",parent,org,scope,GRADES[pos],
                                {"20":"headcount","21":"fte","25":"median_annual_salary_gbp"}[selected[1]],*numeric(v),sid,name,n])


def performance():
    b=book("productivity")
    with table("service-productivity.csv.gz",["year","service","metric","unit","value","source_marker","source_id","source_table","source_row"]) as out:
        for n in range(3,10):
            name=str(n)
            rows=b.get_sheet_by_name(name).to_python()
            title=rows[0][0].split(": ",1)[-1].split(", 19")[0]
            assert rows[2][0]=="Year" and rows[3][0]=="Units"
            for k,r in enumerate(rows[4:],5):
                if isinstance(r[0],(int,float)):
                    for service,unit,v in zip(rows[2][1:],rows[3][1:],r[1:]):
                        out.writerow([int(r[0]),service,title,unit,*numeric(v),"productivity",name,k])
    sid="foi26april-to-june_0"
    rows=csv.reader(io.StringIO(decode_csv(asset(SOURCES[sid])),newline=""))
    h=next(rows)
    assert h[:2]==["Quarter","Government body"] and len(h)==len(set(h))
    with table("freedom-of-information.csv.gz",["source_id","source_row","period_type",*h]) as out:
        for n,r in enumerate(rows,2):
            if len(r)!=len(h): raise ValueError((sid,n,len(r)))
            out.writerow([sid,n,"quarter" if r[0].startswith("Q") else "year",*r])
    with table("major-projects.csv.gz",["source_id","source_row","snapshot","department","project_id","project","category",
            "delivery_assessment","owner_assessment","start_date","end_date","annual_baseline_gbp_m","annual_forecast_gbp_m",
            "reported_annual_variance_pct","whole_life_cost_gbp_m","benefits_gbp_m","evaluation","price_basis"]) as out:
        for sid,year in [("projects25_0",2025),("projects_1",2026)]:
            reader=csv.reader(io.StringIO(decode_csv(asset(SOURCES[sid])),newline=""))
            h=next(reader)
            assert h[:3]==["Project Name","Department","Annual Report Category"] and "ID" in h[20]
            for n,row in enumerate(reader,2):
                if not row or not row[0].strip():continue
                out.writerow([sid,n,f"{year}-03-31",row[1],row[20],row[0],row[2],row[4],row[5],row[7],row[8],
                              row[10],row[11],row[12],row[14],row[16],row[18],
                              "2024/25 real prices" if year==2026 else "As supplied in 2024/25 release"])


def assurance():
    sid="save_0"
    doc=subprocess.check_output(["pdftotext","-layout",str(asset(SOURCES[sid])),"-"],stderr=subprocess.DEVNULL,text=True)
    body=doc.split("Table 1: Departmental 2025-26 efficiencies and savings",1)[1].split("Footnotes",1)[0]
    pattern=r"^\s*([A-Za-z]+)\s+([\d.]+)%\s+([\d,]+)\s+([\d,]+)\s*$"
    hits=re.findall(pattern,body,re.M)
    if len(hits)!=18:raise ValueError("Unexpected Treasury savings table")
    with table("departmental-savings.csv",["financial_year","department","share_of_baseline_pct","reported_efficiencies_gbp_m","other_savings_gbp_m","measurement","source_id","source_table"]) as out:
        for dept,pct,eff,other in hits:
            out.writerow(["2025-26",dept,pct,eff.replace(",",""),other.replace(",",""),"latest estimate" if dept=="DSIT" else "published total" if dept=="TOTAL" else "departmental outturn",sid,"Table 1"])
    sid="fraud"
    soup=BeautifulSoup(json.loads(asset(SOURCES[sid]).read_bytes())["details"]["body"],"lxml")
    with table("departmental-fraud-and-error.csv",["financial_year","department_group","measure","covid_scope","value_gbp_m","as_published","source_id","source_table"]) as out:
        for t in soup.select("table"):
            heading=t.find_previous(["h2","h3","h4"]).get_text(" ",strip=True)
            if "by department" not in heading:continue
            rows=[[c.get_text(" ",strip=True) for c in r.select("th,td")] for r in t.select("tr")]
            year=heading.split()[-1].replace("/","-")
            for r in rows[1:]:
                if len(r)!=3:raise ValueError((sid,heading,r))
                for col,v in zip(rows[0][1:],r[1:]):
                    match=re.fullmatch(r"£([\d,.]+)m",v)
                    out.writerow([year,r[0],heading.split()[0].lower(),"including COVID-19" if "including" in col else "excluding COVID-19",
                        match[1].replace(",","") if match else "",v,sid,heading])


def grants():
    sid="grants_0"
    b=book(sid)
    specs=[("#Awards","grant-awards.csv.gz",["Identifier","Title","Currency","Amount Awarded","Grant Programme:Code","Award Date","Funding Org:Identifier","Funding Org:Name","Managed by: Organisation Name","Allocation Method","From an open call?","Award type","Number of recipients"]),
           ("#Schemes","grant-schemes.csv",["Funding Org:Name","Managed by: Organisation Name","Grant Programme:Code","Grant Programme:Title","FY value","Start Date","End Date","Allocation method","Duration (Months)","COFOG: Sector type"])]
    for sheet,name,columns in specs:
        it=iter(b.get_sheet_by_name(sheet).iter_rows())
        header=next(it)
        positions=[header.index(c) for c in columns]
        with table(name,["source_id","source_row","financial_year",*columns]) as out:
            for n,r in enumerate(it,2):
                if r[0]!="":
                    out.writerow([sid,n,"2024-25",*[scalar(r[i]) for i in positions]])


if __name__=="__main__":
    for run in [finance,workforce,performance,assurance,grants]:
        run()
        print(run.__name__+" extracted",flush=True)
