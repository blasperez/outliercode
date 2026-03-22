"""
Cliente Outlier Playground.
"""
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Iterator

import requests

CONFIG_PATH = Path.home() / ".outlier-cli" / "config.json"
BASE        = "https://playground.outlier.ai"
CONVS_URL   = f"{BASE}/internal/experts/assistant/conversations/"
DEFAULT_MODEL    = "claude-opus-4-6"
DEFAULT_MODEL_ID = "6984f819cfe8911f7189318e"
MAX_PROMPT_CHARS = int(os.environ.get("OUTLIER_MAX_PROMPT_CHARS", "28000"))
MAX_RETRIES      = int(os.environ.get("OUTLIER_MAX_RETRIES", "3"))

class OutlierAuthError(Exception): pass

class OutlierClient:
    def __init__(self, cookie, csrf, model=DEFAULT_MODEL,
                 model_id=DEFAULT_MODEL_ID, conversation_id=""):
        self.model    = model
        self.model_id = model_id
        self._conv_id = conversation_id
        self.http = requests.Session()
        self.http.headers.update({
            "origin":          BASE,
            "referer":         f"{BASE}/conversation",
            "content-type":    "application/json",
            "x-csrf-token":    csrf,
            "cookie":          cookie,
            "user-agent":      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
            "accept-language": "es-MX,es;q=0.9",
        })

    @staticmethod
    def _cookie_from_parts(jwt: str, session: str, csrf: str) -> str:
        if not jwt or not session:
            return ""
        parts = [f"_jwt={jwt}", f"_session={session}"]
        if csrf:
            parts.append(f"_csrf={csrf}")
        return "; ".join(parts)

    @classmethod
    def from_config(cls, model_override=""):
        cfg = {}
        if CONFIG_PATH.exists():
            cfg = json.loads(CONFIG_PATH.read_text())

        csrf = (
            os.environ.get("OUTLIER_CSRF", "")
            or cfg.get("csrf", "")
            or cfg.get("x_csrf_token", "")
        )
        cookie = os.environ.get("OUTLIER_COOKIE", "") or cfg.get("cookie", "")
        if not cookie:
            jwt = os.environ.get("OUTLIER_JWT", "") or cfg.get("jwt", "")
            session = os.environ.get("OUTLIER_SESSION", "") or cfg.get("session", "")
            cookie = cls._cookie_from_parts(jwt, session, csrf)

        model    = model_override or cfg.get("model", DEFAULT_MODEL)
        model_id = cfg.get("model_id", DEFAULT_MODEL_ID)
        conv_id  = cfg.get("conversation_id", "")
        if not cookie:
            print("Sin credenciales. Corre:  outlier auth", file=sys.stderr)
            sys.exit(1)
        return cls(cookie=cookie, csrf=csrf, model=model,
                   model_id=model_id, conversation_id=conv_id)

    def get_conv_id(self):
        if not self._conv_id:
            self._conv_id = self._fetch_latest_conv()
        return self._conv_id

    def _fetch_latest_conv(self):
        r = self.http.get(CONVS_URL, timeout=20)
        if r.status_code == 401: raise OutlierAuthError("Sesion expirada.")
        r.raise_for_status()
        data  = r.json()
        items = data if isinstance(data, list) else (data.get("conversations") or data.get("data") or [])
        if not items:
            raise RuntimeError("No hay conversaciones. Crea un chat en el playground.")
        item = items[0]
        return item.get("id") or item.get("_id")

    def new_conv(self):
        self._conv_id = ""
        if CONFIG_PATH.exists():
            cfg = json.loads(CONFIG_PATH.read_text())
            cfg.pop("conversation_id", None)
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2))

    def chat(self, messages, system="", stream=True, max_tokens=4096):
        conv_id = self.get_conv_id()
        url     = f"{CONVS_URL}{conv_id}/turn-streaming"

        last = next((m["content"] for m in reversed(messages) if m["role"]=="user"), messages[-1]["content"])

        if system:
            text = f"{system}\n\n{last}"
        else:
            text = last

        # Sanitizar: eliminar caracteres de control que rompen el JSON de Outlier
        text = text.encode("utf-8", errors="replace").decode("utf-8")
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
        if len(text) > MAX_PROMPT_CHARS:
            raise RuntimeError(
                f"Prompt demasiado grande ({len(text):,} chars). "
                f"Límite actual: {MAX_PROMPT_CHARS:,}. Usa chunking o reduce contexto."
            )

        payload = {
            "isMysteryModel": False,
            "model":    self.model,
            "modelId":  self.model_id,
            "prompt": {
                "model":    self.model,
                "turnType": "Text",
                "modelId":  self.model_id,
                "text":     text,
            },
            "turnMode": "Normal",
            "turnType": "Text",
        }

        # Serializar manualmente con ensure_ascii=False para manejar unicode correctamente
        payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        last_err = None
        for attempt in range(MAX_RETRIES):
            try:
                r = self.http.post(
                    url,
                    data=payload_bytes,
                    headers={"accept": "text/event-stream", "content-type": "application/json"},
                    stream=True,
                    timeout=120,
                )
            except requests.RequestException as e:
                last_err = e
                if attempt >= MAX_RETRIES - 1:
                    break
                time.sleep(min(2.0 * (2 ** attempt), 8.0))
                continue

            if r.status_code == 401:
                raise OutlierAuthError("Sesion expirada. Corre: outlier auth")
            if r.status_code == 403:
                raise RuntimeError("Error 403: JWT expirado. Corre: outlier auth")
            if r.status_code in (429, 500, 502, 503, 504):
                last_err = RuntimeError(f"Error {r.status_code}: {r.text[:300]}")
                retry_after = 0.0
                if r.status_code == 429:
                    try:
                        retry_after = float(r.headers.get("Retry-After", "0") or "0")
                    except (TypeError, ValueError):
                        retry_after = 0.0
                r.close()
                if attempt >= MAX_RETRIES - 1:
                    break
                wait_s = max(retry_after, min(2.0 * (2 ** attempt), 12.0))
                time.sleep(wait_s)
                continue
            if not r.ok:
                raise RuntimeError(f"Error {r.status_code}: {r.text[:300]}")

            if stream:
                return self._sse(r)
            return "".join(self._sse(r))

        raise RuntimeError(f"Fallo tras {MAX_RETRIES} intento(s): {last_err}")

    def _sse(self, r) -> Iterator[str]:
        for raw in r.iter_lines():
            if not raw: continue
            line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
            if not line.startswith("data: "): continue
            data = line[6:].strip()
            if data == "[DONE]": break
            try:
                obj  = json.loads(data)
                text = obj["choices"][0].get("delta",{}).get("content","")
                if text: yield text
            except: continue

    def list_models(self):
        return [
            {"id":"claude-opus-4-6",  "name":"Claude Opus 4.6"},
            {"id":"claude-sonnet-4-6","name":"Claude Sonnet 4.6"},
            {"id":"claude-haiku-4-5-20251001","name":"Claude Haiku 4.5"},
        ]
