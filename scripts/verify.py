"""Check release integrity, published control totals, coverage and screening calculations."""
import argparse
import sqlite3
from pathlib import Path
from common import ROOT
from database import digest


def main(path):
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    def one(sql):return db.execute(sql).fetchone()[0]
    def check(ok,label):
        if not ok: raise ValueError(label)
    for file,h in db.execute("SELECT file,sha256 FROM release_tables"):
        check(digest(ROOT/file)==h,f"File checksum mismatch: {file}")
    check(one("PRAGMA quick_check")=="ok","SQLite integrity")
    count=one("SELECT count(*) FROM government_organisations WHERE organisation_type IN ('Ministerial department','Non-ministerial department','Devolved government') AND status IN ('live','exempt','joining','transitioning')")
    check(one("SELECT count(distinct govuk_slug) FROM department_coverage")==count,"Directory coverage")
    check(one("SELECT count(distinct govuk_slug) FROM department_account_locations")==count,"Accounts location coverage")
    group=db.execute("SELECT employee_wages_gbp,employee_fte,total_staff_cost_gbp,employee_wages_per_employee_fte_gbp FROM national_wealth_fund_staff WHERE financial_year='2025-26'").fetchone()
    check(group==(39471000,315,52355000,125304.76),"Fund staff costs or denominator")
    check(one("SELECT median_gbp FROM national_wealth_fund_pay_quartiles WHERE measure='salary_only' AND financial_year='2025-26'")==90637,"Fund published median")
    stats=dict(db.execute("SELECT metric,value FROM civil_service_grade_pay WHERE as_at='2026-03-31' AND grade='All grades' AND scope='civil_service'"))
    check(stats=={"headcount":557825,"fte":523795,"median_annual_salary_gbp":37820},"Civil Service 2026 national control")
    gb=one("""SELECT sum(nominal_gbp_thousand)/1e6 FROM regional_expenditure WHERE identifiability='ID' AND financial_year='2025-26'
              AND country IN ('ENGLAND','SCOTLAND','WALES','NORTHERN IRELAND')""")
    check(round(gb,1)==992.5,"Treasury identifiable expenditure in UK regions, £bn")
    check(one("SELECT reported_efficiencies_gbp_m FROM departmental_savings WHERE department='TOTAL' AND financial_year='2025-26'")==9192,"Reported efficiency total")
    for prefix in ("procurement_contracts_finder","procurement_find_a_tender"):
        check(one(f"SELECT count(*)=count(DISTINCT ocid) FROM {prefix}_processes"),"Procurement process uniqueness")
    check(one("SELECT count(*) FROM public_payments")==one("SELECT sum(rows_extracted) FROM payment_files"),"Payment file reconciliation")
    check(one("SELECT count(*) FROM monthly_workforce")==one("SELECT sum(CAST(extracted_rows AS INTEGER)) FROM monthly_workforce_files"),"Workforce file reconciliation")
    check(one("SELECT count(*) FROM accounts_pdf_editions WHERE status='matched'")>0,"PDF evidence coverage")
    check(one("SELECT count(*) FROM annual_payroll_benchmarks WHERE months<>12 OR salary_gbp<=0 OR mean_monthly_payroll_fte<=0")==0,"Full-year payroll basis")
    check(one("SELECT count(*) FROM annual_payroll_benchmarks b JOIN payroll_months_for_review r USING (financial_year,reported_parent_key,organisation_key)")==0,"Payroll outlier exclusion")
    check(one("SELECT value FROM benefit_fraud_and_error WHERE source_sheet='Table_1' AND row_label='All Benefits, Fraud' AND column_label='FYE 2026 Estimate (£m)' AND raw_value_unit='GBP'")==6800000000,"Benefit fraud estimate in unscaled GBP")
    check(one("SELECT value FROM illustrative_tax_gap_by_behaviour WHERE behaviour='Criminal attacks' AND financial_year='2024-25' AND unit='GBP billion'")==5,"HMRC illustrative behaviour figure")
    check(one("SELECT count(*) FROM investigation_leads")==one("SELECT sum(CAST(leads AS INTEGER)) FROM investigation_rules"),"Investigation rule reconciliation")
    check(one("SELECT count(*)=count(DISTINCT lead_id) FROM investigation_leads"),"Investigation lead keys")
    check(one("SELECT count(*) FROM contract_change_review")==one("SELECT count(*) FROM investigation_leads WHERE rule='contract_final_value'"),"Contract evidence follow-up")
    check(one("SELECT count(*) FROM investigation_leads WHERE rule='single_bid_lot' AND (CAST(observed AS REAL)<>1 OR CAST(comparison AS REAL)<1000000)")==0,"Single-bid screen")
    print(f"Verified {one('SELECT count(*) FROM release_tables')} source and data tables, source totals and investigation rules.")
    db.close()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("database",type=Path)
    main(p.parse_args().database)
