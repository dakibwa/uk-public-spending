"""List historical accounts laid before Parliament and locate current department reports."""
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from common import GOV, api, key, records, table
from coverage import TYPES
from pdf_notes import YEAR

TREASURY=GOV+"/government/publications/annual-reports-and-accounts-for-central-government-departments"
EXTRA={
    "home-office":("2025-26","department accounts",GOV+"/government/publications/home-office-annual-report-and-accounts-2025-to-2026"),
    "ofqual":("2025-26","department accounts",GOV+"/government/publications/ofqual-annual-report-2025-to-2026/ofqual-annual-report-and-accounts-2025-to-2026-accessible"),
    "uk-statistics-authority":("2025-26","authority accounts","https://uksa.statisticsauthority.gov.uk/publications/annual-report-and-accounts-2025-2026/"),
    "supreme-court-of-the-united-kingdom":("2025-26","court accounts in annual series","https://www.supremecourt.uk/publication/annual-report"),
    "the-water-services-regulation-authority":("2024-25","authority accounts","https://www.ofwat.gov.uk/publication/water-services-regulation-authority-ofwat-annual-report-and-accounts-2024-25/"),
    "attorney-generals-office":("2025-26","included in HM Procurator General and Treasury Solicitor group","https://assets.publishing.service.gov.uk/media/6a33c7b30bea238415c9a205/HM_Procurator_General_and_Treasury_Solicitor_Annual_Report_and_Account_2025-26.pdf"),
    "the-office-of-the-leader-of-the-house-of-commons":("","administrative costs included in Cabinet Office accounts; parliamentary answer","https://questions-statements.parliament.uk/written-questions/detail/2024-04-16/22079"),
    "office-of-the-leader-of-the-house-of-lords":("","Cabinet Office is the parent department; separate costs unresolved",GOV+"/government/organisations/office-of-the-leader-of-the-house-of-lords"),
    "department-for-business-innovation-science-and-trade":("","established after 2025-26; DBT and DSIT accounts cover predecessor activities",GOV+"/government/organisations/department-for-business-innovation-science-and-trade"),
    "the-scottish-government":("2024-25","consolidated government accounts","https://www.gov.scot/publications/scottish-government-consolidated-accounts-year-ended-31-march-2025/"),
    "northern-ireland-executive":("2024-25","public income and expenditure account; individual departments publish resource accounts","https://www.finance-ni.gov.uk/publications/public-income-and-expenditure-accounts"),
    "welsh-government":("2024-25","consolidated government accounts","https://www.gov.wales/welsh-government-consolidated-annual-accounts"),
}


def historic():
    body=api(GOV+"/api/content"+TREASURY.removeprefix(GOV))["details"]["body"]
    tabs=BeautifulSoup(body,"lxml").find_all("table")
    assert tabs
    with table("treasury-accounts-laid-in-parliament.csv",["financial_year","body_as_printed","laid_date_as_printed","commons_paper","account_url","index_url"]) as out:
        for t in tabs:
            rows=[r.find_all(["th","td"]) for r in t.find_all("tr")]
            years=[c.get_text(strip=True) for c in rows[0]]
            for r in rows[2:]:
                for i in range(1,len(r)-1,2):
                    if i>=len(years) or not re.fullmatch(r"\d\d-\d\d",years[i]):continue
                    a=r[i].find("a",href=True)
                    out.writerow(["20"+years[i],r[0].get_text(" ",strip=True),r[i].get_text(" ",strip=True),r[i+1].get_text(" ",strip=True),
                                  urljoin(TREASURY,a["href"]) if a else "",TREASURY])


def current():
    candidates={}
    for r in records("accounts-files.csv.gz"):
        candidates[r["publication_url"]]=r["publication_title"]
    with table("department-account-locations.csv",["govuk_slug","department","financial_year","relationship","published_title","evidence_url"]) as out:
        for r in records("government-organisations.csv"):
            if r["organisation_type"] not in TYPES or r["status"] not in {"live","joining","exempt","transitioning"}:continue
            slug=r["slug"]
            tokens=[key(x).removeprefix("the ") for x in [r["name"],r["abbreviation"]] if x and x!="Statistics"]
            found={}
            for url,title in candidates.items():
                text=" "+key(title)+" "
                if not ("annual report" in text and "account" in text and any(" "+t+" " in text for t in tokens)):continue
                if re.search(r"pension|trust statement|investigation|consolidated fund account|technical notes|by section|client funds|assurance statement",title,re.I):continue
                for a,b in YEAR.findall(title):
                    if str(int(a)+1).endswith(b) and int(a)>=2023:
                        fy=f"{a}-{(int(a)+1)%100:02}"
                        found.setdefault(fy,[]).append((title,url))
            if not found and slug not in EXTRA:
                out.writerow([slug,r["name"],"","no named accounts located","",r["source_url"]])
            for fy,items in sorted(found.items()):
                for title,url in sorted(set(items)):
                    out.writerow([slug,r["name"],fy,"named report candidate",title,url])
            if slug in EXTRA:
                fy,basis,url=EXTRA[slug]
                out.writerow([slug,r["name"],fy,basis,"",url])


if __name__=="__main__":
    historic()
    current()
