import json
from pathlib import Path

def split_test_cases():
    eval_dir = Path(r"d:\Projects\CalQuity\eval")
    test_cases_path = eval_dir / "test_cases.json"
    cases_dir = eval_dir / "cases"
    cases_dir.mkdir(exist_ok=True)
    
    with open(test_cases_path, "r") as f:
        test_cases = json.load(f)
        
    type_to_cases = {}
    for case in test_cases:
        case_type = case["type"]
        if case_type not in type_to_cases:
            type_to_cases[case_type] = []
        type_to_cases[case_type].append(case)
        
    for case_type, cases in type_to_cases.items():
        case_path = cases_dir / f"{case_type}.json"
        with open(case_path, "w") as f:
            json.dump(cases, f, indent=2)
            
    print(f"Split {len(test_cases)} cases into {len(type_to_cases)} files.")

if __name__ == "__main__":
    split_test_cases()
