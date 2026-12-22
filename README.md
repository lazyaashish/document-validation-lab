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
