"""Debug: prueba mandar un archivo directamente a Outlier para ver qué falla."""
import json, re, sys
from pathlib import Path
import requests

CONFIG_PATH = Path.home() / ".outlier-cli" / "config.json"
cfg = json.loads(CONFIG_PATH.read_text())

BASE = "https://playground.outlier.ai"
http = requests.Session()
http.headers.update({
    "origin": BASE, "referer": f"{BASE}/conversation",
    "x-csrf-token": cfg["csrf"],
    "cookie": cfg["cookie"],
    "user-agent": "Mozilla/5.0",
})

conv_id = cfg.get("conversation_id", "")
if not conv_id:
    r = http.get(f"{BASE}/internal/experts/assistant/conversations/", timeout=20)
    conv_id = r.json()[0]["id"]

# Leer el archivo
fname = sys.argv[1] if len(sys.argv) > 1 else "background.js"
fpath = Path(fname)
if not fpath.exists():
    print(f"No existe: {fname}")
    sys.exit(1)

raw = fpath.read_bytes()
print(f"Tamaño: {len(raw):,} bytes")

# Detectar caracteres problemáticos
text = raw.decode("utf-8", errors="replace")
null_count = text.count('\x00')
ctrl_count = len(re.findall(r'[\x01-\x08\x0b\x0c\x0e-\x1f]', text))
print(f"Nulos: {null_count}, Control chars: {ctrl_count}")

# Limpiar
text = text.replace('\x00', '')
text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)

# Intentar con solo primeras 500 chars
for size in [500, 2000, 5000, 10000, 50000, len(text)]:
    chunk = text[:size]
    payload = {
        "isMysteryModel": False,
        "model": cfg.get("model", "claude-opus-4-6"),
        "modelId": cfg.get("model_id", "6984f819cfe8911f7189318e"),
        "prompt": {
            "model": cfg.get("model", "claude-opus-4-6"),
            "turnType": "Text",
            "modelId": cfg.get("model_id", "6984f819cfe8911f7189318e"),
            "text": f"Confirma recibido (solo di OK):\n```js\n{chunk}\n```",
        },
        "turnMode": "Normal",
        "turnType": "Text",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    url = f"{BASE}/internal/experts/assistant/conversations/{conv_id}/turn-streaming"
    r = http.post(url, data=body,
                  headers={"accept": "text/event-stream", "content-type": "application/json"},
                  stream=True, timeout=30)
    
    resp_text = ""
    for line in r.iter_lines():
        if line:
            line = line.decode("utf-8", errors="replace")
            if line.startswith("data: "):
                try:
                    obj = json.loads(line[6:])
                    resp_text += obj["choices"][0].get("delta",{}).get("content","")
                except: pass

    if r.status_code == 200 and resp_text:
        print(f"✅ {size:,} chars funciona")
    else:
        print(f"❌ {size:,} chars falla — status: {r.status_code}")
        if size == 500:
            print(f"  Respuesta: {r.text[:200]}")
        break

print(f"\nTotal archivo: {len(text):,} chars")
