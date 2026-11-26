"""Build reproducible investigation leads. Each row points to the underlying observations."""
import calendar
import hashlib
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from itertools import groupby

from common import key, records, table

RULES = {
    "repeated_payment_line": ("Repeated published payment line", "Within a single file, at least two positive rows of £25,000 or more match on entity, supplier, date, transaction reference, expense type, expense area and amount. An equal negative line suppresses the match.",
        "Accounting allocations, repeated disclosure, or multiple deliveries billed at the same price.", "Obtain the invoice, purchase order, accounts-payable line IDs, credit notes and settlement records. Establish how many payments actually cleared."),
    "contract_final_value": ("Reported final contract value above reported contract value", "Both values in GBP, contract value at least £100,000, difference at least £50,000 and at least 25%.",
        "Authorised extension, changed specification, VAT basis or an amended contract value.", "Read the original award, modification notices and termination notice. Reconcile scope, VAT and final invoices."),
    "single_bid_lot": ("One bid on an openly competed high-value award", "Published bid statistics show exactly one bid for a named lot in an open process. An active GBP award of at least £1m names that lot alone.",
        "A specialist market, location or timetable may limit participation.", "Inspect the lot specification, advertising period, bids received, rejected bids and comparable procurements."),
    "reported_contract_failure": ("Buyer reported a contract performance failure", "A public Find a Tender implementation record contains a performanceFailures entry.",
        "The reported issue may have been remedied or subject to an agreed recovery plan.", "Read the notice, check the failure period and remedy, and look for later corrections, penalties or settlement."),
    "payroll_outlier": ("Monthly salary per payroll FTE differs sharply from the same year's median", "Twelve usable monthly returns are available. One month is above three times or below one third of the body's median monthly salary per FTE.",
        "Back pay, restructuring, a reporting-unit mistake or an unusual posting month.", "Check the source cell, pay runs, later corrections and audited annual wages. Reconcile the workforce boundary."),
    "pac_target_revised": ("Implementation target moved by at least one year", "In the latest Treasury progress report, the same recommendation has original and revised implementation months at least 12 months apart.",
        "A justified change of scope, legislation, dependencies or a formally agreed revised timetable.", "Obtain the action plan, accountable owner, most recent delivery evidence and committee follow-up."),
}


def decimal(value):
    try: n=Decimal(value)
    except (InvalidOperation,TypeError):return None
    return n if n.is_finite() else None


def payments(emit,screen):
    metadata={r["file_url"]:r for r in records("payment-files.csv.gz")}
    for url,rows in groupby(records("public-payments.csv.gz"),lambda r:r["file_url"]):
        groups=defaultdict(list)
        credits=set()
        for r in rows:
            val=decimal(r["amount_gbp"])
            ref=r["transaction_reference"].strip().casefold()
            supp=key(r["supplier"])
            if not val or abs(val)<25000 or len(ref)<4 or not re.search(r"\d",ref) or ref in {"0000","00000","000000"}:continue
            if not supp or any(k in supp for k in ["redact","withheld","various","multiple suppliers"]):continue
            group=(r["entity"].strip().casefold(),r["family"].strip().casefold(),supp,r["transaction_date"].strip(),ref,
                   r["expense_type"].strip().casefold(),r["expense_area"].strip().casefold(),abs(val))
            if val<0:
                credits.add(group)
                continue
            groups[group].append((r["source_row"],r["supplier"],r["entity"] or r["family"] or metadata[url]["publisher_slugs"]))
        screen["repeated_payment_line"]+=len(groups)
        for group,hits in groups.items():
            if len(hits)<2 or group in credits:continue
            row,supplier,body=hits[0]
            ref=group[4]
            emit("repeated_payment_line",body,group[3],supplier,ref,len(hits),group[-1],"matching rows; GBP per row",url,
                 metadata[url]["publication_url"],"CSV records "+", ".join(h[0] for h in hits))


def procurement(emit,screen):
    root="procurement/find-a-tender/"
    flags=defaultdict(list)
    for c in records(root+"contracts.csv.gz"):
        a,b=decimal(c["amount"]),decimal(c["final_amount"])
        if c["currency"]!=c["final_currency"] or c["currency"]!="GBP" or a is None or b is None or a<100000:continue
        screen["contract_final_value"]+=1
        if b-a>=50000 and b>=a*Decimal("1.25"):
            flags[c["ocid"]].append(("contract_final_value",c["contract_id"],b,a,"GBP","contract and implementation.finalValue"))
    bids=defaultdict(set)
    for r in records(root+"bid-statistics.csv.gz"):
        if r["measure"]=="bids" and r["related_lot"]:
            bids[r["ocid"],r["related_lot"]].add(r["value"])
    for a in records(root+"awards.csv.gz"):
        lot=a["related_lots"]
        val=decimal(a["amount"])
        if a["currency"]!="GBP" or a["status"]!="active" or val is None or val<1000000 or not lot or "|" in lot:continue
        bid=bids.get((a["ocid"],lot),set())
        if len(bid)!=1:continue
        n=decimal(next(iter(bid)))
        if n is None:continue
        # Count eligible open awards after checking the process method below.
        flags[a["ocid"]].append(("single_bid_lot",a["award_id"],n,val,"bids; GBP awarded","award "+a["award_id"]+"; lot "+lot))
    for r in records(root+"performance.csv.gz"):
        if r["record_type"]=="reported performance failure":
            flags[r["ocid"]].append(("reported_contract_failure",r["contract_id"]+"/"+r["record_id"],r["measure"],"","published category","contract "+r["contract_id"]+"; failure record "+r["record_id"]))
    for p in records(root+"processes.csv.gz"):
        for rule,ref,observed,comparison,unit,where in flags.get(p["ocid"],[]):
            if rule=="single_bid_lot":
                if p["method"]!="open": continue
                screen[rule]+=1
                if observed!=1:continue
            if rule=="reported_contract_failure":screen[rule]+=1
            emit(rule,p["buyer"],p["last_release_date"],p["title"],p["ocid"]+"/"+ref,observed,comparison,unit,p["source_url"],"",where)


def dates_and_pay(emit,screen):
    for r in records("annual-payroll-coverage.csv"):
        if r["status"] in {"eligible","monthly pay per FTE needs review"}:screen["payroll_outlier"]+=12
    for r in records("payroll-months-for-review.csv"):
        where=r["source_files"].split("|")
        emit("payroll_outlier",r["organisation_key"],r["month"],"Salary divided by payroll FTE",r["reported_parent_key"],
             r["month_salary_per_fte_gbp"],r["median_month_salary_per_fte_gbp"],"GBP per FTE per month",where[0],where[1] if len(where)>1 else "","monthly-workforce.csv.gz; month and organisation")
    report=next(records("pac-progress-reports.csv"))["publication_url"]
    pairs=defaultdict(lambda:defaultdict(list))
    for r in records("pac-recommendation-updates.csv.gz"):
        if r["publication_url"]==report and r["field"] in {"original","revised"} and r["lead_as_printed"] and r["topic_as_printed"]:
            pairs[r["committee_report"],r["lead_as_printed"],r["topic_as_printed"],r["recommendation_number"]][r["field"]].append(r)
    months={x.lower():i for i,x in enumerate(calendar.month_name) if i}
    for (session,body,topic,num),fields in pairs.items():
        if len(fields["original"])!=1 or len(fields["revised"])!=1:continue
        a,b=fields["original"][0],fields["revised"][0]
        m=[re.fullmatch(r"([A-Za-z]+) (20\d\d)\.?",v["reported_value"].strip()) for v in [a,b]]
        if not all(v and v[1].lower() in months for v in m):continue
        screen["pac_target_revised"]+=1
        t=[int(v[2])*12+months[v[1].lower()] for v in m]
        if t[1]-t[0]>=12:
            emit("pac_target_revised",body,b["publication_title"],topic,session+"; recommendation "+num,b["reported_value"],a["reported_value"],
                 "revised and original target months",b["source_url"],a["source_url"],"Treasury progress report")


def main():
    screen=Counter()
    counts=Counter()
    seen=set()
    with table("investigation-leads.csv.gz",["lead_id","rule","body","reported_period_or_update","subject","record_reference","observed","comparison",
               "units","primary_source","secondary_source","source_location"]) as out:
        def emit(rule,body,period,subject,ref,observed,comparison,units,source,second,where):
            stable="\x1f".join(map(str,[rule,body,period,ref,source,where]))
            lead_id=hashlib.sha256(stable.encode()).hexdigest()[:20]
            if lead_id in seen:return
            seen.add(lead_id)
            counts[rule]+=1
            out.writerow([lead_id,rule,body,period,subject,ref,observed,comparison,units,source,second,where])
        dates_and_pay(emit,screen)
        procurement(emit,screen)
        payments(emit,screen)
    with table("investigation-rules.csv",["rule","title","screen","alternative_explanations","next_check","eligible_units","leads"]) as out:
        for rule,values in RULES.items():out.writerow([rule,*values,screen[rule],counts[rule]])


if __name__=="__main__":
    main()
