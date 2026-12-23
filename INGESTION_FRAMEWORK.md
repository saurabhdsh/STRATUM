# STRATUM AI — Ingestion Framework

The ingestion framework turns arbitrary whitespace-to-pipeline workbooks and CRM exports into canonical, lineage-preserving records. It never assumes sheet names, column names, header positions or layouts.

## Pipeline

```
Data Studio also offers labelled SYNTHETIC sample files (`GET /api/v1/ingestion/samples`). Clicking **Upload sample** profiles the file onto the selected account. Preview and commit stay explicit. Samples are not Humana CRM and are never auto-committed.

upload ─► store (sha256, size/expansion limits, malware-scan hook) ─► read (safe readers) ─► profile ─► proposed mapping
   ─► user corrections (PUT mappings) ─► preview (transform, no writes) ─► commit (atomic) ─► [rollback]
```

| Stage | Code | Behaviour |
|---|---|---|
| Safe read | `app/ingestion/readers.py` | `.xlsx/.xlsm` (read-only, VBA never loaded), `.csv/.tsv`, `.json`. Legacy OLE `.xls/.doc` are refused. Zip-bomb guard (`STRATUM_MAX_ARCHIVE_EXPANSION_RATIO`), cell limit (`STRATUM_MAX_WORKBOOK_CELLS`), size limit (`STRATUM_MAX_UPLOAD_MB`). Merged ranges are expanded. For formulas, cached values are used, and formulas without a cached value are reported |
| Profile | `app/ingestion/profiler.py` | Per sheet: header detection (scored scan of the first 30 rows; supports a group row above the header, i.e. multi-row headers), summary/total-row detection, semantic column classification against `FIELDS` synonyms plus value-kind statistics (each column gets a confidence, a reason and candidate fields), scale hints (e.g. "USD M"), currency hints, and sheet-role inference (`crm_opportunities`, `revenue`, `engagements`, `business_units`, `ignore`). Cross-sheet relationships are detected through shared identifiers |
| Mapping | `PUT /ingestion/jobs/{id}/mappings/{sheet}` | Users change the sheet role, data start row, column → canonical field and scale. Corrections get confidence 1.0 with reason "user correction" and are audited |
| Transform | `app/ingestion/transform.py` | Typed parsing (amounts with scale and currency, dates, qualification, confidence), BU resolution (exact, alias, fuzzy or new; fuzzy and new matches become **low-confidence review items**), practice resolution against the catalog, stage normalisation via `stage_mappings` (the original value is always kept), CRM-ID extraction, row-level duplicate detection, cross-row reconciliation of one opportunity spread over several practice rows, and allocation verification |
| Preview | `POST .../preview` | Stats, issues by type and severity, quarantined rows with reasons, new BUs proposed, and a totals preview over **distinct** opportunities |
| Commit | `POST .../commit` | One transaction. Canonical `crm_opportunities` are keyed by (account, source system, CRM ID). Each snapshot gets `crm_opportunity_snapshots` rows; `opportunity_practice_mappings` is a separate many-to-many table carrying explicit allocations; issues and review queue items are recorded. Committing the same file with the same mapping hash replays idempotently and writes nothing. `replace_existing` replaces a same-date snapshot |
| Rollback | `POST .../rollback` | Atomically removes the job's records. The job and audit history remain |

## Lineage

Every snapshot row, mapping and issue carries `lineage = {document, sheet, row, column}`, and the raw source values are preserved. The row-level reconciliation export (`/pipeline/export.csv`) includes this lineage.

## Issue types (data-quality queue)

`allocation_mismatch, amount_derived_from_allocations, conflicting_allocation, conflicting_amount, conflicting_bu, conflicting_currency, conflicting_name, conflicting_stage, duplicate_practice_mapping, duplicate_row, invalid_date, low_confidence_bu_mapping, low_confidence_practice_mapping, missing_amount, missing_bu, missing_currency, missing_sheet, multiple_snapshot_dates, partial_allocation, snapshot_date_defaulted, stage_qualification_inconsistent, unknown_practice, unmapped_stage, unparseable_amount, unrecognized_qualification, unresolved_crm_id`

Review items (`is_review_item`) appear in Data Studio → Review queue. The resolution actions are `approve_mapping`, `reassign_bu`, `resolve` and `dismiss`. They are audited and reused as organizational knowledge, for example as BU aliases.

## Financial reconciliation rules

- **Amounts.** TCV, ACV, actual revenue, estimates and recognised revenue are kept distinct (`amount_type`). Amounts are `Decimal` with an explicit currency. `amount_status` is one of `actual`, `missing` or `unparseable`, and a missing amount is never treated as 0.
- **Practice splits.** An opportunity mapped to N practices is counted **once** in every total. Practice cells are explicitly labelled non-additive. Explicit practice allocations must reconcile to the opportunity amount; otherwise an `allocation_mismatch` or `partial_allocation` issue is raised.
- **Currencies.** Different currencies are never summed without a dated FX source. Totals are reported per currency.
- **Snapshots.** Snapshots are dated. As-of queries and movement analysis (`/pipeline/movement`) compare snapshots without merging them.
- **Baseline.** The Humana reference baseline (`backend/fixtures/reference_baselines/`) is used **only** by `/pipeline/reconcile` to report discrepancies against computed totals. It is never loaded as data.

## Documents

`app/knowledge/documents.py` handles PDF, DOCX, PPTX, TXT/MD and JSON:
- Text is extracted inert: macros are never run and embedded objects are not executed.
- Text is split into located passages (page, slide or paragraph), and each passage is embedded.
- Every document carries an `access_scope` (`account` or `restricted`), a credibility score and an `is_synthetic` flag.

URL ingestion goes through `app/knowledge/fetch.py`; the SSRF rules are in SECURITY_MODEL.md.

## Verification

`tests/test_phase2_ingestion.py` uses synthetic multi-sheet workbooks to cover:
- noise rows, multi-row headers, merged cells, a missing ID, an exact duplicate row and an unparseable amount;
- idempotent re-import, rollback, low-confidence review, allocations and snapshot movement.
