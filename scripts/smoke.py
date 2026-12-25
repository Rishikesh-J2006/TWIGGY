import sys

import httpx

base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
failed = False


def check(name, ok):
    global failed
    print(("PASS  " if ok else "FAIL  ") + name)
    failed = failed or not ok


with httpx.Client(timeout=90) as c:
    check("health", c.get(f"{base}/health").status_code == 200)
    check("web app", c.get(f"{base}/").status_code == 200)
    r = c.post(f"{base}/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 400})
    check("eval token", r.status_code == 200 and "token" in r.json())
    h = {"Authorization": "Bearer " + r.json().get("token", "x")}
    s = c.get(f"{base}/api/restaurants", headers=h)
    check("search", s.status_code == 200 and "results" in s.json())
    m = c.post(f"{base}/mcp", headers={**h, "Accept": "application/json, text/event-stream"},
               json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    tools = {t["name"] for t in m.json()["result"]["tools"]} if m.status_code == 200 else set()
    check("mcp: 8 tools", len(tools) == 8)
    check("mcp rejects no token", c.post(f"{base}/mcp", json={}).status_code == 401)

print("ALL GOOD" if not failed else "SOMETHING IS BROKEN")
sys.exit(1 if failed else 0)