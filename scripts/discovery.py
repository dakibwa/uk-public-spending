"""Index official UK releases and data.gov.uk records. Catalogue entries are leads."""
import argparse
import calendar
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urlencode, urljoin

from common import GOV, api, table

SEARCH = GOV + "/api/search.json?"
CKAN = "https://ckan.publishing.service.gov.uk/api/3/action/package_search?"
TYPES = ["transparency", "corporate_report", "national_statistics", "official_statistics",
         "statistical_data_set", "research", "independent_report", "impact_assessment",
         "service_standard_report", "procurement", "algorithmic_transparency_record"]
THEMES = {
    "accounts_budgets": r"annual report|accounts?|budget|expenditure|public spending|spend(?:ing)? (?:over|above|greater|data|control)|25[ ,]?000|25k\b|financial statement|financial performance|unit cost|administration cost|paybill",
    "workforce_pay": r"workforce|headcount|organogram|organisation chart|pay transparency|salary|salaries|pay band|senior staff|sickness absence|staff numbers|staff survey|people survey|trade union facility|pension cost|civil service statistics|overtime|off.payroll",
    "procurement": r"procurement|purchase order|purchasing card|tender|contract(s|or|ing| award| spend| performance| register| notice)|consultanc|contingent labour|prompt payment|payment performance|supplier spend|commercial pipeline",
    "projects_assets": r"major project|megaproject|infrastructure pipeline|project delivery|cost overrun|estate management|government estate|office occupancy|property portfolio|disposal",
    "loss_fraud_audit": r"audit|fraud|overpayment|underpayment|write.off|losses|special payments|irregular expenditure|error and debt|error in the benefit|financial irregularit|qualified account|recoveries|financial redress",
    "delivery_outcomes": r"productivity|efficien|value for money|timeliness|backlog|clearance time|waiting (time|list)|waiting times|processing time|service performance|service standard|service delivery|case(load|work)|outcomes?|throughput|performance indicator|appeals?|complaints?|benchmark|reoffending|attainment|attendance|unit costs?|cost per|targets?|customer satisfaction",
    "administrative_burden": r"administrative burden|red tape|bureaucr|impact assessment|regulatory burden|better regulation|business impact|administrative cost|post.implementation review|civil service reform|simplification|digital transformation|transaction cost|single departmental plan|outcome delivery plan",
    "transparency": r"freedom of information|ministerial (meeting|travel|hospitality)|expenses|government procurement card|transparency return|information request|data quality",
    "grants_subsidies": r"\bgrants?\b|subsid(y|ies)|state aid|business rates relief",
    "local_devolved": r"local government finance|local authorit(y|ies) (revenue|capital|performance)|council spending|regional expenditure|revenue outturn|local government benchmarking",
}
PATTERNS = {k: re.compile(v, re.I) for k, v in THEMES.items()}


def tags(title, kind=""):
    found = [k for k, pattern in PATTERNS.items() if pattern.search(title)]
    intrinsic = {"impact_assessment": "administrative_burden", "procurement": "procurement",
                 "service_standard_report": "delivery_outcomes", "algorithmic_transparency_record": "transparency"}
    if kind in intrinsic and intrinsic[kind] not in found:
        found.append(intrinsic[kind])
    return "|".join(found)


def directory():
    first = api(GOV + "/api/organisations?page=1")
    def page(number):
        return api(GOV + "/api/organisations?" + urlencode({"page": number}))["results"]
    with ThreadPoolExecutor(4) as pool:
        groups = [r for rows in pool.map(page, range(1, first["pages"] + 1)) for r in rows]
    ids = {r["details"]["slug"] for r in groups}
    if len(ids) != len(groups) or len(ids) != first["total"]:
        raise ValueError("Organisation directory moved during pagination")
    with table("government-organisations.csv", ["slug","name","abbreviation","organisation_type","status",
               "closed_date","parent_slugs","successor_slugs","govuk_content_id","source_url"]) as out:
        for r in sorted(groups, key=lambda item: item["details"]["slug"]):
            d = r["details"]
            links = lambda field: "|".join(sorted(o["id"].rsplit("/", 1)[-1] for o in r.get(field, [])))
            out.writerow([d["slug"],r["title"],d["abbreviation"],r["format"],d["govuk_status"],d["closed_at"],
                          links("parent_organisations"),links("superseding_organisations"),d["content_id"],r["web_url"]])


def publications(end):
    periods = []
    for year in range(2010, end.year + 1):
        for month in range(1, 13, 3):
            start = date(year, month, 1)
            if start <= end:
                last = month + 2
                periods.append((start,min(end, date(year,last,calendar.monthrange(year,last)[1]))))
    def quarter(period):
        start, stop = period
        # Date-only bounds in GOV.UK search include the entire end day.
        params = {"filter_content_store_document_type": TYPES, "count": 500,
                  "filter_public_timestamp": f"from:{start},to:{stop}T23:59:59Z",
                  "fields": "title,link,public_timestamp,organisations,content_store_document_type",
                  "order": "public_timestamp"}
        offset = 0
        result = []
        while True:
            page = api(SEARCH + urlencode({**params, "start": offset}, doseq=True))
            for r in page["results"]:
                kind = r.get("content_store_document_type","")
                topic = tags(r["title"],kind)
                if topic:
                    orgs = sorted({o["slug"] for o in r.get("organisations",[]) if o.get("slug")})
                    result.append((r["link"],r["title"],kind,r["public_timestamp"],"|".join(orgs),topic))
            offset += len(page["results"])
            if offset >= page["total"]:
                break
            if not page["results"]:
                raise ValueError(f"Incomplete GOV.UK search for {period}")
        return page["total"], result
    with ThreadPoolExecutor(4) as pool:
        seen = set()
        scanned = 0
        with table("govuk-evidence-catalogue.csv.gz",["publication_url","title","publication_type","last_public_update",
                   "publisher_slugs","topics","content_api_url"]) as out:
            for total, rows in pool.map(quarter, periods):
                scanned += total
                for path, title, kind, stamp, orgs, topics in rows:
                    if path in seen:
                        continue
                    seen.add(path)
                    out.writerow([urljoin(GOV,path),title,kind,stamp,orgs,topics,GOV+"/api/content"+path])
    return scanned, len(seen)


def national_catalogue():
    params = {"rows":500,"fl":"id,name,title,organization,metadata_modified","sort":"id asc"}
    def page(offset):
        return api(CKAN + urlencode({**params,"start":offset}))["result"]
    total = page(0)["count"]
    seen = set()
    matched = 0
    with ThreadPoolExecutor(4) as pool, table("national-data-library-catalogue.csv.gz",
            ["dataset_id","title","publisher","metadata_modified","topics","dataset_url","resources_api_url"]) as out:
        for batch in pool.map(page, range(0,total,500)):
            for r in batch["results"]:
                uid = r["id"]
                if uid in seen:
                    raise ValueError("National catalogue changed during pagination; refresh the cache")
                seen.add(uid)
                topic = tags(r["title"])
                if topic:
                    out.writerow([uid,r["title"],r.get("organization"),r.get("metadata_modified"),topic,
                        "https://www.data.gov.uk/dataset/"+uid+"/"+r["name"],
                        "https://ckan.publishing.service.gov.uk/api/3/action/package_show?id="+uid])
                    matched += 1
    if len(seen) != total:
        raise ValueError(f"National catalogue incomplete: {len(seen)} of {total}")
    return total, matched


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    end = parser.parse_args().as_of
    directory()
    print("Government directory collected", flush=True)
    result = publications(end)
    print("GOV.UK scanned / matched",result,flush=True)
    national = national_catalogue()
    print("National Data Library scanned / matched",national,flush=True)
    with table("discovery-counts.csv",["index","records_scanned","records_matched","publication_cutoff"]) as out:
        out.writerow(["GOV.UK",*result,end])
        out.writerow(["National Data Library",*national,"Live catalogue at collection"])
