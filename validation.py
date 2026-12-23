"""Assistant-authored evaluation of synthetic JSON service records."""
import json
import os
import stat
import re
from collections import Counter
from datetime import date

FIELDS = ("sensor_id", "service_date", "pm25_calibrated")
MAX_BYTES = 4096


class Rejected(ValueError):
    """Record cannot be interpreted safely."""


def unique_object(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise Rejected("duplicate key")
        result[key] = value
    return result


def reject_constant(_):
    raise Rejected("non-JSON number")


def valid(field, value):
    if field == "pm25_calibrated":
        return type(value) is bool
    if not isinstance(value,str):
        return False
    if field == "sensor_id":
        return re.fullmatch(r"ENV-[0-9]{3}",value) is not None
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value) is None:
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def score_document(raw, truth):
    try:
        if len(raw.encode("utf-8")) > MAX_BYTES:
            raise Rejected("record exceeds byte limit")
        record = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)
        if not isinstance(record,dict):
            raise Rejected("record must be an object")
        if set(record) - set(FIELDS):
            raise Rejected("unexpected field")
    except Rejected as exc:
        return {field:"rejected" for field in FIELDS},str(exc)
    except (ValueError, RecursionError):
        return {field:"rejected" for field in FIELDS},"malformed JSON"
    states = {}
    for field in FIELDS:
        if field not in record:
            states[field] = "missing"
        elif not valid(field, record[field]):
            states[field] = "invalid"
        else:
            states[field] = "match" if record[field] == truth[field] else "mismatch"
    return states,None


def fixtures():
    """30 known-truth records in six repeating cases."""
    for i in range(30):
        truth = {"sensor_id":f"ENV-{100+i}", "service_date":f"2031-05-{i % 28 + 1:02d}",
                 "pm25_calibrated":i % 2 == 0}
        raw = dict(truth)
        case = i % 6
        if case == 1:
            raw["sensor_id"] = "ENV-999"
        elif case == 2:
            del raw["service_date"]
        elif case == 3:
            raw["pm25_calibrated"] = 1
        source = json.dumps(raw)
        if case == 4:
            source = source[:-1]
        elif case == 5:
            source = source[:-1]+', "sensor_id": "ENV-000"}'
        yield f"S{i+1:02d}",source,truth


def evaluate(cases):
    rows = []
    by_field = {field:Counter() for field in FIELDS}
    rejected = complete = 0
    for case_id, source, truth in cases:
        states, reason = score_document(source,truth)
        rows.append({"id":case_id,"fields":states,"rejection_reason":reason})
        rejected += reason is not None
        complete += all(state == "match" for state in states.values())
        for field,state in states.items():
            by_field[field][state] += 1
    labels = ("match","mismatch","missing","invalid","rejected")
    totals = {label:sum(counts[label] for counts in by_field.values()) for label in labels}
    field_count = len(rows)*len(FIELDS)
    return {"source":"synthetic cases",
            "documents":len(rows),"documents_rejected":rejected,"documents_exact":complete,
            "field_count":field_count,"field_status_counts":totals,
            "field_exact_rate":totals["match"]/field_count if field_count else None,
            "by_field":{field:{label:counts[label] for label in labels} for field,counts in by_field.items()},
            "cases":rows}


def compare_fixture(scenario):
    """Strictly pair both inputs by construction against the same fixed truth."""
    if scenario not in ("corrected","degraded"):
        raise ValueError("unknown fixture scenario")
    baseline_cases = list(fixtures())
    candidate_cases = []
    for index, (case_id, source, truth) in enumerate(baseline_cases):
        candidate = dict(truth)
        if scenario == "degraded" and index == 0:
            # The overall score rises, but two formerly exact slots get worse.
            candidate["sensor_id"] = "ENV-999"
            del candidate["service_date"]
        candidate_cases.append((case_id,json.dumps(candidate),truth))
    return compare_cases(scenario,baseline_cases,candidate_cases)


def baseline_slice(row):
    """Group by observed baseline failure, not by the candidate outcome."""
    if row["rejection_reason"]:
        return "rejected: "+row["rejection_reason"]
    errors = sorted({state for state in row["fields"].values() if state != "match"})
    return "+".join(errors) if errors else "all fields exact"


def index_cases(cases):
    """Validate comparison identities and typed truth before any scoring."""
    indexed = {}
    for case_id, source, truth in cases:
        if not isinstance(case_id, str) or not case_id:
            raise Rejected("comparison requires nonempty string case IDs")
        if case_id in indexed:
            raise Rejected("comparison contains duplicate case IDs")
        if (not isinstance(truth, dict) or set(truth) != set(FIELDS)
                or any(not valid(field, truth[field]) for field in FIELDS)):
            raise Rejected("comparison contains invalid known truth")
        indexed[case_id] = (case_id, source, dict(truth))
    if not indexed:
        raise Rejected("comparison requires at least one expected case")
    return indexed


def compare_cases(scenario,baseline_cases,candidate_cases):
    baseline_index = index_cases(baseline_cases)
    candidate_index = index_cases(candidate_cases)
    if baseline_index.keys() != candidate_index.keys():
        raise Rejected("comparison case IDs must match")
    paired = []
    for case_id, (_, _, truth) in baseline_index.items():
        _, source, candidate_truth = candidate_index[case_id]
        if candidate_truth != truth:
            raise Rejected("comparison known truth must match")
        paired.append((case_id, source, truth))
    baseline = evaluate(baseline_index.values())
    candidate = evaluate(paired)
    labels = ("match","mismatch","missing","invalid","rejected")
    transitions = {old:{new:0 for new in labels} for old in labels}
    improvements, regressions = [], []
    slices = {}
    for old_row,new_row in zip(baseline["cases"],candidate["cases"],strict=True):
        key = baseline_slice(old_row)
        if key not in slices:
            slices[key] = {"documents":0,"field_count":0,
                          "baseline_counts":dict.fromkeys(labels,0),"candidate_counts":dict.fromkeys(labels,0),
                          "improved_fields":0,"regressed_fields":0}
        group = slices[key]
        group["documents"] += 1
        for field in FIELDS:
            old,new = old_row["fields"][field],new_row["fields"][field]
            transitions[old][new] += 1
            group["field_count"] += 1
            group["baseline_counts"][old] += 1
            group["candidate_counts"][new] += 1
            group["improved_fields"] += old != "match" and new == "match"
            group["regressed_fields"] += old == "match" and new != "match"
            if old != new and "match" in (old,new):
                details = {"id":old_row["id"],"field":field,"baseline":old,"candidate":new}
                (regressions if old == "match" else improvements).append(details)
    return {"scenario":scenario,"documents":baseline["documents"],"field_count":baseline["field_count"],
            "baseline":baseline,"candidate":candidate,"transitions":transitions,
            "improvements":improvements,"regressions":regressions,
            "baseline_failure_slices":dict(sorted(slices.items())),
            "gate_passed":not regressions}


MAX_IMPORT_BYTES = 131072


def compare_import(path):
    """Score a bounded, local synthetic mapping of case IDs to records."""
    try:
        # Nonblocking open avoids hanging on pipes; only regular files are accepted.
        with open(path,"rb",opener=lambda name,flags: os.open(name,flags | getattr(os,"O_NONBLOCK",0))) as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise Rejected("candidate input must be a regular file")
            payload = file.read(MAX_IMPORT_BYTES+1)
    except OSError:
        raise Rejected("candidate file could not be read") from None
    if len(payload) > MAX_IMPORT_BYTES:
        raise Rejected("candidate file exceeds byte limit")
    try:
        records = json.loads(payload.decode("utf-8"),object_pairs_hook=unique_object,parse_constant=reject_constant)
    except Rejected:
        raise
    except (ValueError,RecursionError):
        raise Rejected("malformed candidate JSON") from None
    if not isinstance(records,dict):
        raise Rejected("candidate file must map fixture IDs to records")
    baseline = list(fixtures())
    if set(records) - {case_id for case_id,_,_ in baseline}:
        raise Rejected("candidate file contains an unknown fixture ID")
    missing = [case_id for case_id,_,_ in baseline if case_id not in records]
    try:
        candidates = [(case_id,json.dumps(records.get(case_id,{}),ensure_ascii=False,
                                         separators=(",",":"),allow_nan=False),truth)
                      for case_id,_,truth in baseline]
        for _,raw,_ in candidates:
            raw.encode("utf-8")
    except UnicodeEncodeError:
        raise Rejected("candidate contains invalid Unicode text") from None
    except (ValueError,RecursionError):
        raise Rejected("candidate contains an unsupported number or nesting depth") from None
    report = compare_cases("imported",baseline,candidates)
    report["missing_record_ids"] = missing
    report["gate_passed"] = report["gate_passed"] and not missing
    return report


def export_sources():
    """Expose only the offered synthetic inputs, never their labeled truth."""
    return {
        "version":"sensor-service-sources-v1",
        "synthetic":True,
        "source_format":"Each source is the literal JSON text of one document; some are deliberately invalid.",
        "candidate_schema":{
            "encoding":"UTF-8 JSON object keyed by every exported case ID",
            "unknown_keys_allowed":False,
            "fields":{
                "sensor_id":{"type":"string","pattern":r"^ENV-[0-9]{3}$"},
                "service_date":{"type":"string","format":"valid ISO calendar date YYYY-MM-DD"},
                "pm25_calibrated":{"type":"boolean"},
            },
            "max_candidate_file_bytes":MAX_IMPORT_BYTES,
            "max_record_bytes":MAX_BYTES,
        },
        "documents":[{"id":case_id,"source":source} for case_id,source,_ in fixtures()],
    }
