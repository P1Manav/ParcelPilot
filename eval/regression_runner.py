import argparse
import sys
from importlib import import_module
import json
import os

CATEGORIES = [
    "functional",
    "access_control",
    "action_flow",
    "data_integrity",
    "security",
]

def main():
    parser = argparse.ArgumentParser(description="Eval Suite Runner")
    parser.add_argument("--host", default="http://localhost:8000")
    parser.add_argument("--type", choices=CATEGORIES + ["all"], default="all")
    parser.add_argument("--delay", type=int, default=2)
    parser.add_argument("--list-types", action="store_true")
    args = parser.parse_args()

    if args.list_types:
        print("Available test categories:")
        for c in CATEGORIES:
            print(f"  - {c}")
        return

    to_run = CATEGORIES if args.type == "all" else [args.type]
    
    os.makedirs("eval/results", exist_ok=True)

    summary = {}
    for cat in to_run:
        print(f"\n{'='*50}\nRunning {cat} tests...\n{'='*50}")
        try:
            mod = import_module(f"eval.{cat}.test_{cat}")
            results = mod.run_tests(args.host, args.delay)
            
            with open(f"eval/results/{cat}_results.json", "w") as f:
                json.dump(results, f, indent=2)
                
            passed = sum(1 for r in results if r.get("passed"))
            total = len(results)
            summary[cat] = {"passed": passed, "total": total}
            
            print(f"\n{cat} Summary: {passed}/{total} passed")
        except Exception as e:
            print(f"\nError running {cat} tests: {e}")
            summary[cat] = {"passed": 0, "total": 0, "error": str(e)}

    print(f"\n{'='*50}\nOVERALL SUMMARY\n{'='*50}")
    for cat, stats in summary.items():
        if "error" in stats:
            print(f"{cat}: ERROR ({stats['error']})")
        else:
            print(f"{cat}: {stats['passed']}/{stats['total']} passed")

if __name__ == "__main__":
    main()
