"""Link reported names to GOV.UK and calculate comparable full-year payroll ratios."""
import re
from collections import Counter, defaultdict
from decimal import Decimal
from statistics import median
from common import DATA, key, records, table

TYPES = {"Ministerial department","Non-ministerial department","Devolved government"}
ALIASES = {
    "cabinet-office":["CO"], "home-office":["HO"], "charity-commission":["Charity Commission for England and Wales"],
    "the-scottish-government":["Scottish Government"], "welsh-government":["Welsh Assembly Government"],
    "department-of-health-and-social-care":["Department of Health"],
    "uk-export-finance":["Export Credits Guarantee Department"], "uk-statistics-authority":["The Statistics Board","UKSA"],
    "the-water-services-regulation-authority":["Water Services Regulation Authority"],
    "ofsted":["Office for Standards in Education, Children's Services and Skills"],
    "ofqual":["Office of Qualifications and Examinations Regulation"], "ofgem":["Office of Gas and Electricity Markets"],
    "government-legal-department":["HM Procurator General and Treasury Solicitor"],
    "supreme-court-of-the-united-kingdom":["United Kingdom Supreme Court","UK Supreme Court"],
}
SKIP_ABBREV={"statistics"}


def canonical(name):
    return re.sub(r"^the ","",key(re.sub(r"\s*\(group\)\s*$","",name,flags=re.I)))


def pay():
    months=defaultdict(lambda:defaultdict(set))
    sources=defaultdict(set)
    for r in records("monthly-workforce.csv.gz"):
        year,month=map(int,r["month"].split("-"))
        start=year if month>=4 else year-1
        org=key(r["organisation"])
        parent=key(r["reported_parent"])
        if not org: continue
        salary=Decimal(r["salary_gbp"]) if r["salary_gbp"] else None
        fte=Decimal(r["payroll_fte"]) if r["payroll_fte"] else None
        months[start,parent,org][r["month"]].add((salary,fte))
        sources[start,parent,org,r["month"]].add(r["file_url"])
    with table("annual-payroll-benchmarks.csv",["financial_year","reported_parent_key","organisation_key","months","salary_gbp","mean_monthly_payroll_fte","salary_per_mean_payroll_fte_gbp"]) as out, table(
            "annual-payroll-coverage.csv",["financial_year","reported_parent_key","organisation_key","months_available","months_with_conflicting_or_incomplete_returns","status"]) as log, table(
            "payroll-months-for-review.csv",["financial_year","reported_parent_key","organisation_key","month","salary_gbp","payroll_fte","month_salary_per_fte_gbp",
            "median_month_salary_per_fte_gbp","multiple_of_median","source_files"]) as review:
        for (year,parent,org),periods in sorted(months.items()):
            incomplete=sum(len(pairs)!=1 or not all(v is not None and v>0 for v in next(iter(pairs))) for pairs in periods.values())
            fy=f"{year}-{(year+1)%100:02}"
            status="eligible" if len(periods)==12 and not incomplete else "partial year" if len(periods)<12 else "conflicting or missing values"
            if status=="eligible":
                by_month={m:next(iter(pairs)) for m,pairs in periods.items()}
                baseline=median(s/f for s,f in by_month.values())
                for m,(s,f) in sorted(by_month.items()):
                    multiple=(s/f)/baseline
                    if multiple>3 or multiple<Decimal(1)/3:
                        status="monthly pay per FTE needs review"
                        review.writerow([fy,parent,org,m,s,f,round(s/f,2),round(baseline,2),round(multiple,3),"|".join(sorted(sources[year,parent,org,m]))])
            log.writerow([fy,parent,org,len(periods),incomplete,status])
            if status!="eligible": continue
            salary,ftes=map(sum,zip(*(next(iter(pairs)) for pairs in periods.values())))
            average=ftes/12
            out.writerow([fy,parent,org,12,salary,round(average,4),round(salary/average,2)])


def coverage():
    directory=list(records("government-organisations.csv"))
    current=[r for r in directory if r["organisation_type"] in TYPES and r["status"] in {"live","exempt","joining","transitioning"}]
    # Closed departments can share an abbreviation with a current successor. Do not infer a historical join from that alone.
    possible=defaultdict(set)
    for r in directory:
        names=[r["name"],*ALIASES.get(r["slug"],[])]
        if r["abbreviation"] and key(r["abbreviation"]) not in SKIP_ABBREV: names.append(r["abbreviation"])
        for name in names:
            if canonical(name): possible[canonical(name)].add(r["slug"])
    cross=defaultdict(Counter)
    families={
        "civil_service_grade_records":("civil-service-grade-pay.csv.gz","organisation"),
        "monthly_workforce_records":("monthly-workforce.csv.gz","organisation"),
        "foi_period_records":("freedom-of-information.csv.gz","Government body"),
        "project_snapshot_records":("major-projects.csv.gz","department"),
        "savings_records":("departmental-savings.csv","department"),
        "fraud_series_records":("departmental-fraud-and-error.csv","department_group"),
        "regional_spending_records":("regional-expenditure.csv.gz","department"),
    }
    for family,(name,field) in families.items():
        for r in records(name):
            if family=="civil_service_grade_records" and r["scope"]!="organisation":continue
            cross[family][r[field]]+=1
    for path in sorted((DATA/"treasury").glob("oscar*.gz")):
        for r in records(str(path.relative_to(DATA))):cross["treasury_group_records"][r["department_group_long_name"]]+=1
    counts=defaultdict(Counter)
    cols=list(cross)
    with table("body-name-crosswalk.csv",["series","source_label","source_rows","govuk_slug","match_basis"]) as out:
        for family,names in cross.items():
            for label,n in sorted(names.items()):
                cleaned=label
                if family=="civil_service_grade_records":
                    cleaned=re.sub(r"(?:\s+\d+)+$","",cleaned)
                    cleaned=re.sub(r"\s*\(excl\.? agencies\)$","",cleaned,flags=re.I)
                candidates=possible[canonical(cleaned)]
                slug=next(iter(candidates)) if len(candidates)==1 else ""
                out.writerow([family,label,n,slug,"name or documented alias" if slug else "ambiguous" if candidates else "unmatched"])
                if slug:counts[slug][family]+=n
    publications=defaultdict(set)
    for r in records("accounts-files.csv.gz"):
        for slug in r["publisher_slugs"].split("|"):
            publications[slug].add(r["publication_url"])
    with table("department-coverage.csv",["govuk_slug","name","type","directory_status","linked_accounts_publications_as_publisher",*cols,"directory_url"]) as out:
        for r in current:
            slug=r["slug"]
            out.writerow([slug,r["name"],r["organisation_type"],r["status"],len(publications[slug]),*[counts[slug][c] for c in cols],r["source_url"]])


if __name__=="__main__":
    pay()
    coverage()
