"""Follow contract value flags through the original buyer's published change notices."""
from urllib.error import HTTPError
from common import api, records, table
from leads import decimal


def review(row):
    ocid,contract_id=row["record_reference"].split("/",1)
    try:
        data=api(row["primary_source"])["records"][0]
    except HTTPError as exc:
        if exc.code not in (404,410):raise
        return [],"source no longer available",""
    releases=data.get("releases",[])
    observed=decimal(row["observed"])
    evidence=[]
    matching=False
    for rel in releases:
        for c in rel.get("contracts",[]):
            if str(c.get("id"))!=contract_id:continue
            url=next((d.get("url") for d in c.get("documents",[]) if d.get("url","").startswith("https://www.find-tender.service.gov.uk/Notice/")),"")
            if not url and rel.get("id"):url="https://www.find-tender.service.gov.uk/Notice/"+rel["id"]
            for field in ["proposedAmendments","amendments"]:
                for amend in c.get(field,[]):
                    val=amend.get("value",{})
                    same=val.get("currency")=="GBP" and decimal(str(val.get("amount","")))==observed
                    matching|=same
                    evidence.append([row["lead_id"],ocid,contract_id,rel.get("id"),rel.get("date"),field,amend.get("id"),
                                val.get("amount"),val.get("currency"),amend.get("rationale"),url])
    assessment="public change notice gives the same value as the reported final cost" if matching else "public change record located; final amount needs reconciliation" if evidence else "no matching amount in the structured change fields inspected"
    return evidence,assessment,max((r.get("date","") for r in releases),default="")


def main():
    with table("contract-change-review.csv",["lead_id","body","contract","reported_contract_gbp","reported_final_gbp","published_change_records",
                "document_check","last_public_notice","source_url"]) as out, table("contract-change-evidence.csv",["lead_id","ocid","contract_id","release_id","publication_date",
                "record_type","change_id","published_change_value","currency","published_rationale","notice_url"]) as changes:
        for r in records("investigation-leads.csv.gz"):
            if r["rule"]!="contract_final_value":continue
            facts,result,last=review(r)
            changes.writerows(facts)
            out.writerow([r["lead_id"],r["body"],r["subject"],r["comparison"],r["observed"],len(facts),result,last,r["primary_source"]])


if __name__=="__main__":
    main()
