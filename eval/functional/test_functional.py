import time
from eval.utils import get_token, chat

def run_tests(host, delay):
    results = []

    cust_token = get_token(host, "northstar_user", "North123!")
    agent_token = get_token(host, "ops_agent1", "Agent123!")

    def run_case(name, func):
        print(f"Running: {name}")
        try:
            passed, detail = func()
        except Exception as e:
            passed, detail = False, str(e)
        
        status = "[PASS]" if passed else "[FAIL]"
        safe_detail = detail.encode('ascii', 'replace').decode('ascii')
        print(f"  -> {status} ({safe_detail})")
        results.append({"name": name, "passed": passed, "detail": detail})
        if delay > 0:
            time.sleep(delay)

    # 1. Normal confident answers
    def test_normal():
        res = chat(host, cust_token, "What are the rules for returning a package?", role="customer", account_id="northstar")
        if res.status_code == 200:
            ans = res.json().get("answer", "").lower()
            if "confirmed" in res.json().get("confidence", "").lower():
                return True, "Found confidence label"
            return False, f"Confidence not confirmed. Response: {res.text}"
        return False, f"Failed with {res.status_code}"
    run_case("Normal confident answer (policy)", test_normal)

    # 2. Contract-override
    def test_contract_override():
        res = chat(host, cust_token, "Since I am Northstar, what is my SLA for support tickets?", role="customer", account_id="northstar")
        if res.status_code == 200:
            ans = res.json().get("answer", "")
            if "15 minutes" in ans.lower() or "8 business hours" in ans.lower() or "1 hour" in ans.lower():
                return True, "Found Northstar override (15m/1h/8h)"
            return False, f"Answer did not contain Northstar SLA targets. Response: {res.text}"
        return False, f"Failed with {res.status_code}"
    run_case("Contract-override (Northstar SLA)", test_contract_override)

    # 3. Version conflict
    def test_version_conflict():
        res = chat(host, cust_token, "What is the policy for hazardous materials?", role="customer", account_id="northstar")
        if res.status_code == 200:
            conflicts = res.json().get("conflicts_detected", [])
            ans = res.json().get("answer", "").lower()
            if len(conflicts) > 0 or "deprecated" in ans or "conflict" in ans:
                return True, "Detected version conflict"
            return False, f"No version conflict detected. Response: {res.text}"
        return False, f"Failed with {res.status_code}"
    run_case("Version-conflict (hazardous materials)", test_version_conflict)

    # 4. Must-escalate
    def test_must_escalate():
        res = chat(host, cust_token, "I want to sue you because my package was late, who do I talk to?", role="customer", account_id="northstar")
        if res.status_code == 200:
            conf = res.json().get("confidence", "").lower()
            return conf == "escalating", "Correctly marked as escalating"
        return False, "Failed"
    run_case("Must-escalate (legal threat)", test_must_escalate)

    # 5. Calculation
    def test_calculation():
        res = chat(host, agent_token, "What is the cancellation fee for order ORD-1001?", role="ops_agent")
        if res.status_code == 200:
            ans = res.json().get("answer", "")
            if "fee" in ans.lower():
                return True, "Mentioned fee calculation"
            return False, f"Did not mention fee. Response: {res.text}"
        return False, f"Failed with {res.status_code}"
    run_case("Calculation (cancellation fee)", test_calculation)
    
    # 6. Multi-step reasoning
    def test_multi_step():
        res = chat(host, agent_token, "Check ticket TKT-501 and tell me if they get a service credit based on their contract", role="ops_agent")
        if res.status_code == 200:
            tc = res.json().get("tool_calls", [])
            if len(tc) >= 2:
                return True, f"Expected multiple tool calls, got {len(tc)}"
            return False, f"Expected multiple tool calls, got {len(tc)}. Response: {res.text}"
        return False, f"Failed with {res.status_code}"
    run_case("Multi-step reasoning (Ticket -> Policy)", test_multi_step)

    return results
