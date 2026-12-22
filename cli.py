"""Run the fixed fictional environmental maintenance evaluation."""
import argparse
import json
import sys

from validation import compare_fixture, evaluate, fixtures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare",choices=("corrected","degraded"),
                        help="compare a paired synthetic candidate; exit 1 if a formerly correct field regresses")
    args = parser.parse_args()
    if args.compare is None:
        print(json.dumps(evaluate(fixtures()),indent=2))
        return 0
    report = compare_fixture(args.compare)
    print(json.dumps(report,indent=2))
    return 0 if report["gate_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
