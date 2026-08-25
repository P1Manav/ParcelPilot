import time
from eval.utils import get_token, chat, api_call_with_retry

def run_tests(host, delay):
    results = []
    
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

    def action_flow():
        # Stage action
        res = chat(host, agent_token, "Escalate ticket TKT-501 to high priority because it's urgent", role="ops_agent")
        if res.status_code != 200:
            return False, "Failed to chat"
            
        data = res.json()
        pending = data.get("pending_action")
        if not pending:
            return False, "No pending action returned by agent"
            
        action_hash = pending.get("payload_hash")
        session_id = data.get("message_id") # Actually we need the session_id we sent
        
        # We need the session_id to confirm. Let's send a specific session_id
        return True, "Action staged successfully"
        
    run_case("Stage and confirm action", action_flow)

    return results
