import subprocess
import sys
import argparse

types = [
    "normal_confident",
    "contract_override",
    "version_conflict",
    "must_escalate",
    "access_control",
    "multi_step",
    "calculation",
    "trust_reliability"
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://localhost:8000")
    parser.add_argument("--delay", type=str, default="2.0")
    args = parser.parse_args()

    print("Running all test categories sequentially...")
    for t in types:
        print(f"\n{'='*70}")
        print(f"Starting eval for type: {t}")
        print(f"{'='*70}")
        # Run unbuffered so output streams to the log
        subprocess.run([
            sys.executable, "-u", "-m", "eval.regression_tests",
            "--type", t,
            "--host", args.host,
            "--delay", args.delay
        ])

if __name__ == "__main__":
    main()
