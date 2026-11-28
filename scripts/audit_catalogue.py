"""Index official public-audit catalogues and locate numeric statements for human review."""
import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup
from common import api, fetch, table

NAO = "https://www.nao.org.uk/wp-json/wp/v2/"
SCOT = "https://audit.scot/sitemap.xml"
PAC = "https://committees-api.parliament.uk/api/"
PAGES = {"Audit Wales": "https://audit.wales/publications", "Northern Ireland Audit Office": "https://www.niauditoffice.gov.uk/publications"}
REGION = {"National Audit Office": "UK central government", "Audit Scotland": "Scotland", "Audit Wales": "Wales",
          "Northern Ireland Audit Office": "Northern Ireland", "Public Accounts Committee": "UK Parliament"}

# Headings and paragraph positions allow a reviewer to check the relationship between a monetary figure
# and the nearby wording. Recording a co-occurrence does not assign the amount to that wording.
CUE = re.compile(r"\b(over[- ]?pay(?:ments?|ing)?|overpaid|over[- ]?charg(?:ed|ing|es?)|over[- ]?bill(?:ed|ing)|"
                 r"duplicate (?:invoices?|payments?)|double (?:charged?|payments?)|paid twice|paid in error|"
                 r"excessive (?:and unfair )?pric(?:es?|ing)|paid (?:more than|too much)|above (?:the )?market (?:price|value)|"
                 r"incorrect (?:payments?|invoices?)|wrongly paid|ineligible payments?|"
                 r"unnecessary (?:payments?|expenditure)|erroneous payments?|unjustified payments?)\b",re.I)
MONEY = re.compile(r"£\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:billion|million|thousand|bn|mn|m|k)\b)?",re.I)
DOCEXT = re.compile(r"\.(?:pdf|xlsx?|ods|csv|docx?)(?:$|[?#])",re.I)
ROW = ["publisher","jurisdiction","source_record_id","record_type","title","title_basis","publication_date","last_modified",
       "source_url","index_url"]
DOC = ["publisher","source_record_id","description","format","document_url","record_url"]
HIT = ["publisher","source_record_id","title","source_url","locator","source_unit","text_sha256","wording_as_published",
       "amounts_in_same_passage","interpretation"]
LOG = ["publisher","coverage_unit","listed_records","text_examined","passages_with_wording_and_amount","coverage_detail"]


def clean(text):
    return " ".join(str(text).split())


def soup(url, parser="lxml"):
    return BeautifulSoup(fetch(url).read_bytes(),parser)


def mentions(publisher, rid, title, url, body):
    result = []
    for n, p in enumerate(body.find_all(["p","li","tr"]),1):
        if p.find(["p","li","tr"]):  # Do not repeat text in nested lists or tables.
            continue
        text = clean(p.get_text(" ",strip=True))
        if len(text)>1800: continue
        cues = list(dict.fromkeys(m.group(0).lower() for m in CUE.finditer(text)))
        amounts = list(dict.fromkeys(clean(m.group(0)) for m in MONEY.finditer(text)))
        if not cues or not amounts: continue
        heading = p.find_previous(re.compile("^h[1-6]$"))
        locator = clean(heading.get_text(" ",strip=True)) if heading else ""
        result.append((publisher,rid,title,url,locator,f"{p.name} at text block {n}",hashlib.sha256(text.encode()).hexdigest(),
                       " | ".join(cues)," | ".join(amounts),"Co-occurrence in one paragraph, list item or table row. Verify the role, currency basis and period of each amount."))
    return result


def record(publisher,rid,typ,title,basis,published,modified,url,index):
    return (publisher,REGION[publisher],rid,typ,title,basis,published,modified,url,index)


def nao():
    publisher="National Audit Office"
    items=[]; docs=[]; hits=[]; log=[]
    for typ in ["report","overview","briefing","insight"]:
        start=len(items); hit_start=len(hits); examined=0
        index=NAO+typ
        page=1
        while True:
            params={"per_page":100,"page":page,"orderby":"id","order":"asc","_fields":"id,title,date,modified,link,content"}
            try: entries=api(index+"?"+urlencode(params))
            except HTTPError as exc:
                if exc.code==400 and page>1 and b"rest_post_invalid_page_number" in exc.read():break
                raise
            for r in entries:
                rid=str(r["id"]); url=r["link"]
                title=BeautifulSoup(r["title"]["rendered"],"lxml").get_text(" ",strip=True)
                items.append(record(publisher,rid,typ,title,"publisher title",r["date"],r["modified"],url,index))
                raw=r.get("content",{}).get("rendered","")
                if not raw.strip():continue
                body=BeautifulSoup(raw,"lxml")
                if body.get_text(strip=True):
                    examined+=1
                    hits.extend(mentions(publisher,rid,title,url,body))
                for a in body.find_all("a",href=True):
                    if DOCEXT.search(a["href"]):
                        docs.append((publisher,rid,clean(a.get_text(" ",strip=True)),urlsplit(a["href"]).path.split(".")[-1].lower(),urljoin(url,a["href"]),url))
            if len(entries)<100:break
            page+=1
        log.append((publisher,typ,len(items)-start,examined,len(hits)-hit_start,"Published WordPress REST records. Text screening covers the API content field; downloads are linked where the field exposes them."))
    return items,docs,hits,log


def scotland():
    publisher="Audit Scotland"
    indices=[t.get_text(strip=True) for t in soup(SCOT,"xml").find_all("loc")]
    items={}
    for u in indices:
        for item in soup(u,"xml").find_all("url"):
            link=item.find("loc").get_text(strip=True)
            path=urlsplit(link).path.rstrip("/")
            if not path.startswith("/publications/") or path=="/publications/search":continue
            slug=path.rsplit("/",1)[-1]
            modified=item.find("lastmod")
            items[link]=record(publisher,slug,"publication",slug.replace("-"," "),"URL slug", "",modified.get_text(strip=True) if modified else "",link,u)
    return list(items.values()),[],[],[(publisher,"publication URLs in all advertised XML sitemaps",len(items),0,0,"English publication paths. The title is derived from the URL. Publication dates and report text require the linked source.")]


def directory(publisher):
    index=PAGES[publisher]
    first=soup(index)
    last=first.select_one("li.pager__item--last a, a[title='Go to last page']")
    if not last:raise ValueError(f"Missing last catalogue page for {publisher}")
    count=int(parse_qs(urlsplit(last["href"]).query)["page"][0])+1
    def read(i):
        page=index if not i else index+"?page="+str(i)
        body=first if not i else soup(page)
        out=[]
        for node in body.select("main article"):
            if publisher=="Audit Wales":
                a=node.select_one('a[href^="/publication/"]'); title=node.select_one("h2"); typ=node.select_one(".card-header span")
            else:
                a=node.select_one("h3 a[href]");title=a;typ=None
            if a is None or title is None:continue
            link=urljoin(index,a["href"]);id_=urlsplit(link).path.rstrip("/").split("/")[-1]
            d=node.find("time")
            out.append(record(publisher,id_,clean(typ.get_text()) if typ else "publication",clean(title.get_text(" ",strip=True)),
                              "publisher listing (can be truncated)",d.get("datetime","") if d else "","",link,page))
        if not out:raise ValueError(f"No records on {page}")
        return out
    with ThreadPoolExecutor(max_workers=4) as pool:
        items={r[8]:r for group in pool.map(read,range(count)) for r in group}
    return list(items.values()),[],[],[(publisher,"all linked catalogue pages",len(items),0,0,f"{count} paginated listing pages. Duplicate publication URLs collapsed. The individual report text is available at the source.")]


def parliament():
    publisher="Public Accounts Committee"; idx=PAC+"Publications?"; items={};docs=[];html_docs=[];hits=[];log=[]
    offset=0
    while True:
        result=api(idx+urlencode({"CommitteeId":127,"Take":100,"Skip":offset}))
        chunk=result["items"]
        if not chunk:break
        for r in chunk:
            rid=str(r["id"]); title=clean(r.get("description") or ""); typ=r["type"]["name"]
            additional=r.get("additionalContentUrl") or ""
            url=PAC+"Publications/"+rid
            if additional.startswith(("http://","https://")):url=additional
            items[rid]=record(publisher,rid,typ,title,"publisher title",r["publicationStartDate"],"",url,idx+"CommitteeId=127")
            if typ=="Report" and urlsplit(additional).hostname=="publications.parliament.uk" and re.search(r"\.html?$",urlsplit(additional).path,re.I):
                html_docs.append((rid,title,additional))
            for d in r.get("documents",[]):
                for f in d.get("files",[]):
                    link=f.get("url") or f"{PAC}Publications/{rid}/Document/{d['documentId']}/{f['fileDataFormat']}"
                    docs.append((publisher,rid,f.get("fileName",""),f.get("format",""),link,url))
        offset+=len(chunk)
        if offset>=result["totalResults"]:break
    def inspect(entry):
        rid,title,url=entry
        try: page=soup(url)
        except HTTPError as e:
            if e.code in (403,404,410):return (0,[])
            raise
        body=page.find("main") or page.body
        if body is None:return (0,[])
        return (1,mentions(publisher,rid,title,url,body))
    examined=0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for yes,rows in pool.map(inspect,html_docs):
            examined+=yes;hits.extend(rows)
    log.append((publisher,"all committee publications in modern API",len(items),examined,len(hits),f"Reports, Treasury responses and correspondence by Committee ID 127. {len(html_docs)} report HTML landing pages selected. Older multipage reports may expose only their contents on that page."))
    arch=PAC+"Committees/127/ArchivedPublicationLinks"
    legacy=api(arch)
    for r in legacy:
        rid="archive-"+str(r["id"])
        items[rid]=record(publisher,rid,"historical session index",r["name"],"publisher title","","",r["url"],arch)
    log.append((publisher,"legacy session links",len(legacy),0,0,"Session indexes for the pre-API archive; each link may contain multiple reports."))
    return list(items.values()),docs,hits,log


def run():
    collect=[nao,scotland,parliament,lambda:directory("Audit Wales"),lambda:directory("Northern Ireland Audit Office")]
    with ThreadPoolExecutor(max_workers=5) as pool:
        batches=list(pool.map(lambda task:task(),collect))
    names=["publications.csv.gz","publication-documents.csv.gz","amount-mentions.csv.gz","catalogue-coverage.csv"]
    for i,(name,header) in enumerate(zip(names,[ROW,DOC,HIT,LOG])):
        rows=sorted(set(row for b in batches for row in b[i]))
        with table("audit-"+name,header) as out:out.writerows(rows)
        print("audit-"+name,len(rows),flush=True)


if __name__=="__main__":
    run()
