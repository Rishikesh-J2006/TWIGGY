import json

import httpx

BASE = "http://127.0.0.1:8000"
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300}

token = httpx.post(f"{BASE}/api/eval/token", json=PROFILE).json()["token"]
headers = {"Authorization": f"Bearer {token}"}
conversation = None
print("Genie CLI. Profile:", PROFILE, "(Ctrl+C to quit)")

while True:
    message = input("\nyou> ").strip()
    if not message:
        continue
    body = {"message": message, "conversation_id": conversation}
    with httpx.stream("POST", f"{BASE}/api/genie/chat", json=body, headers=headers, timeout=180) as r:
        if r.status_code != 200:
            print("HTTP", r.status_code, r.read().decode())
            continue
        event = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "conversation":
                    conversation = data["conversation_id"]
                elif event == "tool_call":
                    print("  [tool]", data["name"], json.dumps(data["args"]))
                elif event == "tool_result":
                    print("  [ok]" if data["ok"] else "  [BLOCKED]", json.dumps(data["data"])[:250])
                elif event == "text":
                    print("genie>", data["text"])
                elif event == "done":
                    print(f"  ({data['model_calls']} model calls, {data['tool_calls']} tool calls, {data['ms']} ms)")
                elif event == "error":
                    print("ERROR:", data["message"])