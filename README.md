# Document Validation Lab

Assistant-authored Python demonstration with 30 fictional environmental
sensor maintenance records and separate known truth in `validation.py`.
No real documents, personal data, OCR, language model, network, or
production quality claim. Python 3.10+; standard library only.

```sh
python3 cli.py
python3 -m unittest -v
```

The CLI emits aggregate metrics and status-only rows for the fixed fixture.
Every expected field gets exactly one state: **match** (exact known truth),
**mismatch** (valid but different value), **missing** (no key), **invalid**
(present but fails type or format), or **rejected** (record rejected as a whole).
An explicit null is invalid, not missing. No normalization or imputation is
performed. Documents must be JSON objects below or at 4,096 UTF-8 bytes with
only known keys; malformed JSON, duplicate keys, and non-JSON numbers are
rejected. Field rules cover the sensor ID pattern, ISO calendar date, and a
strict JSON boolean for calibration (not an integer).

The field exact-match denominator is **30 records × 3 expected fields = 90**,
including rejected records. This fixture yields 45 exact matches (50%),
5 mismatches, 5 missing, 5 invalid and 30 rejected fields. Ten documents
are rejected and five are exact at the document level. The rates describe
only these designed cases, not performance on an independent test set.

## Paired regression gate

```sh
python3 cli.py --compare corrected   # exit 0
python3 cli.py --compare degraded    # exit 1; JSON is still emitted
```

Both candidates use the same 30 IDs and 90 expected field slots as the
baseline. The five-by-five matrix counts transitions from baseline row status
to candidate column status, including unchanged states. A move from any
non-match to match is an improvement; a move from match to any non-match is
a regression. The gate fails on *any* regression, regardless of net gain.
The report includes case/field IDs and statuses, not field values.
The comparison API validates unique IDs and typed known truth on both sides,
aligns candidate rows by ID (not input order), and rejects empty batches,
mismatched ID sets, or changed truth before scoring. This prevents reordering
a candidate from concealing a genuine regression or silently labeling a
different document as the same case. The file-import gate still handles
missing records explicitly as described below.

The corrected fixture moves from 45/90 to 90/90 exact matches, with 45
improvements and zero regressions. The degraded fixture still improves to
88/90 overall but loses two formerly exact fields in one record, so it fails.
The candidate records intentionally come from fixture truth to demonstrate
the gate. They are designed examples, not an extraction model or a claim
about accuracy on unseen documents.

## Evaluate a local synthetic candidate

Use a UTF-8 JSON object keyed by fixture IDs S01 through S30. Each value is
a proposed record. Never use real data. This deliberately incomplete file
produces a report and fails the regression gate:

```sh
printf '%s\n' '{"S01":{"sensor_id":"ENV-100","service_date":"2031-05-01","pm25_calibrated":true}}' > trial.json
python3 cli.py --candidate trial.json
```

Input must be a regular file of at most 128 KiB. Invalid UTF-8/JSON,
invalid Unicode text (including escaped lone surrogates), duplicate keys
(at any depth), unknown IDs, or a non-object top level
reject the file (exit 2; no report). Missing IDs appear separately and
count as three missing fields each. Present records follow the baseline
schema rules. All 90 slots remain in the denominator. The import gate requires every expected ID and no formerly exact fields
to regress. Exit 0 passes; exit 1 emits a report but fails the gate.
Reports include only synthetic fixture IDs, statuses, generic diagnostics
and aggregates, not raw values or imported filenames.

## Export inputs for your own extractor

```sh
python3 cli.py --export-sources > sources.json
# Your local extractor reads sources.json and writes candidate.json.
python3 cli.py --candidate candidate.json
```

The versioned export contains the candidate schema and 30 synthetic ID/source
pairs, not known truth, expected statuses, or truth-derived candidate examples.
Each `source` is literal document text inside the outer valid JSON, preserving
deliberate syntax errors and duplicate keys. An extractor should parse each
source independently, produce one candidate value per ID, and avoid guessing
when parsing fails. Use JSON `null` for an unparseable source to preserve its
ID while explicitly rejecting that record. Do not copy malformed text as a
candidate value. The bundled corrected and degraded modes are intentionally
truth-derived gate demonstrations, not inputs to an extractor. The synthetic
truth is still inspectable in source code, so this is not a hidden test set.

### Find which baseline failures changed

Paired reports include `baseline_failure_slices`, grouped by the whole
record's baseline outcome (such as all fields exact, missing, or rejected
for duplicate keys). Each record appears in one group; a partial record
with several kinds of errors gets a combined category. For each group,
read baseline and candidate field status counts alongside the improved
and regressed field totals. Groups are fixed from baseline outcomes, so
candidate failures cannot move or remove cases, and the groups account
for all 90 field slots. The gate is unchanged.

For example, the degraded candidate repairs all 15 slots in the
duplicate-key group, but the all-fields-exact group shows two regressions.
The group counts are small synthetic examples, not independent performance
estimates.
