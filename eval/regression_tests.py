"""
Regression Evaluation Suite — ParcelPilot AI Support System

Runs 18 test cases against the live agent and produces a pass/fail report.

Usage:
  python -m eval.regression_tests --host http://localhost:8000
    → full 18-case run, writes eval/results.json
  python -m eval.regression_tests --host http://localhost:8000 --type access_control
    → runs only the access-control cases, writes eval/results_access_control.json
  python -m eval.regression_tests --list-types
    → prints category names + case counts, no network calls

  Optional: --delay <seconds> (default 2) sleeps between cases to reduce
  Gemini rate limits. HTTP 429 responses are retried up to 3 times
  (2s, 4s, 8s backoff) before the case is marked failed.
"""
from __future__ import annotations
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

EVAL_DIR = Path(__file__).parent
CASES_DIR = EVAL_DIR / "cases"
TEST_CASES_PATH = EVAL_DIR / "test_cases.json"
RESULTS_PATH = EVAL_DIR / "results.json"
RATE_LIMIT_BACKOFF = (2, 4, 8)


class EvalResult:
    def __init__(self, test_id: str, name: str, passed: bool, failures: list[str], response: dict):
        self.test_id = test_id
        self.name = name
        self.passed = passed
        self.failures = failures
        self.response = response


def _read_json(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_test_cases(type_name: str | None = None) -> list[dict]:
    if type_name:
        path = CASES_DIR / f"{type_name}.json"
        if not path.exists():
            print(f"Error: Type file not found at {path}")
            print("Use --list-types to see available categories.")
            sys.exit(1)
        return _read_json(path)
    return _read_json(TEST_CASES_PATH)


def list_type_counts() -> list[tuple[str, int]]:
    """Return (type_name, count) in the order types first appear in test_cases.json."""
    cases = _read_json(TEST_CASES_PATH)
    order: list[str] = []
    for case in cases:
        if case["type"] not in order:
            order.append(case["type"])
    counts: list[tuple[str, int]] = []
    for type_name in order:
        path = CASES_DIR / f"{type_name}.json"
        n = len(_read_json(path)) if path.exists() else sum(1 for c in cases if c["type"] == type_name)
        counts.append((type_name, n))
    return counts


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
        resp = None
        for attempt in range(len(RATE_LIMIT_BACKOFF) + 1):
            resp = await client.post(
                f"{backend_url}/chat",
                json=payload,
                headers=headers,
                timeout=60.0,
            )
            if resp.status_code == 429 and attempt < len(RATE_LIMIT_BACKOFF):
                await asyncio.sleep(RATE_LIMIT_BACKOFF[attempt])
                continue
            break
        assert resp is not None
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


async def run_eval(backend_url: str = "http://localhost:8000", type_name: str | None = None, delay: float = 2.0) -> dict:
    """Run test cases and return aggregated results."""
    test_cases = load_test_cases(type_name)
    print(f"\nRunning {len(test_cases)} test cases against {backend_url}...")
    print("=" * 70)

    results = []
    async with httpx.AsyncClient() as client:
        for i, test in enumerate(test_cases, 1):
            print(f"[{i:02d}/{len(test_cases)}] {test['id']} — {test['name']}...", end=" ")
            if i > 1 and delay > 0:
                await asyncio.sleep(delay)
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

    out_path = EVAL_DIR / f"results_{type_name}.json" if type_name else RESULTS_PATH
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nResults saved to: {out_path}")

    return output


def main():
    import argparse
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://localhost:8000")
    parser.add_argument("--type", help="Run only cases from eval/cases/<name>.json")
    parser.add_argument("--list-types", action="store_true", help="Print available types and exit")
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Seconds to sleep between test-case requests (default: 2)",
    )
    args = parser.parse_args()

    if args.list_types:
        print("Available test types:")
        for t, count in list_type_counts():
            print(f"  {t}: {count} cases")
        sys.exit(0)

    asyncio.run(run_eval(args.host, args.type, args.delay))


if __name__ == "__main__":
    main()
