# Caveats

1. **An unsupported code is not fraud.** OIG found that the medical records did not support the code. Intent is a
   separate legal question. OIG notes that many errors are real conditions coded at the wrong status, e.g. a history of
   stroke coded as an acute stroke.
2. **Not an MA-wide error rate.** OIG selected these codes by data mining because they were likely to be miscoded, and
   sampled within those groups. The pooled 7,895 of 10,322 describes OIG's samples only.
3. **Headline rates are not comparable across plans.** Each audit tested a different mix of high-risk groups (from 1 to
   11), and the groups' rates differ widely: acute stroke and breast cancer run near 100%, major depressive disorder and
   vascular claudication far lower. The site sorts by issue date, never by rate.
4. **Different sample designs.** Essence (A-07-17-01170) and Coventry H2663 (A-07-17-01173) used judgmental
   (non-statistical) selections; in Coventry's case OIG relied on the plan's own coding review for 240 of 275
   enrollee-years. Most later audits used stratified random samples, some with a non-statistical stratum for
   "potentially mis-keyed" codes. The national stroke audit (A-02-23-01020) samples enrollees across 63 MA
   organizations.
5. **Money is as stated and never summed.** Estimates are mostly the lower limit of a two-sided 90% confidence
   interval; the national audit's $461,958,186 is a point estimate. After CMS's 2023 rule (88 Fed. Reg. 6643),
   extrapolated recovery is limited to payment years 2018 onward, so several refunds differ from the estimate. Older
   reports' brief-page figures are rounded ("$14.5 million"); the row quotes that sentence. Where records supported a
   less severe HCC in the same group, OIG credited it (net overpayment).
6. **Recommendation status is OIG's, on 2026-12-22**, read from each report page. "Open" or "Closed" says nothing about
   money recovered, and nothing in this ledger reports repayment.
7. **Plan responses are summarized by rule** (agreed / disagreed / disagreed in part / concurred in part) from one
   sentence of the report, which is quoted in full beside the label. Read the quote, not the label.
8. **Toolkit reconciliation.** Filter (a), reports issued by 2023-11-30, matches the toolkit exactly. Filter (b),
   payment years ≤ 2019, does not, because it admits 12 reports issued after November 2023; `data/reconciliation.csv`
   shows that removing them restores the exact figure. The toolkit's footnote 2 says its audits span payment years
   2013–2019, but the reports issued by 2023-11-30 cover 2013–2018. That is reported, not resolved.
9. **Scope is a rule, applied to each report's own Objective and sample design.** Fifteen candidates were read and
   excluded (`data/related.csv`), including eight 2021–2024 audits of 200 enrollees with any HCC, which test diagnosis
   codes in general rather than high-risk groups. A broader definition would add them.
10. **Not yet issued.** OIG's work plan lists four active audits in these series with no report yet (A-06-24-05002,
    A-02-24-01019, OAS-25-04-152, and OAS-26-04-139 in a new series announced 2026-12-10). The ledger is complete for reports in OIG's listing on 2026-12-22.
11. **Extraction.** 38 reports were extracted by rule and 4 by hand from cited pages. A random sample of 3 automatic rows
    was checked against the PDFs. A text-extraction artefact could still mis-read a figure that happens to keep its
    report's sum intact; every group row cites its page so it can be checked.
