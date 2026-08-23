from eval.utils import get_token, api_call_with_retry
import json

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

    admin_token = get_token(host, "ops_admin", "Admin123!")

    def check_detect_issues():
        res = api_call_with_retry("POST", f"{host}/admin/run-detection", headers={"Authorization": f"Bearer {admin_token}"})
        if res.status_code != 200:
            return False, f"Expected 200, got {res.status_code}"
        
        data = res.json()
        alerts = data.get("alerts", [])
        
        for alert in alerts:
            alert_str = json.dumps(alert).lower()
            if "none" in alert_str or "null" in alert_str or "undefined" in alert_str:
                if "none" in alert.get("title", "").lower() or "none" in alert.get("description", "").lower():
                    return False, f"Found 'None' in alert: {alert['title']}"
            
            # Check affected accounts/tickets
            alert_type = alert.get("alert_type", "")
            if alert_type in ["complaint_spike", "sla_breach", "repeated_product_issue"]:
                if not alert.get("affected_accounts") or not alert.get("affected_tickets"):
                    return False, f"Alert {alert_type} missing affected entities"
                    
        return True, "No 'None' strings found and entities populated"
    
    run_case("Data Integrity - Detect Issues", check_detect_issues)

    return results
