# UK public spending evidence

A public dataset for investigating UK government costs, staffing, service delivery and fraud risks. Every investigation lead has a source, a reason to look and a check that could explain it.

**[Download the investigation spreadsheet](https://github.com/dakibwa/uk-public-spending/releases/latest/download/investigation-leads.csv)** · [SQLite database](https://github.com/dakibwa/uk-public-spending/releases/latest/download/uk-public-spending.sqlite.gz) · [All CSV tables](https://github.com/dakibwa/uk-public-spending/releases/latest/download/uk-public-spending-csv.tar.gz) · [Checksums](https://github.com/dakibwa/uk-public-spending/releases/latest/download/SHA256SUMS)

## Coverage in the 26 November 2026 edition

| Evidence | What is in the release |
| --- | --- |
| Government bodies and accounts | 1,273 GOV.UK directory entries, including closed bodies. The coverage table lists all 23 current ministerial departments, 20 non-ministerial departments and three devolved governments. It links to their account locations or explains the reporting boundary. HM Treasury's register adds 324 historical department-year entries. |
| Financial accounts | 12,264 files attached to candidate accounts and annual-report publications, 6,054 financial tables from HTML, and page-linked financial rows from 364 of 379 checked recent PDFs. Separate devolved accounts, Whole of Government Accounts boundary annexes, and five years of National Wealth Fund and UK Infrastructure Bank statements are included. |
| Spending | Five years of detailed Treasury OSCAR records and regional spending, English council revenue outturn, Scottish and Welsh budgets, 204,203 grant award rows, and 867,291 published payment lines from CSVs selected for 2025 onwards. The payments inventory also links historical returns. |
| Pay and staffing | Civil Service headcount, full-time equivalents and median pay by grade for 2019–26, Northern Ireland pay statistics, and 10,986 monthly workforce rows. There are 368 body-years with a full set of usable returns for calculating salary spend per average payroll FTE. |
| Commercial activity | 218,243 Find a Tender and 599,169 Contracts Finder process records from all-time bulk editions. Awards, supplier/buyer records, bid counts, contract terms and disclosed performance incidents are available where published. Both registers can describe the same procurement. |
| Performance and oversight | Service output, inputs and productivity from the ONS, 402 major-project snapshot rows, Freedom of Information timeliness, departmental savings, and 4,177 deadline or status lines extracted from Public Accounts Committee follow-up reports. A catalogue of 16,508 publications from the UK's audit offices and the Public Accounts Committee includes 136 passages that put overpayment or payment-error wording beside an amount. |
| Losses and fraud | NAO losses and special payments, departmental detected/prevented/recovered fraud and error, DWP benefit estimates and confidence intervals, and HMRC tax-gap estimates by behaviour. These series use different boundaries and measurement methods. |

## Investigations

The spreadsheet contains 623 leads in this edition. A repeated payment line can result from an accounting split. A single bid can reflect a specialist market. The spreadsheet gives the underlying rows and what to request next. A review of all 378 repeated-payment groups found every published field identical in 263; `payment_inquiries` gives each group's finding and the record that would settle it, and `payment_inquiry_lines` the lines compared. Lead counts measure the records that passed each screen. Published data coverage and service mix affect any comparison between bodies.

Two examples illustrate the checks.

- **Security Industry Authority.** The Home Office's October 2023 return lists £104,344,051 for the Authority's salary that month. Its audited accounts show £14,749,000 in total wages and salaries for 2023–24. The source return is retained and that body-year is excluded from the derived pay benchmark pending reconciliation. [Monthly return, Data_Sheet row 6](https://assets.publishing.service.gov.uk/media/6560ea853d774100124201c1/Workforce+Information+Month+October+2023+_ODS_.ods) · [Audited accounts, PDF page 115](https://assets.publishing.service.gov.uk/media/6745abed83f3d6d843be96b7/16862___SIA_Annual_Report_2024_241122_FINAL.pdf#page=115)
- **Wealden District Council.** A consultancy contract carried a £150,000 reported value and a £240,000 final value. The council published a change to £240,000 for additional work on local government reorganisation. The review links that notice, so an investigator can test the justification and deliverables. [Change notice](https://www.find-tender.service.gov.uk/Notice/053322-2025) · [Completion notice](https://www.find-tender.service.gov.uk/Notice/047042-2026)

## Use the data

Unzip the SQLite download and open it in DB Browser for SQLite, Python, R or another SQLite client. `release_tables` gives row counts and source file hashes. `release_columns` maps the original CSV headers to SQL column names. The full CSV bundle contains the same tables plus the source manifest.

```sql
SELECT body, subject, reported_contract_gbp, reported_final_gbp, document_check
FROM contract_change_review
JOIN (SELECT lead_id, subject FROM investigation_leads) USING (lead_id)
ORDER BY reported_final_gbp - reported_contract_gbp DESC;

SELECT financial_year, employee_fte, employee_wages_gbp, total_staff_cost_gbp,
       employee_wages_per_employee_fte_gbp
FROM national_wealth_fund_staff ORDER BY financial_year;
```

[Department coverage](data/department-coverage.csv) · [Account locations](data/department-account-locations.csv) · [Table inventory](tables.csv) · [Source manifest](sources.csv) · [Definitions and limits](DATA.md)

## Updates and verification

A Monday 04:23 UTC collection searches GOV.UK and data.gov.uk, refreshes published accounts, workforce and payment returns, parliamentary follow-up, devolved account series and the procurement registers. It reruns all six investigation screens and checks the resulting database before publishing a dated release. The repository's data directory is the November 2026 baseline. Each dated release carries its own CSVs, source list and table hashes. Annual statistical workbooks with edition-specific layouts are pinned until a new edition is mapped. The searchable catalogue surfaces new publications between those updates.

To rebuild the database from a checkout, use Python 3.12, run `python scripts/database.py --gzip` and then `python scripts/verify.py uk-public-spending.sqlite`. Extracting source editions also requires the packages in `requirements.txt` and Poppler's `pdftotext`. The workflow contains the commands for rolling sources. The pinned tables can be regenerated with `releases.py`, `nations.py`, `nwf.py`, `fund_statements.py`, `fraud_estimates.py`, `payment_inquiries.py` and `audit_catalogue.py` in the scripts directory.

Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Individual sources retain their published terms and attributions, including HM Treasury, Cabinet Office, ONS, NAO, PSFA, DWP, HMRC, the devolved administrations, the National Wealth Fund and the original contracting authorities. Procurement bulk editions are supplied by the [Open Contracting Partnership Data Registry](https://data.open-contracting.org/en/).
