"""
Servidor local para outlier-cli.
Recibe credenciales de la extensión de Chrome y actualiza config.json.

Uso: outlier auth --listen
     (o directamente: python -m outlier_cli.server)
"""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CONFIG_PATH = Path.home() / ".outlier-cli" / "config.json"
PORT = 59842


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # silenciar logs del servidor

    def do_OPTIONS(self):
        # CORS para la extensión
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if self.path != "/update":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body   = self.rfile.read(length)

        try:
            data = json.loads(body)

            # Leer config existente y actualizar
            cfg = {}
            if CONFIG_PATH.exists():
                cfg = json.loads(CONFIG_PATH.read_text())

            cfg.update({
                "cookie":          data.get("cookie", cfg.get("cookie", "")),
                "csrf":            data.get("csrf",   cfg.get("csrf",   "")),
                "model":           data.get("model",  cfg.get("model",  "claude-opus-4-6")),
                "model_id":        data.get("modelId", cfg.get("model_id", "")),
                "conversation_id": data.get("conversationId", cfg.get("conversation_id", "")),
            })

            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
            CONFIG_PATH.chmod(0o600)

            print(f"\r✅ Credenciales actualizadas — conv: {data.get('conversationId', '?')[:16]}...  ", end="", flush=True)

        except Exception as e:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(str(e).encode())


def run_server(port=PORT):
    server = HTTPServer(("localhost", port), Handler)
    print(f"🔌 Outlier CLI escuchando en localhost:{port}")
    print("   Abre el playground y escribe algo — se sincronizará automáticamente")
    print("   Ctrl+C para detener\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[servidor detenido]")


if __name__ == "__main__":
    run_server()
