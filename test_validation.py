import json
from pathlib import Path
import subprocess
import sys
import unittest

from validation import FIELDS, compare_fixture, evaluate, fixtures, score_document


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

    def test_comparison_cli_gate(self):
        script = Path(__file__).with_name("cli.py")
        for scenario, status in (("corrected",0),("degraded",1)):
            proc = subprocess.run([sys.executable,script,"--compare",scenario],capture_output=True,text=True,timeout=5)
            self.assertEqual(proc.returncode,status)
            self.assertEqual(proc.stderr,"")
            self.assertEqual(json.loads(proc.stdout),compare_fixture(scenario))


if __name__ == "__main__":
    unittest.main()
