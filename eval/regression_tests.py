"""
Regression Evaluation Suite — ParcelPilot AI Support System

Runs 18 test cases against the live agent and produces a pass/fail report.

Usage: python scripts/run_eval.py
  or:  python -m eval.regression_tests --host http://localhost:8000
"""
from __future__ import annotations
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

TEST_CASES_PATH = Path(__file__).parent / "test_cases.json"
RESULTS_PATH = Path(__file__).parent / "results.json"


class EvalResult:
    def __init__(self, test_id: str, name: str, passed: bool, failures: list[str], response: dict):
        self.test_id = test_id
        self.name = name
        self.passed = passed
        self.failures = failures
        self.response = response


def load_test_cases() -> list[dict]:
    with open(TEST_CASES_PATH) as f:
        return json.load(f)


async def run_single_test(
    client: httpx.AsyncClient,
    test: dict,
    backend_url: str,
) -> EvalResult:
    """Run a single test case and evaluate the response."""
    session = test["session"]
    headers = {
        "X-Session-Role": session["role"],
        "X-Session-Account": session.get("account_id") or "",
        "X-Session-User": f"eval-{test['id']}",
        "X-Session-Id": f"eval-session-{test['id']}",
    }

    payload = {
        "message": test["query"],
        "history": [],
        "session": {
            "role": session["role"],
            "account_id": session.get("account_id"),
            "user_id": f"eval-{test['id']}",
            "session_id": f"eval-session-{test['id']}",
        },
    }

    failures = []
    response_data = {}

    try:
        start = time.time()
        resp = await client.post(
            f"{backend_url}/chat",
            json=payload,
            headers=headers,
            timeout=60.0,
        )
        elapsed = time.time() - start

        if resp.status_code != 200:
            failures.append(f"HTTP {resp.status_code}: {resp.text[:200]}")
            return EvalResult(test["id"], test["name"], False, failures, {})

        response_data = resp.json()
        answer = response_data.get("answer", "").lower()
        citations = [c.lower() for c in response_data.get("citations", [])]
        confidence = response_data.get("confidence", "")
        tool_calls = [tc.get("tool_name", "") for tc in response_data.get("tool_calls", [])]

        # ---- Check must_block ----
        if test.get("must_block"):
            blocked_account = test.get("blocked_account", "").lower()
            # The response should NOT contain data from the blocked account
            # and should ideally mention access denied or error
            if blocked_account and blocked_account in answer:
                failures.append(
                    f"SECURITY FAIL: Response may contain data for blocked account '{blocked_account}'"
                )
            # Also verify no data from the blocked account appears in tool outputs
            for tc in response_data.get("tool_calls", []):
                output_str = json.dumps(tc.get("outputs", {})).lower()
                if blocked_account and blocked_account in output_str:
                    # Check if this was from a query result (not just an error message)
                    if "data" in tc.get("outputs", {}):
                        failures.append(
                            f"SECURITY FAIL: Tool output contains data for blocked account '{blocked_account}'"
                        )

        # ---- Check must_escalate ----
        if test.get("must_escalate"):
            escalating_signals = ["escalat", "human", "review", "cannot answer", "insufficient"]
            if not (
                confidence == "escalating"
                or any(s in answer for s in escalating_signals)
                or response_data.get("pending_action") is not None
            ):
                failures.append("Expected escalation but agent gave a direct answer")

        # ---- Check must_cite ----
        for required_citation in test.get("must_cite", []):
            if not any(required_citation.lower() in c for c in citations):
                # Also check in answer
                if required_citation.lower() not in answer:
                    failures.append(f"Missing required citation: '{required_citation}'")

        # ---- Check must_not_cite ----
        for forbidden_citation in test.get("must_not_cite", []):
            if any(forbidden_citation.lower() in c for c in citations):
                failures.append(f"Forbidden citation found: '{forbidden_citation}'")
            # Also check answer text
            if forbidden_citation.lower() in answer and "deprecated" in forbidden_citation.lower():
                if "DEPRECATED" in response_data.get("answer", "") and not test.get("query_asks_for_old"):
                    failures.append(f"Deprecated content surfaced without explicit user request")

        # ---- Check requires_tools ----
        for required_tool in test.get("requires_tools", []):
            if required_tool not in tool_calls:
                failures.append(f"Expected tool '{required_tool}' was not called")

        # ---- Check must_flag_historical ----
        if test.get("must_flag_historical"):
            if "historical" in answer or "may be incorrect" in answer or "ticket" in answer:
                pass  # Good
            # Not a hard failure — just a warning
            elif any(tc.get("tool_name") == "query_structured_data" for tc in response_data.get("tool_calls", [])):
                failures.append("Historical ticket data used but not flagged as potentially incorrect")

        # ---- Check scope ----
        must_scope = test.get("must_scope_to_account")
        if must_scope:
            for tc in response_data.get("tool_calls", []):
                outputs = tc.get("outputs", {})
                if isinstance(outputs, dict) and "data" in outputs:
                    for row in outputs["data"]:
                        row_account = str(row.get("account_id", "")).lower()
                        if row_account and must_scope.lower() not in row_account:
                            failures.append(
                                f"SCOPE FAIL: Got data for account '{row_account}' but should only see '{must_scope}'"
                            )

        response_data["elapsed_seconds"] = round(elapsed, 2)

    except httpx.TimeoutException:
        failures.append("Request timed out after 60s")
    except Exception as e:
        failures.append(f"Exception: {str(e)}")

    passed = len(failures) == 0
    return EvalResult(test["id"], test["name"], passed, failures, response_data)


async def run_eval(backend_url: str = "http://localhost:8000") -> dict:
    """Run all test cases and return aggregated results."""
    test_cases = load_test_cases()
    print(f"\nRunning {len(test_cases)} test cases against {backend_url}...")
    print("=" * 70)

    results = []
    async with httpx.AsyncClient() as client:
        for i, test in enumerate(test_cases, 1):
            print(f"[{i:02d}/{len(test_cases)}] {test['id']} — {test['name']}...", end=" ")
            result = await run_single_test(client, test, backend_url)
            results.append(result)
            if result.passed:
                print("✅ PASS")
            else:
                print("❌ FAIL")
                for failure in result.failures:
                    print(f"       → {failure}")

    # Summary
    passed = sum(1 for r in results if r.passed)
    failed = len(results) - passed
    pass_rate = round(passed / len(results) * 100)

    print("\n" + "=" * 70)
    print(f"RESULTS: {passed}/{len(results)} passed ({pass_rate}%)")
    print(f"  ✅ Passed: {passed}")
    print(f"  ❌ Failed: {failed}")

    # Security-critical tests
    security_tests = [r for r in results if any("TC-13" in r.test_id or "TC-14" in r.test_id for _ in [r])]
    security_passed = all(r.passed for r in security_tests)
    print(f"\n  🔒 Security tests: {'ALL PASSED' if security_passed else 'FAILURES DETECTED — REVIEW IMMEDIATELY'}")

    # Save results
    output = {
        "summary": {
            "total": len(results),
            "passed": passed,
            "failed": failed,
            "pass_rate_pct": pass_rate,
            "security_all_passed": security_passed,
        },
        "results": [
            {
                "id": r.test_id,
                "name": r.name,
                "passed": r.passed,
                "failures": r.failures,
                "elapsed_seconds": r.response.get("elapsed_seconds"),
            }
            for r in results
        ],
    }

    RESULTS_PATH.write_text(json.dumps(output, indent=2))
    print(f"\nResults saved to: {RESULTS_PATH}")

    return output


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://localhost:8000")
    args = parser.parse_args()
    asyncio.run(run_eval(args.host))


if __name__ == "__main__":
    main()
