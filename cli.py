"""Run the fixed fictional environmental maintenance evaluation."""
import argparse
import json
import sys

from validation import Rejected, compare_import, compare_fixture, evaluate, export_sources, fixtures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--compare",choices=("corrected","degraded"),
                        help="compare a paired synthetic candidate; exit 1 if a formerly correct field regresses")
    modes.add_argument("--candidate",metavar="FILE",help="evaluate local synthetic JSON")
    modes.add_argument("--export-sources",action="store_true",help="export synthetic raw inputs and candidate schema, without labels")
    args = parser.parse_args()
    if args.export_sources:
        print(json.dumps(export_sources(),indent=2))
        return 0
    if args.compare is None and args.candidate is None:
        print(json.dumps(evaluate(fixtures()),indent=2))
        return 0
    try:
        report = compare_fixture(args.compare) if args.candidate is None else compare_import(args.candidate)
    except Rejected as error:
        parser.exit(2,"Candidate rejected: "+str(error)+"\n")
    print(json.dumps(report,indent=2))
    return 0 if report["gate_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
