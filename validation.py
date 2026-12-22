"""Assistant-authored evaluation of synthetic JSON service records."""
import json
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
    baseline = evaluate(baseline_cases)
    candidate = evaluate(candidate_cases)
    labels = ("match","mismatch","missing","invalid","rejected")
    transitions = {old:{new:0 for new in labels} for old in labels}
    improvements, regressions = [], []
    for old_row,new_row in zip(baseline["cases"],candidate["cases"],strict=True):
        for field in FIELDS:
            old,new = old_row["fields"][field],new_row["fields"][field]
            transitions[old][new] += 1
            if old != new and "match" in (old,new):
                details = {"id":old_row["id"],"field":field,"baseline":old,"candidate":new}
                (regressions if old == "match" else improvements).append(details)
    return {"scenario":scenario,"documents":baseline["documents"],"field_count":baseline["field_count"],
            "baseline":baseline,"candidate":candidate,"transitions":transitions,
            "improvements":improvements,"regressions":regressions,
            "gate_passed":not regressions}
