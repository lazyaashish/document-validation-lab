"""Run the fixed fictional environmental maintenance evaluation."""
import argparse
import json

from validation import evaluate, fixtures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(evaluate(fixtures()),indent=2))


if __name__ == "__main__":
    main()
