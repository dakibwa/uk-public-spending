"""Read row-level expenditure and payment-card CSVs from GOV.UK transparency returns."""
import argparse
import csv
import hashlib
import io
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from urllib.error import HTTPError
from urllib.parse import urlparse

from accounts import attachments
from common import decode_csv, fetch, key, records, table

MATCH = re.compile(r"25[ ,]?000|25k\b|procurement card|purchasing card|payment.card", re.I)
FIELDS = {
    "amount": ["amount", "amount gbp", "gbp amount", "amount in sterling", "amount in sterl ing", "amount sterling", "amount in gbp", "amount paid", "transaction amount", "fin transaction amount", "billed amount", "amount excluding vat", "transaction value", "value", "spend", "gross amount"],
    "transaction_date": ["date", "payment date", "transaction date", "date paid", "date of payment", "posting date", "fin posting date", "invoice date", "expenditure date"],
    "entity": ["entity", "organisation", "organisation name", "departmental entity", "paying entity"],
    "family": ["departmental family", "department family", "department", "department name"],
    "supplier": ["supplier", "supplier name", "merchant", "merchant name", "published merchant name", "mch merchant name", "beneficiary", "vendor name"],
    "expense_type": ["expense type", "expenditure type", "expense category", "category", "merchant category"],
    "expense_area": ["expense area", "expenditure area", "directorate", "cost centre"],
    "transaction_reference": ["transaction number", "transaction no", "transaction reference", "transaction reference number", "fin transaction reference number", "transaction id", "transaction identifier"],
}


def selects(start):
    docs = [r for r in records("govuk-evidence-catalogue.csv.gz")
            if MATCH.search(r["title"])]
    unique = {}
    indexed = set()
    with ThreadPoolExecutor(5) as pool, table("payment-attachment-index.csv.gz",["publication_url","publication_title","publisher_slugs","publication_updated","file_title","attachment_type","media_type","file_url"]) as inventory:
        for files in pool.map(attachments, docs):
            for pub, title, issuer, updated, label, kind, mime, url in files:
                if (pub,url) not in indexed:
                    inventory.writerow([pub,title,issuer,updated,label,kind,mime,url])
                    indexed.add((pub,url))
                filename = PurePosixPath(urlparse(url).path).name
                if updated[:4] < str(start) or not (mime == "text/csv" or filename.lower().endswith(".csv")):
                    continue
                years = re.findall(r"(?<!\d)20[12]\d(?!\d)", label + " " + filename)
                if years and max(map(int, years)) < start:
                    continue
                if not years and not any(int(y) >= start for y in re.findall(r"\b20[12]\d\b", title)):
                    continue
                unique[url] = (url, pub, title, label, issuer)
    return sorted(unique.values())


def read(item):
    url = item[0]
    try:
        path = fetch(url)
    except HTTPError as exc:
        if exc.code not in (404, 410): raise
        return "", f"HTTP {exc.code}", []
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    text = decode_csv(path).replace("\0", "")
    rows = iter(csv.reader(io.StringIO(text, newline="")))
    positions = {}
    for pos, row in enumerate(rows, 1):
        headers = [key(x.replace("Â£", " ").replace("£", " ").replace("\ufeff", "")) for x in row]
        positions = {field: next((headers.index(k) for k in aliases if k in headers), None) for field, aliases in FIELDS.items()}
        if positions["amount"] is not None and positions["transaction_date"] is not None:
            break
        if pos == 40: return digest, "unrecognised header", []
    else:
        return digest, "unrecognised header", []
    result = []
    for n, row in enumerate(rows, pos + 1):
        values = {f: row[i].strip() if i is not None and i < len(row) else "" for f, i in positions.items()}
        raw = values.pop("amount")
        cleaned = raw.replace(",", "").replace("£", "").strip()
        if cleaned.startswith("(") and cleaned.endswith(")"): cleaned = "-" + cleaned[1:-1].strip()
        try:
            amount = Decimal(cleaned)
        except InvalidOperation:
            continue
        if not amount.is_finite() or not re.search(r"\d", values["transaction_date"]): continue
        result.append([n, *values.values(), format(amount,"f"), raw, headers[positions["amount"]], headers[positions["transaction_date"]]])
    return digest, "parsed" if result else "no dated numeric rows", result


def main(start):
    items = selects(start)
    print(f"Checking {len(items):,} payment CSVs", flush=True)
    with ThreadPoolExecutor(4) as pool, table("payment-files.csv.gz",
            ["file_url","publication_url","publication_title","file_title","publisher_slugs","sha256","status","rows_extracted"]) as files, table(
            "public-payments.csv.gz",["file_url","source_row",*[k for k in FIELDS if k != "amount"],"amount_gbp","amount_as_published","source_amount_heading","source_date_heading"]) as out:
        for item, (digest, status, rows) in zip(items, pool.map(read,items)):
            files.writerow([*item,digest,status,len(rows)])
            out.writerows([item[0],*r] for r in rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--since", type=int, default=2025, help="First year referenced by the file title or filename")
    main(p.parse_args().since)
