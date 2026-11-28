"""Recheck flagged payment lines against all fields and signed entries in collected returns."""
import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations, zip_longest

from common import decode_csv, fetch, key, records, table
from payments import FIELDS


def source_context(url, file_info, leads):
    path = fetch(url)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != file_info["sha256"]:
            raise ValueError(f"Payment file differs from recorded checksum: {url}")
    rows = list(csv.reader(io.StringIO(decode_csv(path).replace("\0", ""), newline="")))
    for header_pos, header in enumerate(rows[:40], 1):
        headings = [key(c.replace("Â£", "").replace("£", "").replace("\ufeff", "")) for c in header]
        if any(s in headings for s in FIELDS["amount"]) and any(s in headings for s in FIELDS["transaction_date"]):
            break
    else:
        raise ValueError(f"Cannot locate original headings in {url}")

    ref_col = next(headings.index(s) for s in FIELDS["transaction_reference"] if s in headings)
    for lead in leads:
        numbers = [int(v) for v in re.findall(r"\d+", lead["source_location"])]
        original = [rows[n - 1] for n in numbers]
        if len(original) != int(lead["observed"]):
            raise ValueError(f"Source row count changed for {lead['lead_id']}")
        if any(r[ref_col].strip().casefold() != lead["record_reference"] for r in original):
            raise ValueError(f"Original reference mismatch for {lead['lead_id']}")
        differing = []
        for col, values in enumerate(zip_longest(*original, fillvalue="")):
            if len(set(values)) > 1:
                name = headings[col] if col < len(headings) else f"unheaded column {col + 1}"
                differing.append((name, col))
        lead["raw_numbers"] = set(numbers)
        lead["differing"] = "|".join(n for n, _ in differing)
        lead["field_values"] = " | ".join(n + " = " + " / ".join(dict.fromkeys(row[col] if col < len(row) else "" for row in original)) for n, col in differing)
        lead["distinct_raw_lines"] = len({tuple(row) for row in original})
        # Local block comparison requires exact raw rows and at least two transaction references.
        # Retain the pair with the longest contiguous repeated block, stopping before overlap.
        best = (0, "")
        for a, b in combinations(numbers, 2):
            if rows[a - 1] != rows[b - 1]:
                continue
            left = 0
            while a-left-1 > header_pos and left < b-a-1 and rows[a-left-2] == rows[b-left-2]:
                left += 1
            right = 0
            while b+right < len(rows) and left+right+1 < b-a and rows[a+right] == rows[b+right]:
                right += 1
            segment = rows[a-left-1:a+right]
            refs = {r[ref_col].strip() for r in segment if len(r) > ref_col and r[ref_col].strip()}
            if len(refs) >= 2 and len(segment) > best[0]:
                best = (len(segment), f"{a-left}-{a+right} and {b-left}-{b+right}")
        lead["block_length"], lead["block_locations"] = best


def main():
    leads = [r for r in records("investigation-leads.csv.gz") if r["rule"] == "repeated_payment_line"]
    files = {r["file_url"]: r for r in records("payment-files.csv.gz")}
    by_url = defaultdict(list)
    groups = defaultdict(list)
    for lead in leads:
        by_url[lead["primary_source"]].append(lead)
        groups[(key(lead["subject"]), lead["record_reference"])].append(lead)
    for url, subset in by_url.items():
        source_context(url, files[url], subset)

    matching = defaultdict(list)
    origins = {}
    wanted_references = {ref for _, ref in groups}
    for r in records("public-payments.csv.gz"):
        ref = r["transaction_reference"].strip().casefold()
        if ref not in wanted_references:
            continue
        group = (key(r["supplier"]), ref)
        if group not in groups:
            continue
        r["source_row"] = int(r["source_row"])
        r["amount"] = Decimal(r["amount_gbp"])
        matching[group].append(r)
        for lead in groups[group]:
            if r["file_url"] == lead["primary_source"] and r["source_row"] in lead["raw_numbers"]:
                origins[lead["lead_id"]] = r

    overview = ["lead_id","body","supplier","reported_date","transaction_reference","amount_per_line_gbp",
                "original_positive_rows","full_row_variants","differing_source_fields","differing_values_in_row_order",
                "source_rows","exact_duplicate_block_length","exact_duplicate_block_ranges","same_supplier_reference_rows",
                "distinct_dates_same_reference","distinct_amounts_same_reference","same_reference_exact_positive_other_rows",
                "same_reference_exact_negative_rows","same_reference_other_negative_rows","primary_finding","status",
                "record_needed","primary_source","publication_url","primary_file_sha256"]
    evidence = ["lead_id","match","supplier","entity","department_family","transaction_reference","transaction_date",
                "expense_type","expense_area","amount_gbp","source_row","file_url","file_sha256"]
    with table("payment-inquiries.csv", overview) as out, table("payment-inquiry-lines.csv.gz", evidence) as detail:
        for l in sorted(leads, key=lambda v:v["lead_id"]):
            lid = l["lead_id"]
            src = l["primary_source"]
            origin = origins[lid]
            date = l["reported_period_or_update"]
            amount = Decimal(l["comparison"])
            fields = ("entity","family")
            publisher = set(files[src]["publisher_slugs"].split("|"))
            counters = Counter()
            dates = set()
            values = set()
            for r in matching[(key(l["subject"]),l["record_reference"])]:
                file_url = r["file_url"]
                if file_url != src and not publisher.intersection(files[file_url]["publisher_slugs"].split("|")):
                    continue
                if any(key(r[col]) != key(origin[col]) for col in fields):
                    continue
                val = r["amount"]
                if file_url == src and r["source_row"] in l["raw_numbers"]:
                    how = "flagged positive"
                elif val == -amount:
                    how = "equal negative"
                elif val < 0:
                    how = "other negative"
                elif val == amount:
                    how = "other equal positive"
                else:
                    how = "other nonnegative"
                counters[how] += 1
                dates.add(r["transaction_date"])
                values.add(val)
                detail.writerow([lid,how,r["supplier"],r["entity"],r["family"],r["transaction_reference"],
                                 r["transaction_date"],r["expense_type"],r["expense_area"],r["amount_gbp"],
                                 r["source_row"],file_url,files[file_url]["sha256"]])
            if counters["flagged positive"] != len(l["raw_numbers"]):
                raise ValueError(f"Could not relocate every flagged row for {lid}")
            diff = l["differing"]
            if counters["equal negative"]:
                finding = "Equal negative entry under the same supplier and transaction reference"
            elif l["block_length"]:
                finding = "Full source rows also repeat in contiguous blocks containing multiple transaction references"
            elif diff in ("ref", "reference no"):
                finding = "Supplementary reference differs while the screened transaction reference matches"
            elif diff:
                finding = "Additional published fields distinguish the flagged lines"
            elif counters["other negative"]:
                finding = "Full fields match; negative entries of other sizes share this supplier and reference"
            else:
                finding = "All source fields match"
            needed = "Match distinct accounts-payable posting IDs, credit notes and cleared settlements to the invoice or remittance."
            if l["block_length"]:
                needed = "Reconcile both cited CSV blocks to the extraction log and the distinct cleared remittances."
            elif "project code" in diff or "description" in diff or "narrative" in diff:
                needed = "Reconcile the contrasting published line details to the invoice schedule, allocations and cleared amount."
            out.writerow([lid,l["body"],l["subject"],date,l["record_reference"],l["comparison"],len(l["raw_numbers"]),
                          l["distinct_raw_lines"],diff,l["field_values"],"|".join(map(str,sorted(l["raw_numbers"]))),
                          l["block_length"],l["block_locations"],sum(counters.values()),len(dates),len(values),
                          counters["other equal positive"],counters["equal negative"],counters["other negative"],
                          finding,"Settlement unresolved",needed,src,l["secondary_source"],files[src]["sha256"]])


if __name__ == "__main__":
    main()

