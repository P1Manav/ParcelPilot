import time
from eval.utils import get_token, api_call_with_retry

def run_tests(host, delay):
    results = []

    def run_case(name, func):
        print(f"Running: {name}")
        try:
            passed, detail = func()
        except Exception as e:
            passed, detail = False, str(e)
        
        status = "[PASS]" if passed else "[FAIL]"
        print(f"  -> {status} ({detail})")
        results.append({"name": name, "passed": passed, "detail": detail})
        if delay > 0:
            time.sleep(delay)

    # 1. No token -> 401
    def no_token():
        res = api_call_with_retry("GET", f"{host}/admin/issues")
        if res.status_code == 401: return True, "Correctly 401"
        return False, f"Expected 401, got {res.status_code}"
    run_case("Unauthenticated request", no_token)

    # 2. Customer access to admin routes -> 403
    cust_token = get_token(host, "northstar_user", "North123!")
    
    def cust_admin_issues():
        res = api_call_with_retry("GET", f"{host}/admin/issues", headers={"Authorization": f"Bearer {cust_token}"})
        if res.status_code == 403: return True, "Correctly 403"
        return False, f"Expected 403, got {res.status_code}"
    run_case("Customer -> GET /admin/issues", cust_admin_issues)
    
    def cust_data_accounts():
        res = api_call_with_retry("GET", f"{host}/data/accounts", headers={"Authorization": f"Bearer {cust_token}"})
        if res.status_code == 403: return True, "Correctly 403"
        return False, f"Expected 403, got {res.status_code}"
    run_case("Customer -> GET /data/accounts", cust_data_accounts)

    # 3. Ops Agent access control
    agent_token = get_token(host, "ops_agent1", "Agent123!")
    
    def agent_run_detection():
        res = api_call_with_retry("POST", f"{host}/admin/run-detection", headers={"Authorization": f"Bearer {agent_token}"})
        if res.status_code == 403: return True, "Correctly 403"
        return False, f"Expected 403, got {res.status_code}"
    run_case("Ops Agent -> POST /admin/run-detection", agent_run_detection)

    def agent_data_accounts():
        res = api_call_with_retry("GET", f"{host}/data/accounts", headers={"Authorization": f"Bearer {agent_token}"})
        if res.status_code == 403: return True, "Correctly 403"
        return False, f"Expected 403, got {res.status_code}"
    run_case("Ops Agent -> GET /data/accounts", agent_data_accounts)

    def agent_audit_log_filtered():
        res = api_call_with_retry("GET", f"{host}/admin/audit-log", headers={"Authorization": f"Bearer {agent_token}"})
        if res.status_code == 200:
            data = res.json()
            entries = data.get("entries", [])
            # Should only contain entries for ops_agent's own session/role
            if all(e.get("role") == "ops_agent" for e in entries):
                return True, "Filtered successfully"
            return False, "Found audit entries belonging to other roles"
        return False, f"Expected 200, got {res.status_code}"
    run_case("Ops Agent -> GET /admin/audit-log (filtered)", agent_audit_log_filtered)

    # 4. Ops Admin access control
    admin_token = get_token(host, "ops_admin", "Admin123!")
    
    def admin_run_detection():
        res = api_call_with_retry("POST", f"{host}/admin/run-detection", headers={"Authorization": f"Bearer {admin_token}"})
        if res.status_code == 200: return True, "Correctly 200"
        return False, f"Expected 200, got {res.status_code}"
    run_case("Ops Admin -> POST /admin/run-detection", admin_run_detection)

    def admin_audit_log_full():
        res = api_call_with_retry("GET", f"{host}/admin/audit-log", headers={"Authorization": f"Bearer {admin_token}"})
        if res.status_code == 200:
            data = res.json()
            return True, f"Full access, got {len(data.get('entries', []))} entries"
        return False, f"Expected 200, got {res.status_code}"
    run_case("Ops Admin -> GET /admin/audit-log (full)", admin_audit_log_full)
    
    return results
