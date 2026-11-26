"""Flatten OCP's all-time compiled copies of the two UK procurement registers."""
import gzip
import json
from contextlib import ExitStack
from urllib.parse import quote
from common import asset, pinned, table

SCHEMAS = {
    "processes": ["ocid","last_release_date","buyer_id","buyer","title","method","method_detail","category",
            "cpv","status","above_threshold","estimated_amount","currency","tender_start","tender_end",
            "number_of_tenderers","source_url"],
    "awards": ["ocid","award_id","award_date","status","amount","currency","related_lots","supplier_ids"],
    "contracts": ["ocid","contract_id","award_id","status","status_detail","signed","start_date","end_date","amount",
            "currency","amendment_count","agreed_metric_count","implementation_end_date","final_amount",
            "final_currency","termination_codes","performance_failure_count"],
    "parties": ["ocid","party_id","roles","organisation_name","register_scheme","register_id","region","country",
            "buyer_classification","organisation_scale"],
    "bid-statistics": ["ocid","statistic_id","measure","value","related_lot","date","currency"],
    "performance": ["ocid","contract_id","record_type","record_id","measure","observations_json"],
}


def amounts(container):
    v=container or {}
    return [v.get("amount"),v.get("currency")]


def publish(sid,folder):
    seen=set()
    with ExitStack() as stack:
        writers={k:stack.enter_context(table("procurement/"+folder+"/"+k+".csv.gz",h)) for k,h in SCHEMAS.items()}
        path=asset(pinned()[sid])
        with gzip.open(path,"rt",encoding="utf-8") as file:
            for line in file:
                r=json.loads(line)
                ocid=r["ocid"]
                if ocid in seen:
                    raise ValueError(f"Duplicate compiled process {ocid}")
                seen.add(ocid)
                t=r.get("tender",{})
                buyer=r.get("buyer",{})
                period=t.get("tenderPeriod",{})
                link=("https://www.find-tender.service.gov.uk/api/1.0/ocdsRecordPackages/"+quote(ocid)
                      if folder=="find-a-tender" else "https://www.contractsfinder.service.gov.uk/Published/Notice/records/"+quote(ocid)+".json")
                writers["processes"].writerow([ocid,r.get("date"),buyer.get("id"),buyer.get("name"),t.get("title") or r.get("title"),
                    t.get("procurementMethod"),t.get("procurementMethodDetails"),t.get("mainProcurementCategory"),
                    t.get("classification",{}).get("id"),t.get("status"),t.get("aboveThreshold"),*amounts(t.get("value")),
                    period.get("startDate"),period.get("endDate"),t.get("numberOfTenderers"),link])
                for a in r.get("awards",[]):
                    writers["awards"].writerow([ocid,a.get("id"),a.get("date"),a.get("status"),*amounts(a.get("value")),
                        "|".join(map(str,a.get("relatedLots",[]))),"|".join(str(s.get("id","")) for s in a.get("suppliers",[]))])
                for c in r.get("contracts",[]):
                    impl=c.get("implementation",{})
                    period=c.get("period",{})
                    reasons=c.get("terminationRationaleClassifications",[])
                    if c.get("terminationRationaleClassification"):
                        reasons=[*reasons,c["terminationRationaleClassification"]]
                    codes="|".join(str(x.get("id","")) if isinstance(x,dict) else str(x) for x in reasons)
                    failures=impl.get("performanceFailures",[])
                    writers["contracts"].writerow([ocid,c.get("id"),c.get("awardID"),c.get("status"),c.get("statusDetails"),c.get("dateSigned"),
                        period.get("startDate"),period.get("endDate"),*amounts(c.get("value")),len(c["amendments"]) if "amendments" in c else None,
                        len(c["agreedMetrics"]) if "agreedMetrics" in c else None,impl.get("endDate"),*amounts(impl.get("finalValue")),codes,
                        len(failures) if "performanceFailures" in impl else None])
                    for m in impl.get("metrics",[]):
                        writers["performance"].writerow([ocid,c.get("id"),"observed metric",m.get("id"),m.get("title"),
                            json.dumps(m.get("observations",[]),ensure_ascii=False,separators=(",",":"))])
                    for f in failures:
                        detail={k:f[k] for k in ["period","category","penaltyDate","penaltyValue","penaltyType"] if k in f}
                        writers["performance"].writerow([ocid,c.get("id"),"reported performance failure",f.get("id"),f.get("category"),
                            json.dumps(detail,ensure_ascii=False,separators=(",",":"))])
                for s in r.get("bids",{}).get("statistics",[]):
                    v=s.get("value")
                    writers["bid-statistics"].writerow([ocid,s.get("id"),s.get("measure"),v.get("amount") if isinstance(v,dict) else v,
                        s.get("relatedLot"),s.get("date"),v.get("currency") if isinstance(v,dict) else s.get("currency")])
                for p in r.get("parties",[]):
                    reg=p.get("identifier",{})
                    addr=p.get("address",{})
                    detail=p.get("details",{})
                    types="|".join(str(c.get("id","")) for c in detail.get("classifications",[]) if c.get("scheme") in {"UK_CA_TYPE","TED_CA_TYPE"})
                    writers["parties"].writerow([ocid,p.get("id"),"|".join(p.get("roles",[])),p.get("name"),
                        reg.get("scheme"),reg.get("id"),addr.get("region"),addr.get("countryName"),types,detail.get("scale")])
    print(folder,len(seen),"compiled processes",flush=True)


if __name__=="__main__":
    publish("procurement_fts","find-a-tender")
    publish("procurement_cf","contracts-finder")
