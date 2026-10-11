# Jalali presentation coverage and test matrix

Contract: database values, document models, APIs, imports, and URLs use Gregorian ISO dates. Only human-facing controls, text, labels, print output, and downloaded files use Jalali dates. A translated label must never be mistaken for Jalali aggregation.

| Surface | Current implementation | Verification | Remaining action |
| --- | --- | --- | --- |
| Desk Date, Datetime, DateRange fields | `public/js/jalali.bundle.js` replaces core field formatters and pickers; the date-only formatter also handles ISO datetime input | Issue Analytics browser check showed Jalali filter dates and a Jalali picker advancing to the next month; no automated browser matrix | Exercise form, child table, DateRange, keyboard entry, timezone, leap-day, and min/max cases |
| Desk list and query-report date cells | Shared client formatters, where Frappe uses them | Not systematically verified | Browser checks for typed Date/Datetime columns, custom formatters, pagination, and printing |
| Standard financial statement periods and charts | Shared `localization/calendar.py` used by six adapted reports | 10 period unit tests; balance-sheet quarterly and six half-year report integration checks | Check every chart/table/export mode and each company's fiscal-year boundary |
| Sales and Purchase Analytics | App-owned subclass replaces weekly, monthly, quarterly buckets and uses company fiscal-year boundaries for annual buckets | Boundary unit tests, including an آبان-start fiscal year; live weekly/monthly/quarterly report/chart checks for both reports | Test transactional totals against nonempty Sales/Purchase sample data and annual transitions |
| Stock Analytics | App-owned adapter changes the period ranges **and** the balance-carrying buckets | Synthetic cross-month stock-balance test; live monthly table/chart check | Test against substantial real stock transactions and reconciliation scenarios |
| Production Analytics | App-owned adapter shares Jalali ranges and groups work-order statuses by those ranges | Synthetic cross-month status test; live monthly table/chart check | Test with real work-order history and weekly/quarterly/yearly views |
| Work Order Summary and Job Card Summary | App-owned adapters retain upstream filters, queries and columns; monthly charts use Jalali buckets | Four focused tests and both installed reports executed with boundary dates | Test nonempty production records and reconcile displayed chart totals |
| Issue Analytics | Upstream query/layout retained; monthly and quarterly Jalali buckets, Saturday weeks, company fiscal-year grouping | Three focused tests and installed report executed with boundary dates | Test nonempty issues and all grouping choices |
| Fixed Asset Register | Upstream asset query/table retained; monthly chart uses Jalali buckets | Two focused tests and installed report executed; site has no assets in the checked window | Test nonempty assets, alternate date fields and fiscal-year filter |
| Exponential Smoothing Forecasting | Upstream demand query, smoothing, table and chart retained; historical lookback and periods use Jalali years/months | Two focused tests and installed Report adapter check | Execute with nonempty sales history and verify forecast totals across month/year boundaries |
| Other ERPNext and Frappe report periods | No common replacement | Inventory found independent production analytics, trends, dashboards, and deferred revenue paths | Audit report-by-report; calculate Gregorian query boundaries from Jalali calendar or company fiscal periods before aggregation |
| Query report CSV and Excel | Export-only conversion of typed Date/Datetime cells and exact ISO filter summaries | Iranian Accounting Ledger CSV and Excel integration checks | Test more report shapes, background exports, and custom columns |
| List/Report Builder CSV and Excel | Export-only conversion of typed Date/Datetime cells | Journal Entry CSV and Excel integration checks | Test selected rows, owner-only permissions, background exports, and reports with child fields |
| Data Export intended for re-import | Unchanged Gregorian interchange file | Not audited | Decide whether it remains machine-format Gregorian or needs a separate Jalali human-readable variant; changing it directly risks breaking round-trip imports |
| Standard document HTML/PDF print body | Print-time `get_formatted` conversion for Date/Datetime fields, including child documents | Standard Journal Entry HTML print checked against unchanged stored date | Generate and inspect PDF and a document with dated child rows |
| Custom HTML/print templates, letters, email | Templates that call `doc.get_formatted` use the print hook; Jinja helpers `date_for_display` and `datetime_for_display` are available for raw values | Helper availability checked; individual templates not audited | Inventory templates and replace raw date output with an explicit Jalali helper |
| Website, portal, and Web Forms | Desk script is not loaded as website script | Open | Provide web-safe controls and test public/authenticated pages without changing API payloads |
| Calendar, Gantt, timeline, and scheduling views | Not covered by the Desk Date control replacement | Open | Adapt visible headers, navigation, event labels, and period queries separately |
| Account Balance Timeline dashboard source | Endpoint override computes Jalali daily/weekly/monthly/quarterly/half/year endpoints before querying GL | Boundary tests and live monthly chart checked | Verify browser dashboard refresh/cache and non-monthly chart views |
| Other dashboard charts outside adapted reports | No shared period adapter | Open | Audit every monthly/quarterly chart source and use Jalali boundaries before grouping |
| Import, database, API, URLs | Gregorian by design | Period and export tests confirm no mutation of model data | Regression-test serialization when each UI surface is added |

Release gate: no user-visible Gregorian dates in an audited surface; monthly aggregates match ordinary Jalali months; fiscal interim reports align to that company's fiscal-year start; VAT/calendar-season reports align to Jalali seasons. All presentation changes must leave stored and API values unchanged.

## Independent period sources found in the installed ERPNext code

- Adapted: Balance Sheet, Profit and Loss Statement, Cash Flow, Gross and Net Profit Report, Financial Ratios, Sales Analytics, Purchase Analytics, Stock Analytics, and Production Analytics.
- Still open: Budget Variance Report; Deferred Revenue and Expense; Sales Partner Target Variance; and other independent dashboard chart sources.
- Budget Variance distributes budget amounts and matches actual GL amounts by Gregorian months. Its allocation and comparison rules need separate financial test cases before conversion to Jalali periods.
- Deferred revenue/expense also uses Gregorian month boundaries to calculate **recognition amounts**, not merely report labels. This is an accounting-policy decision and must not be changed as a display-only fix.

The list above is a static source inventory of obvious period generators, not evidence that every report in every installed app has been checked. New modules and custom reports require the same audit before release.
