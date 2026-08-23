import subprocess
import sys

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
    print("Running all test categories sequentially...")
    for t in types:
        print(f"\n{'='*70}")
        print(f"Starting eval for type: {t}")
        print(f"{'='*70}")
        # Run unbuffered so output streams to the log
        subprocess.run([sys.executable, "-u", "-m", "eval.regression_tests", "--type", t])

if __name__ == "__main__":
    main()
