"""Transcribe the layout of the four primary financial statements in all Fund editions."""
import json
import re
from common import asset, pinned, table
from nwf import page

START = {2022:66, 2023:99, 2024:117, 2025:117, 2026:165}
NAMES = ["comprehensive income","financial position","changes in equity","cash flows"]
END = re.compile(r"^(the (?:notes|financial statements) on pages|notes to (?:the|above)|the notes (?:on|to)|these financial statements|(?:\d+\s+)?(?:nationalwealthfund\.org|ukib\.org)|the accompanying notes)",re.I)


def main():
    sources=pinned()
    with table("national-wealth-fund-statements.csv",["financial_year","statement","source_id","pdf_page","layout_line","cells_in_print_order_json","source_url"]) as out:
        for year,start in START.items():
            s=sources[f"nwf{year}_0"]
            path=asset(s)
            for offset in range(5 if year>=2024 else 4):
                n=start+offset
                name=NAMES[min(offset,3)]
                for line_no,line in enumerate(page(path,n).splitlines(),1):
                    if END.search(line.strip()): break
                    cells=[c for c in re.split(r"\s{2,}",line.strip()) if c]
                    if not cells or line.strip().lower()=="financial statements": continue
                    if line_no==1 and line.strip().lower().startswith("financial statements"):continue
                    if any(t in line.lower() for t in ("www.","annual report and accounts", "uk infrastructure bank annual report")): continue
                    out.writerow([f"{year-1}-{year%100:02}",name,s["source_id"],n,line_no,json.dumps(cells,ensure_ascii=False),s["download_url"]+f"#page={n}"])


if __name__=="__main__":
    main()
