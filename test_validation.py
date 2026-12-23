import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from validation import Rejected, unique_object, MAX_IMPORT_BYTES, FIELDS, compare_cases, compare_fixture, evaluate, fixtures, score_document


class ValidationTest(unittest.TestCase):
    def test_partial_missing_invalid_and_mismatch(self):
        truth = {"sensor_id":"ENV-123","service_date":"2031-05-01","pm25_calibrated":True}
        result, reason = score_document('{"sensor_id":"ENV-321","pm25_calibrated":1}',truth)
        self.assertIsNone(reason)
        self.assertEqual(result,dict(zip(FIELDS,("mismatch","missing","invalid"))))
        result, _ = score_document('{"service_date":"2031-02-29"}',truth)
        self.assertEqual(result["service_date"],"invalid")

    def test_reject_whole_document_without_guessing(self):
        for source, diagnostic in [
            ('{"sensor_id":"ENV-100","sensor_id":"ENV-100"}',"duplicate key"),
            ('{"sensor_id":NaN}',"non-JSON number"),
            ('{"sensor_id":',"malformed JSON"),
            ('[]',"record must be an object"),
            ('{"extra":1}',"unexpected field"),
            (' '*4097,"record exceeds byte limit"),
        ]:
            with self.subTest(diagnostic=diagnostic):
                self.assertEqual(score_document(source,{}),({field:"rejected" for field in FIELDS},diagnostic))

    def test_all_expected_fields_count_in_denominator(self):
        report = evaluate(fixtures())
        self.assertEqual((report["documents"],report["documents_rejected"],report["documents_exact"]),(30,10,5))
        self.assertEqual(report["field_count"],90)
        self.assertEqual(report["field_status_counts"],
                         {"match":45,"mismatch":5,"missing":5,"invalid":5,"rejected":30})
        self.assertEqual(report["field_exact_rate"],.5)
        for counts in report["by_field"].values():
            self.assertEqual(sum(counts.values()),30)
        self.assertIsNone(evaluate([])["field_exact_rate"])

    def test_cli_reproducible(self):
        path = Path(__file__).with_name("cli.py")
        run = lambda: subprocess.check_output([sys.executable,path],text=True,timeout=5)
        first = run()
        self.assertEqual(first,run())
        self.assertEqual(json.loads(first),evaluate(fixtures()))

    def test_candidate_transitions_account_for_fixed_denominator(self):
        for scenario in ("corrected","degraded"):
            with self.subTest(scenario=scenario):
                result = compare_fixture(scenario)
                self.assertEqual(result["documents"],30)
                self.assertEqual(result["field_count"],90)
                matrix = result["transitions"]
                for prev, counts in matrix.items():
                    self.assertEqual(sum(counts.values()),result["baseline"]["field_status_counts"][prev])
                for state, count in result["candidate"]["field_status_counts"].items():
                    self.assertEqual(sum(row[state] for row in matrix.values()),count)
                self.assertEqual(sum(sum(row.values()) for row in matrix.values()),90)
                self.assertEqual(len(result["improvements"]),45)
        degraded = compare_fixture("degraded")
        self.assertEqual(degraded["regressions"],[
            {"id":"S01","field":"sensor_id","baseline":"match","candidate":"mismatch"},
            {"id":"S01","field":"service_date","baseline":"match","candidate":"missing"}])
        self.assertEqual(degraded["candidate"]["field_status_counts"]["match"],88)
        self.assertFalse(degraded["gate_passed"])
        self.assertEqual(compare_fixture("corrected")["candidate"]["field_status_counts"]["match"],90)

    def test_paired_comparison_is_independent_of_input_order(self):
        baseline = list(fixtures())
        candidates = [(cid, json.dumps(truth), truth) for cid, _, truth in baseline]
        candidates[0] = ("S01", '{"sensor_id":"ENV-999"}', candidates[0][2])
        expected = compare_cases("paired", baseline, candidates)
        self.assertFalse(expected["gate_passed"])
        self.assertEqual(compare_cases("paired", baseline, reversed(candidates)), expected)

    def test_paired_comparison_rejects_duplicate_ids_or_different_truth(self):
        baseline = list(fixtures())
        candidates = [(cid, json.dumps(truth), truth) for cid, _, truth in baseline]
        changed_truth = dict(candidates[0][2], pm25_calibrated=1)
        different_valid_truth = dict(candidates[0][2], sensor_id="ENV-999")
        cases = [
            (baseline, candidates[:-1] + [candidates[0]]),
            (baseline[:-1] + [baseline[0]], candidates),
            (baseline, candidates[:-1]),
            (baseline, candidates[:-1] + [("OTHER", candidates[-1][1], candidates[-1][2])]),
            (baseline, [(candidates[0][0], candidates[0][1], changed_truth)] + candidates[1:]),
            (baseline, [(candidates[0][0], candidates[0][1], different_valid_truth)] + candidates[1:]),
            ([], []),
        ]
        for old, new in cases:
            with self.subTest(size=(len(old), len(new))):
                with self.assertRaises(Rejected):
                    compare_cases("paired", old, new)

    def test_comparison_cli_gate(self):
        script = Path(__file__).with_name("cli.py")
        for scenario, status in (("corrected",0),("degraded",1)):
            proc = subprocess.run([sys.executable,script,"--compare",scenario],capture_output=True,text=True,timeout=5)
            self.assertEqual(proc.returncode,status)
            self.assertEqual(proc.stderr,"")
            self.assertEqual(json.loads(proc.stdout),compare_fixture(scenario))

    def test_import_cli_fixed_pairing_and_input_rejections(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)/"private-filename.json"
        script = Path(__file__).with_name("cli.py")

        def run(raw):
            path.write_bytes(raw)
            return subprocess.run([sys.executable,script,"--candidate",path],capture_output=True,text=True,timeout=5)

        records = {case_id:truth for case_id,_,truth in fixtures()}
        valid = run(json.dumps(records).encode())
        self.assertEqual(valid.returncode,0)
        self.assertEqual(json.loads(valid.stdout)["missing_record_ids"],[])
        no_regression_data = dict(records)
        del no_regression_data["S05"]  # Its baseline was already rejected.
        absent = run(json.dumps(no_regression_data).encode())
        self.assertEqual(absent.returncode,1)
        self.assertEqual(json.loads(absent.stdout)["regressions"],[])
        self.assertEqual(json.loads(absent.stdout)["missing_record_ids"],["S05"])
        del records["S01"]
        records["S02"] = {"sensor_id":"ENV-999","unknown":"private-value"}
        partial = run(json.dumps(records).encode())
        self.assertEqual(partial.returncode,1)
        report = json.loads(partial.stdout)
        self.assertEqual(report["field_count"],90)
        self.assertEqual(report["missing_record_ids"],["S01"])
        self.assertEqual(report["candidate"]["cases"][0]["fields"],{field:"missing" for field in FIELDS})
        self.assertEqual(report["candidate"]["cases"][1]["rejection_reason"],"unexpected field")
        self.assertNotIn("private-value",partial.stdout)
        self.assertNotIn("ENV-999",partial.stdout)
        for raw, reason in [
            (b'{"S01":{},"S01":{}}',"duplicate key"),
            (b'{"S01":{"sensor_id":"x","sensor_id":"y"}}',"duplicate key"),
            (b'{"private-id":{}}',"unknown fixture ID"),
            (b'[]',"must map fixture IDs"),
            (bytes([255]),"malformed candidate JSON"),
            (b'{"S01":{"sensor_id":"\\ud800"}}',"invalid Unicode text"),
            (b' '*131073,"exceeds byte limit"),
        ]:
            with self.subTest(reason=reason):
                invalid = run(raw)
                self.assertEqual(invalid.returncode,2)
                self.assertEqual(invalid.stdout,"")
                self.assertIn(reason,invalid.stderr)
                self.assertNotIn("private-",invalid.stderr)

    def test_export_is_deterministic_unlabeled_and_supports_candidate_round_trip(self):
        script = Path(__file__).with_name("cli.py")
        def invoke(*args):
            return subprocess.run([sys.executable,script,*args],capture_output=True,text=True,timeout=10)
        export = invoke("--export-sources")
        self.assertEqual(export.returncode,0)
        self.assertEqual(export.stderr,"")
        self.assertEqual(export.stdout,invoke("--export-sources").stdout)
        pack = json.loads(export.stdout)
        self.assertTrue(pack["synthetic"])
        self.assertEqual(set(pack),{"version","synthetic","source_format","candidate_schema","documents"})
        self.assertEqual(set(pack["candidate_schema"]["fields"]),set(FIELDS))
        self.assertEqual(pack["candidate_schema"]["max_candidate_file_bytes"],MAX_IMPORT_BYTES)
        self.assertEqual(pack["documents"],[{"id":cid,"source":raw} for cid,raw,_ in fixtures()])

        records = {}
        for doc in pack["documents"]:
            try:
                record = json.loads(doc["source"],object_pairs_hook=unique_object)
            except (json.JSONDecodeError,Rejected):
                record = None  # Present, deliberately unparseable output; no guessing.
            records[doc["id"]] = record
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)/"candidate.json"
        path.write_text(json.dumps(records),encoding="utf-8")
        replay = invoke("--candidate",path)
        self.assertEqual(replay.returncode,0)
        result = json.loads(replay.stdout)
        self.assertEqual(result["field_count"],90)
        self.assertEqual(result["baseline"]["field_status_counts"],result["candidate"]["field_status_counts"])
        self.assertEqual(result["missing_record_ids"],[])
        self.assertEqual((result["improvements"],result["regressions"]),([],[]))
        self.assertEqual(invoke("--export-sources","--compare","corrected").returncode,2)

    def test_failure_slices_are_fixed_and_reconcile_in_cli_report(self):
        script=Path(__file__).with_name("cli.py")
        results={}
        for scenario,status in (("corrected",0),("degraded",1)):
            proc=subprocess.run([sys.executable,script,"--compare",scenario],capture_output=True,text=True,timeout=10)
            self.assertEqual(proc.returncode,status)
            report=json.loads(proc.stdout)
            slices=report["baseline_failure_slices"]
            results[scenario]=slices
            self.assertEqual(len(slices),6)
            self.assertEqual(sum(s["documents"] for s in slices.values()),30)
            self.assertTrue(all(s["documents"]==5 and s["field_count"]==15 for s in slices.values()))
            self.assertEqual(sum(s["field_count"] for s in slices.values()),90)
            self.assertEqual(sum(s["improved_fields"] for s in slices.values()),len(report["improvements"]))
            self.assertEqual(sum(s["regressed_fields"] for s in slices.values()),len(report["regressions"]))
            for side in ("baseline","candidate"):
                for state,count in report[side]["field_status_counts"].items():
                    self.assertEqual(sum(s[side+"_counts"][state] for s in slices.values()),count)
        bad=results["degraded"]
        self.assertEqual(bad["all fields exact"]["regressed_fields"],2)
        self.assertEqual(bad["rejected: duplicate key"]["improved_fields"],15)
        self.assertEqual(bad["rejected: malformed JSON"]["improved_fields"],15)
        self.assertEqual({k:x["baseline_counts"] for k,x in bad.items()},
                         {k:x["baseline_counts"] for k,x in results["corrected"].items()})


if __name__ == "__main__":
    unittest.main()
