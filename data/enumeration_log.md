# Enumeration log

Every candidate report came from OIG's own listing, `https://oig.hhs.gov/reports/all/` (server-rendered, 20 cards per
page), or from OIG's own work-plan series pages. Nothing was found by guessing report numbers. All responses are
cached under `cache/` (not published); `tools/fetch_index.py` rebuilds it at 1 request/second.

## 1. Filters, read from the listing page's own HTML (2026-12-22)

| control | name | values found in the HTML |
|---|---|---|
| `<select>` | `hhs-agency` | `all` + 31 agencies, including `CMS` |
| `<select>` | `issue-date` | `all`, `30`, `60`, `90`, `custom` (custom uses inputs `from_date-` and `to_date-`, mm/dd/yyyy) |
| checkbox | `report-type` | `Audit`, `Evaluation`, `SAR`, `TMC`, `HCFAC`, `Top Unimp. Recs`, `FOIA`, `Medicaid Integrity`, `Additional Reports`, `Partnerships` |
| checkbox | `issue-area` | 22 values, including `managed-care` |
| text | `search` / `query` | **not used.** The plan's test showed `query` is ignored server-side, so a text search can never be evidence of absence |

Each filter acts server-side (page counts on 2026-12-22):

| query string | pages |
|---|---|
| (none) | 402 |
| `report-type=Audit` | 293 |
| `hhs-agency=CMS` | 274 |
| `hhs-agency=CMS&report-type=Audit` | 216 |
| `hhs-agency=CMS&report-type=Audit&issue-area=managed-care` | 9 |
| `hhs-agency=CMS&report-type=Audit&issue-date=custom&from_date-=01/01/2021&to_date-=12/31/2021` | 6 |

## 2. Null controls

| control | fixed in advance? | expected | got | verdict |
|---|---|---|---|---|
| `hhs-agency=CMS`, custom range 01/01/1990–12/31/1990 | **yes** (PLAN.md, change 5) | 0 | **15 cards** (OEI reports dated 1990, e.g. OEI-01-89-89160, 12/27/1990) | **FAILED as specified.** The listing is correct: OIG's archive does hold 1990 CMS-era (HCFA) evaluations. The defect is in the control's specification, which assumed the archive starts later. The control still shows that the date filter acts (15 cards against 274 pages unfiltered). It is recorded as failed and not re-specified |
| `hhs-agency=CMS`, custom range 01/01/1970–12/31/1979 | added after the first failed, as a *supplementary* null | 0 | 0 | pass |
| `hhs-agency=CMS&report-type=Audit`, custom range 2030 | supplementary | 0 | 0 | pass |
| `hhs-agency=ZZZZ` (not an option in the select) | supplementary | 0 | 0 | pass |

The supplementary nulls do not replace the failed control. They show that the instrument can return nothing when
nothing is there, which the pre-registered control was meant to show.

## 3. Primary path: every Audit-type report

`report-type=Audit`, all agencies, every page (all agencies rather than CMS only, so that an MA audit tagged with
another agency is not missed). Output: `data/index_audit_all.csv` (not published; regenerable).

Result (2026-12-22): 293 pages, **5,856 cards, 5,856 distinct report paths**; every page returned cards (the crawler
stops rather than treating an empty page as absence).

## 4. Known-answer controls (fixed in advance)

| control | expected | got | verdict |
|---|---|---|---|
| A-07-20-01198, MediGold (H3668) | present | present, issued 02/16/2024, agency CMS | pass |
| A-02-22-01001, Humana Health Plan (H2649) | present | present, issued 09/23/2024, agency CMS | pass |
| a pre-2019 report from the series, *if one exists* | present if it exists | **none exists**: the earliest report of this design in the listing is A-07-17-01170 (Essence, 04/30/2019). Older reports *are* indexed: the four 2012 "Risk Adjustment Data Validation" audits (e.g. A-06-09-00012, 05/30/2012), the 2013 CIGNA Arizona and Bravo audits, and reports back to 1990 | the listing covers the old `/oas/reports/regionN/` era; no pre-2019 member of the series exists to test |
| A-07-23-01213, the toolkit | present | present, issued 12/14/2023 | pass |
| A-02-23-01020, national acute-stroke audit | present | present, issued 05/28/2026 | pass |

## 5. Candidate screen (titles are used only to choose what to read, never to decide scope)

From the 5,856 audits: a title containing "diagnos" together with "Medicare Advantage" (or the two early title forms
"Some Diagnosis Codes …" and "… Submitted Many Diagnoses …"), every "Risk Adjustment Data Validation" title, the
national stroke audit, the traditional-Medicare stroke audit (A-07-17-01176, read to classify) and the toolkit:
**58 candidates** (`data/candidates.csv`). Titles were also listed for "Medicare Advantage", "Part C", "managed care
organization", "unsupported", "stroke", "toolkit" and other high-risk-group words without "diagnos". None was an MA
diagnosis-code audit: the matches were adjusted-community-rate reviews, capitation and Medicaid MCO audits.
Scope is then decided from each report's Objective section and sample design (`data/audits.csv` →
`inclusion_reason`; excluded candidates in `data/related.csv`).

## 6. Second paths

| path | result | agreement with the primary path |
|---|---|---|
| Listing filter `issue-area=managed-care&report-type=Audit` (all pages) | 162 audits, 51 with "diagnos" in the title | the same 51 candidate reports. One difference: the toolkit is not tagged managed-care. No report was found only by this path |
| OIG work-plan series **W-00-24-35079** ("Targeted Review of Documentation Supporting Specific Diagnosis Codes") | 11 report numbers listed | all 11 in the primary path |
| work-plan series **SRS-A-25-017** ("Medicare Part C Audits of Documentation Supporting Specific Diagnosis Codes") | 3 completed (A-05-24-00010, A-07-24-01214, A-07-24-01215) + **2 active, unpublished: A-06-24-05002 (announced 2024-01-29), A-02-24-01019 (announced 2024-09-11)** | the 3 completed are in the primary path; the 2 active ones have no report yet and are out of scope until issued |
| work-plan series **SRS-A-25-021** ("Nationwide Audits of Medicare Part C High-Risk Diagnosis Codes") | 1 completed (A-02-23-01020) + **1 active: OAS-25-04-152 (announced 2025-10-07)** | the completed one is in the primary path |
| work-plan series **SRS-A-27-004** ("Compliance Audits of Medicare Advantage Risk Adjustment Data That MA Organizations Submitted to CMS"), found 2026-12-22 during a later novelty search, fetched from the URL the search returned | **1 active: OAS-26-04-139 (announced 2026-12-10)**, est. completion FY2029 | no report yet; out of scope until issued |
| `site:oig.hhs.gov` search for the exact series title (WebSearch, standard) | Independent Health, Triple-S, Humana H2649, Aetna H5521, HealthAssurance, plus work-plan pages | all in the primary path. A search result is a pointer, never evidence of absence |
| recommendation-tracker data | see `audits.csv` → `rec_status` and the method page | |
| the toolkit's own references | dropped: the toolkit has no audit list (REVIEW.md, finding 3) | |
