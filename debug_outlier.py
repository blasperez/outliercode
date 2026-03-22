import json
from pathlib import Path
import requests

CONFIG_PATH = Path.home() / ".outlier-cli" / "config.json"
cfg = json.loads(CONFIG_PATH.read_text())

BASE = "https://playground.outlier.ai"
http = requests.Session()
http.headers.update({
    "origin":       BASE,
    "referer":      f"{BASE}/conversation",
    "content-type": "application/json",
    "x-csrf-token": cfg["csrf"],
    "user-agent":   "Mozilla/5.0 (outlier-cli/0.1)",
})
http.cookies.set("_jwt",     cfg["jwt"],     domain="playground.outlier.ai")
http.cookies.set("_session", cfg["session"], domain="playground.outlier.ai")
http.cookies.set("_csrf",    cfg["csrf"],    domain="playground.outlier.ai")

# Usar la conversación existente
CONV_ID = "69bc89e87b8da499b437f5c0"
url = f"{BASE}/internal/experts/assistant/conversations/{CONV_ID}/turn-streaming"

# Solo el último mensaje
payload = {
    "model": "claude-opus-4-6",
    "messages": [{"role": "user", "content": "di solo: FUNCIONA"}],
    "max_tokens": 100,
    "stream": True,
}

print(f"POST {url}")
r = http.post(url, json=payload, headers={"accept": "text/event-stream"}, stream=True, timeout=30)
print(f"Status: {r.status_code}\n")

text = ""
for line in r.iter_lines():
    if not line:
        continue
    line = line.decode("utf-8") if isinstance(line, bytes) else line
    print(repr(line[:300]))
    if line.startswith("data: "):
        data = line[6:].strip()
        if data in ("[DONE]", ""):
            break
        try:
            obj = json.loads(data)
            if obj.get("type") == "content_block_delta":
                t = obj.get("delta", {}).get("text", "")
                text += t
                print(f"  → texto: {repr(t)}")
        except:
            pass

print(f"\nRespuesta final: {repr(text)}")
