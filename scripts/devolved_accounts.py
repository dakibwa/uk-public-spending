"""Catalogue accounts from devolved publications and preserve page-level financial disclosures."""
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from common import fetch, table
from pdf_notes import index

WALES="https://www.gov.wales/welsh-government-consolidated-annual-accounts"
NI="https://www.finance-ni.gov.uk/publications/public-income-and-expenditure-accounts"
SCOT="https://www.gov.scot/publications/scottish-government-consolidated-accounts-year-ended-31-march-2025/documents/"
SCF="https://www.gov.scot/publications/scottish-consolidated-fund-accounts-year-ended-31st-march-2026/documents/"


def links(url):
    s=BeautifulSoup(fetch(url).read_bytes(),"lxml")
    result={}
    for a in s.select("a[href]"):
        name=a.get_text(" ",strip=True)
        href=a["href"]
        if href.startswith("/www.finance-ni.gov.uk/"):href="https:/"+href
        if name:result[urljoin(url,href)]=name
    return result


def documents():
    for page,title in links(WALES).items():
        if not re.fullmatch(r"20\d\d to 20\d\d",title):continue
        for url,label in links(page).items():
            if ".pdf" in url.lower() and "account" in label.lower() and "system statement" not in label.lower():
                yield ("Welsh Government consolidated annual accounts "+title,"welsh-government",page,url)
    for url,title in links(NI).items():
        if ".pdf" in url.lower() and "Public Income and Expenditure Account" in title:
            yield (title.split("Adobe")[0].strip(),"northern-ireland-executive",NI,url)
    for page in [SCOT,SCF]:
        for url,title in links(page).items():
            if ".pdf" in url.lower() and "account" in title.lower():
                yield (title.split("File type")[0].strip(),"the-scottish-government",page,url)


def main():
    items=[dict(zip(["publication_title","publisher_slugs","publication_url","file_url"],r)) for r in documents()]
    with ThreadPoolExecutor(3) as pool, table("devolved-account-editions.csv",["publication_title","publisher_slugs","publication_url","pdf_url","sha256","pdf_pages","status"]) as log, table(
            "devolved-account-financial-rows.csv.gz",["publication_title","publisher_slugs","publication_url","published_row_label","numeric_tokens_in_print_order",
            "unit_labels_on_page","pdf_page","layout_line","source_url"]) as out:
        for row,facts in pool.map(index,items):
            log.writerow(row)
            out.writerows(facts)


if __name__=="__main__":
    main()
