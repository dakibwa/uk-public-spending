# Definitions and coverage

## Match the period and reporting body

GOV.UK slugs and content IDs identify public bodies. Closed bodies retain their separate records and successor links. The department coverage table records named source rows for each current department. A zero means the matching rule linked no rows in that series. Its account publication count includes material published by a sponsor for other bodies. The account locations table distinguishes named report candidates, group accounts, series and offices with unresolved separate costs.

Use the name crosswalk to inspect exact matches and documented aliases. Some source labels remain ambiguous. A department's core, departmental group, pension scheme, arm's-length body and successor may cover different populations. For devolved comparisons the release includes UK regional allocations, devolved budget and outturn lines, NICS pay and a separate directorate and department list. These use different boundaries.

## Financial measures

- OSCAR retains original accounting classifications, budget controls, segments, quarter/month fields and amounts. Use the guidance linked in the source manifest to select the appropriate reporting series and units. Transfers, non-cash measures, estimates and control lines can duplicate an economic flow.
- Treasury regional spending is in nominal GBP thousands. The Treasury's UK identifiable total excludes expenditure labelled outside the UK and non-identifiable spending. English local authority figures retain every populated field, including explicit zero and submission status. The SQLite view `english_council_items` expands the JSON by official item code. Use the dictionary for units. Authority-class estimates and England totals overlap individual returns.
- Scottish and Welsh budget tables include totals and component lines. Scottish tables distinguish budget, autumn revision and outturn. The Welsh detail includes transfers and action subtotals.
- HTML accounts tables preserve cells as JSON. The first item of each cell is its text. Optional following items are tag, rowspan and colspan. The PDF index preserves numeric tokens, nearby unit labels and page numbers. Read the original table to distinguish note numbers, prior-year figures and accounting groups. The documents and linked editions cover more topics than the financial rows selected by the extractor.
- NAO loss examples can be components of the same annual total. Reported departmental efficiencies and other savings are management figures. For procurement, tender estimates, award amounts, framework ceilings, contract values and payments describe different stages. Join procurement using register and OCID, then the relevant award or contract ID. Keep currencies and VAT bases consistent.

## Staff costs and pay

The Civil Service series reports a March snapshot. Survey headcount and FTE are rounded, and some salaries are withheld. Core organisations, department totals and whole-service totals overlap. Monthly returns separately disclose salary, allowances, overtime, performance pay, employer costs and off-payroll costs, subject to each source's template. Empty and labelled suppression cells retain their markers. A zero in a prepopulated return may be a placeholder.

The annual payroll calculation sums twelve months of reported salary, then divides by mean monthly payroll FTE for the same reported body and parent. Conflicting, incomplete or nonpositive returns and flagged monthly outliers are recorded in the coverage file and excluded. The National Wealth Fund calculation uses the audited employee salaries-and-wages line and average direct employee FTE. Its published median comes from the separate fair-pay disclosure, which includes permanent staff, secondees and contractors. An annual cost ratio and the salary of the middle person answer different questions.

## Investigation leads and fraud

The rules table gives each test, its threshold, eligible units, possible explanations and next check. The resulting leads have a stable ID and the evidence needed to reproduce the flag. Repeated-payment tests count distinct candidate groups within one file. Source row numbers identify CSV records, which may span physical lines. Single-bid tests cover named lots with a usable bid count and a qualifying award. Performance failures reflect events reported by the buyer. Payroll screens compare months within a single body-year. Parliamentary deadline screens require comparable original and revised month/year dates in the latest progress report.

The contract-change review checks all final-value flags against live official releases for structured changes and rationales. Narrative documents can contain further explanations. The cash effect of a repeated invoice requires verification against a ledger and bank settlements.

PSFA reports detected, recovered and prevented fraud **and error** outside tax and welfare in the covered departmental series. Its including-COVID and excluding-COVID measures overlap. DWP's benefit overpayment and underpayment estimates apply to Great Britain and retain sampling intervals, methodological notes, revisions and significance markers. The DWP spreadsheet stores monetary cells in pounds even where its display headings say £m. HMRC's behavioural breakdown is illustrative. The total tax gap includes error, non-payment, evasion and other behaviours. These sets cannot be added to one another to estimate government waste.

## Discovery and gaps

The catalogue uses titles and publication types to identify candidate releases. It can miss an account classified as guidance, publications on an external site and files with unfamiliar titles. The Treasury register and explicit account locations supplement it. The payment inventory includes older editions and other file formats. Payment extraction selects eligible CSVs carrying recent years in the attachment name or publication title. File logs show unrecognised layouts, zero matching rows and extraction status. Spreadsheet-only or scanned evidence often requires manual reading. Direct service output, case complexity and local performance data are uneven across bodies. A defensible comparison needs comparable responsibilities, outputs, quality, period and population.
