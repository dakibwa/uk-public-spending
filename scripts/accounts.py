"""Inventory annual accounts and extract financial tables from GOV.UK HTML editions."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from common import GOV, api, records, table

ACCOUNT = re.compile(r"annual reports?|annual accounts?|financial (?:statements|accounts)|(?:resource|trading|trust|fund|appropriation|consolidated|departmental) accounts?\b|statement of accounts|accounts (?:for the year|20\d\d)|whole of government accounts",re.I)
TOPICS = {
    "employee_costs":r"wages and salaries|salaries and wages|social security costs|staff costs|pension contributions|employment costs|employee costs",
    "workforce":r"full.time equivalents?|average (?:number|monthly number) of|permanently employed staff|staff numbers",
    "losses":r"special payments|constructive losses|fruitless payments|losses statement|claims abandoned|cash losses|total losses|debt write.off",
    "spending":r"operating expenditure|operating costs|operating expenses|administration costs|staff expenditure|other expenditure|total expenditure|cost of sales",
    "balance_sheet":r"total assets|total liabilities|net assets|non.current assets|cash and cash equivalents|retained earnings|financial assets",
    "income":r"net operating (?:cost|income)|total income|net interest income|comprehensive (?:net expenditure|income)|profit before tax|surplus for the year",
    "cash_flow":r"net cash (?:flow|from|requirement|used)|cash flow from|investing activities|financing activities",
    "budget":r"departmental expenditure limit|annually managed expenditure|supply outturn|resource outturn|net resource|annual managed expenditure",
    "commercial":r"consultancy|contingent labour|contractor costs|procurement expenditure|lease liabilities",
    "risk_and_recovery":r"credit loss|fraud and error|debt recover|impairment loss|bad debts|provisions for liabilities",
}
MATCH = {k:re.compile(v,re.I) for k,v in TOPICS.items()}


def attachments(doc):
    page = api(doc["content_api_url"])
    out = []
    for a in page.get("details",{}).get("attachments",[]):
        url = urljoin(GOV,a.get("url",""))
        if urlparse(url).scheme not in {"http","https"}:
            continue
        out.append((doc["publication_url"],doc["title"],doc["publisher_slugs"],doc["last_public_update"],
                    a.get("title",""),a.get("attachment_type",""),a.get("content_type",""),url))
    return out


def tables(url):
    parsed = urlparse(url)
    data = api(GOV+"/api/content"+parsed.path)
    body = data.get("details",{}).get("body","")
    if not isinstance(body,str):
        return []
    soup = BeautifulSoup(body,"lxml")
    result = []
    for ordinal,t in enumerate(soup.find_all("table"),1):
        heading = t.find_previous(["h2","h3","h4","h5"])
        caption = t.find("caption")
        title = (caption or heading).get_text(" ",strip=True) if caption or heading else ""
        rows = []
        labels = []
        for row in t.select("tr"):
            cells = row.find_all(["th","td"],recursive=False)
            if not cells:
                continue
            values = []
            for c in cells:
                value = " ".join(c.stripped_strings).strip()
                token = [value]
                if c.name=="th" or c.has_attr("rowspan") or c.has_attr("colspan"):
                    token += [c.name,int(c.get("rowspan",1)),int(c.get("colspan",1))]
                values.append(token)
            rows.append(values)
            labels.append(values[0][0])
            if len(rows) <= 3:
                labels.extend(v[0] for v in values[1:])
        context = title+" "+" ".join(labels)
        topics = "|".join(k for k,p in MATCH.items() if p.search(context))
        if not topics or not any(re.search(r"\d",c[0]) for row in rows[1:] for c in row[1:]):
            continue
        result.append([ordinal,title,topics,len(rows),url+"#"+heading["id"] if heading and heading.get("id") else url,
                       json.dumps(rows,ensure_ascii=False,separators=(",",":"))])
    return result


def main():
    docs=[r for r in records("govuk-evidence-catalogue.csv.gz") if ACCOUNT.search(r["title"])]
    html = {}
    with ThreadPoolExecutor(5) as pool, table("accounts-files.csv.gz",
            ["publication_url","publication_title","publisher_slugs","publication_updated","file_title","attachment_type","media_type","file_url"]) as out:
        for group in pool.map(attachments,docs):
            out.writerows(group)
            for item in group:
                url=item[-1]
                if item[5]=="html" and url.startswith(GOV+"/government/"):
                    html.setdefault(url,item)
    print(f"{len(docs):,} candidate publications; {len(html):,} HTML editions",flush=True)
    with ThreadPoolExecutor(4) as pool, table("accounts-financial-tables.csv.gz",
            ["publication_title","publisher_slugs","publication_url","html_url","table_number","heading","topics",
             "row_count","source_url","cells_json"]) as out:
        for url,rows in zip(html,pool.map(tables,html)):
            item=html[url]
            for row in rows:
                out.writerow([item[1],item[2],item[0],url,*row])


if __name__=="__main__":
    main()
