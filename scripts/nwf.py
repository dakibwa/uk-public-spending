"""Extract workforce and pay notes from each audited National Wealth Fund / UKIB account."""
import re
import subprocess
from decimal import Decimal, ROUND_HALF_UP
from common import asset, pinned, table

# PDF page numbers count the covers. Costs are in GBP thousands in all editions.
PAGES = {2022:(81,81),2023:(116,116),2024:(137,137),2025:(139,140),2026:(188,188)}


def page(path,n):
    return subprocess.check_output(["pdftotext","-f",str(n),"-l",str(n),"-layout",str(path),"-"],text=True,stderr=subprocess.DEVNULL)


def number(text,label):
    m=re.search(r"^\s*(?:"+label+r")\s+([\d,]+)\s+(?:[\d,]+|[-–])",text,re.M|re.I)
    if not m:
        raise ValueError("Unrecognised NWF accounts line: "+label)
    return int(m[1].replace(",",""))


def ratio(amount_gbp_thousand,fte):
    return (Decimal(amount_gbp_thousand)*1000/Decimal(fte)).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)


def main():
    sources=pinned()
    with table("national-wealth-fund-staff.csv",["financial_year","legal_entity_id","employee_fte","secondee_fte","contractor_fte","total_staff_fte",
               "employee_wages_gbp","employer_pensions_gbp","employer_social_security_gbp","secondee_cost_gbp","contractor_cost_gbp",
               "total_staff_cost_gbp","employee_wages_per_employee_fte_gbp","all_staff_cost_per_all_staff_fte_gbp",
               "source_id","staff_numbers_source_url","staff_costs_source_url"]) as out:
        for y,(nf,nc) in PAGES.items():
            sid=f"nwf{y}_0"
            src=sources[sid]
            path=asset(src)
            count=page(path,nf)
            cost=page(path,nc).split("Staff costs comprised",1)[1]
            ft=[number(count,label) for label in ["Employees","Secondees","Contractors","Total staff numbers"]]
            vals=[number(cost,label) for label in ["Salaries and wages","Staff pension costs","Social Security costs",
                r"(?:Bought-in services [–-] )?Secondees(?: costs)?",r"(?:Invoiced amounts [–-] )?Contractors?(?: costs)?","Total costs"]]
            if sum(ft[:3])!=ft[3] or abs(sum(vals[:5])-vals[5])>1:
                raise ValueError(f"Staff note did not reconcile for {y}")
            out.writerow([f"{y-1}-{str(y)[2:]}","GB-COH-06816271",*ft,*[v*1000 for v in vals],ratio(vals[0],ft[0]),ratio(vals[5],ft[3]),
                          sid,src["download_url"]+f"#page={nf}",src["download_url"]+f"#page={nc}"])
    src=sources["nwf2026_0"]
    text=page(asset(src),133)
    pattern=r"^(202[56])\s+Remuneration\s+£([\d,]+)\s+£([\d,]+)\s+£([\d,]+)"
    with table("national-wealth-fund-pay-quartiles.csv",["financial_year","measure","lower_quartile_gbp","median_gbp","upper_quartile_gbp",
               "population","source_basis","source_url"]) as out:
        for section,data in zip(["total_pay_and_benefits","salary_only"],text.split("Salary only",1)):
            hits=re.findall(pattern,data,re.M)
            if len(hits)!=2:raise ValueError(section)
            for y,*values in hits:
                out.writerow([f"{int(y)-1}-{y[2:]}",section,*[v.replace(",","") for v in values],
                    "Workforce including permanent staff, secondees and contractors",
                    "Restated comparative excluding non-executive directors" if y=="2025" else "Current year",
                    src["download_url"]+"#page=133"])


if __name__=="__main__":
    main()
