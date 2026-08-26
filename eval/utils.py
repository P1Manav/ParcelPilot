import httpx
import time
import json
import uuid

def api_call_with_retry(method, url, headers=None, json=None, retries=4):
    delays = [0, 2, 4, 8]
    last_res = None
    for delay in delays:
        if delay > 0:
            time.sleep(delay)
        try:
            with httpx.Client(timeout=120.0) as client:
                res = client.request(method, url, headers=headers, json=json)
                last_res = res
                if res.status_code == 429:
                    continue
                return res
        except Exception as e:
            print(f"EXCEPTION in api_call_with_retry: {e}")
            continue
    return last_res

def get_token(host, username, password):
    res = api_call_with_retry("POST", f"{host}/auth/login", json={"username": username, "password": password})
    if res and res.status_code == 200:
        return res.json().get("token")
    return None

def chat(host, token, message, role="customer", account_id=None, session_id=None):
    if not session_id:
        session_id = str(uuid.uuid4())
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    payload = {
        "message": message,
        "history": [],
        "session": {
            "session_id": session_id,
            "user_id": "test",
            "role": role,
            "account_id": account_id
        }
    }
    return api_call_with_retry("POST", f"{host}/chat", headers=headers, json=payload)
