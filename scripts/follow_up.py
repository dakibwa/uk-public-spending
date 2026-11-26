"""Index Treasury progress reports and extract explicit implementation dates and statuses."""
import hashlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from common import GOV, api, fetch, table

COLLECTION = "/government/collections/treasury-minutes-progress-report"
REPORT = re.compile(r"^[\w -]+ Report of Session (?:19|20)\d\d[-–/]\d{2,4}$",re.I)
REC = re.compile(r"^\s*(\d+[a-z]?)\s*[:.)]\s*(?:PAC|Committee) recommendation",re.I)
FACT = re.compile(r"^\s*(?:(original|revised|target|expected|planned|actual)\s+(?:target\s+)?(?:date (?:for|of) implementation|implementation date)|"
                  r"(recommendation (?:fully |partially )?implemented|recommendation no longer (?:relevant|applicable)))\s*[:.–-]?\s*(.*)$",re.I)


def read(doc):
    pub = GOV + doc["base_path"]
    d = api(GOV + "/api/content" + doc["base_path"])
    attachments = [a for a in d.get("details",{}).get("attachments",[]) if a.get("content_type")=="application/pdf"]
    if not attachments: return [pub,doc["title"],"","",0,"no PDF attachment"],[]
    a = min(attachments,key=lambda a:("print" in (a["title"]+a["url"]).lower(),"progress" not in a["title"].lower()))
    url=a["url"]
    path=fetch(url)
    with path.open("rb") as file: digest=hashlib.file_digest(file,"sha256").hexdigest()
    result=subprocess.run(["pdftotext","-layout",str(path),"-"],capture_output=True,check=True)
    pages=result.stdout.decode("utf-8","replace").split("\f")
    rows=[]
    report=body=topic=rec=""
    for page_no,page in enumerate(pages,1):
        lines=[s.strip() for s in page.splitlines() if s.strip()]
        starts=[i for i,v in enumerate(lines[:6]) if REPORT.fullmatch(v)]
        if starts:
            start=starts[0]
            report=lines[start]
            heading=lines[start+1:]
            end=next((i for i,v in enumerate(heading[:9]) if re.match(r"Introduction|Summary",v,re.I)),0)
            body=heading[0] if end>=2 else ""
            topic=" ".join(heading[1:end]) if body else ""
            rec=""
        for line in lines:
            m=REC.match(line)
            if m: rec=m[1]
            m=FACT.match(line)
            if m and report and rec:
                rows.append([pub,doc["title"],report,body,topic,rec,(m[1] or m[2]).lower(),m[3],line,page_no,url+f"#page={page_no}"])
    return [pub,doc["title"],url,digest,len(rows),"parsed" if rows else "no matched status lines"],rows


def main():
    docs=api(GOV+"/api/content"+COLLECTION)["links"]["documents"]
    with ThreadPoolExecutor(3) as pool, table("pac-progress-reports.csv",["publication_url","publication_title","pdf_url","sha256","facts_extracted","status"]) as log, table(
            "pac-recommendation-updates.csv.gz",["publication_url","publication_title","committee_report","lead_as_printed","topic_as_printed",
            "recommendation_number","field","reported_value","printed_status_line","pdf_page","source_url"]) as out:
        for item,rows in pool.map(read,docs):
            log.writerow(item)
            out.writerows(rows)


if __name__=="__main__":
    main()
