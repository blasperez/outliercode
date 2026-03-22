"""Comandos del CLI con soporte de creación automática de archivos."""

import json
import re
import sys
from pathlib import Path

from .client import OutlierClient, CONFIG_PATH, DEFAULT_MODEL
from .agent  import auto_save, extract_files, bold, cyan, green, dim, yellow, IS_TTY

def red(t): return f"\033[31m{t}\033[0m" if IS_TTY else t


def _infer_target_filename(text: str) -> str:
    if not text:
        return ""
    candidates = []
    for m in re.finditer(r'`([^`\n]+\.[A-Za-z0-9_]+)`', text):
        candidates.append(m.group(1).strip())
    for m in re.finditer(r'\b([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]{1,8})\b', text):
        candidates.append(m.group(1).strip())
    for cand in reversed(candidates):
        low = cand.lower()
        if low.startswith(("http://", "https://", "www.")):
            continue
        if "/" in cand or "\\" in cand or "_" in cand:
            return cand.replace("\\", "/")
    for cand in reversed(candidates):
        low = cand.lower()
        if not low.startswith(("http://", "https://", "www.")):
            return cand.replace("\\", "/")
    return ""


# ── auth ──────────────────────────────────────────────────────────────

def cmd_auth(args):
    if getattr(args, "listen", False):
        from .server import run_server
        run_server()
        return

    if getattr(args, "auto", False):
        from .auto_auth import run_auto_auth
        run_auto_auth(profile=getattr(args, "profile", "Profile 73"))
        return

    if getattr(args, "setup", False):
        cmd_auth_setup()
        return

    # Manual
    print(bold("\n🔑 outlier auth\n"))
    print("F12 → Network → Fetch/XHR → clic en turn-streaming → Headers\n")
    print("  1. Copia la línea completa: " + bold("cookie: _tt_enable..."))
    print("  2. Copia el header:         " + bold("x-csrf-token\n"))

    cookie = input("cookie: ").strip()
    if cookie.lower().startswith("cookie:"):
        cookie = cookie[7:].strip()
    csrf = input("x-csrf-token: ").strip()

    if not cookie:
        print(red("❌ Cookie obligatoria."))
        sys.exit(1)

    print(f"\nModelo [{DEFAULT_MODEL}]: ", end="")
    model = input().strip() or DEFAULT_MODEL

    _save_config(cookie=cookie, csrf=csrf, model=model)
    print(green(f"\n✅ Guardado en {CONFIG_PATH}"))
    print(f"\nCorre: {cyan('outlier chat')}\n")


def cmd_auth_setup():
    if not CONFIG_PATH.exists():
        print(red("❌ Primero corre: outlier auth"))
        sys.exit(1)
    cfg    = json.loads(CONFIG_PATH.read_text())
    client = OutlierClient.from_config()
    print(bold("\n🔎 Buscando conversation ID...\n"))
    r = client.http.get(
        "https://playground.outlier.ai/internal/experts/assistant/conversations/",
        timeout=20
    )
    r.raise_for_status()
    data  = r.json()
    items = data if isinstance(data, list) else (data.get("conversations") or data.get("data") or [])
    if not items:
        print(red("❌ No hay conversaciones."))
        sys.exit(1)
    for item in items:
        cid   = item.get("id") or item.get("_id")
        title = item.get("title","sin título")
        print(f"  Probando: {dim(cid)} — {title}")
        url = f"https://playground.outlier.ai/internal/experts/assistant/conversations/{cid}/turn-streaming"
        mid = cfg.get("model_id","6984f819cfe8911f7189318e")
        mod = cfg.get("model","claude-opus-4-6")
        payload = {
            "isMysteryModel": False, "model": mod, "modelId": mid,
            "prompt": {"model": mod,"turnType":"Text","modelId": mid,"text":"OK"},
            "turnMode":"Normal","turnType":"Text",
        }
        try:
            resp = client.http.post(url, json=payload, headers={"accept":"text/event-stream"}, stream=True, timeout=15)
            text = ""
            for line in resp.iter_lines():
                if not line: continue
                line = line.decode() if isinstance(line,bytes) else line
                if line.startswith("data: "):
                    d = line[6:].strip()
                    if d == "[DONE]": break
                    try:
                        obj = json.loads(d)
                        text += obj["choices"][0].get("delta",{}).get("content","")
                    except: pass
            if text:
                print(green(f"  ✅ Funciona! ({repr(text[:30])})"))
                cfg["conversation_id"] = cid
                CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
                print(green(f"\n  Guardado. Ya puedes usar: {cyan('outlier chat')}\n"))
                return
            else:
                print(dim(f"  → sin respuesta"))
        except Exception as e:
            print(dim(f"  → {str(e)[:50]}"))
    print(red("\n❌ Ninguna funcionó. Crea un nuevo chat en el playground y vuelve a correr outlier auth --setup\n"))


def _save_config(**kwargs):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if CONFIG_PATH.exists():
        existing = json.loads(CONFIG_PATH.read_text())
    existing.update(kwargs)
    CONFIG_PATH.write_text(json.dumps(existing, indent=2))
    CONFIG_PATH.chmod(0o600)


# ── chat ──────────────────────────────────────────────────────────────

def cmd_chat(client: OutlierClient, args):
    system    = getattr(args, "system", "") or ""
    no_stream = getattr(args, "no_stream", False)
    no_save   = getattr(args, "no_save", False)

    print(bold(f"\n💬 Outlier Chat — {cyan(client.model)}"))
    print(dim("  /clear · /save <archivo> · /out <carpeta> · /model <id> · /quit\n"))

    history       = []
    last_response = ""
    output_dir    = Path.cwd()

    while True:
        try:
            user_input = input(bold("tú › ")).strip()
        except EOFError:
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            parts = user_input.split(None, 1)
            cmd   = parts[0]
            rest  = parts[1] if len(parts) > 1 else ""

            if cmd in ("/quit","/q","/exit"):
                break
            elif cmd == "/clear":
                history.clear()
                client.new_conv()
                print(dim("  [nueva conversación]\n"))
            elif cmd == "/save":
                fname = rest or "respuesta.txt"
                Path(fname).write_text(last_response, encoding="utf-8")
                print(green(f"  [guardado en {fname}]\n"))
            elif cmd == "/out":
                output_dir = Path(rest) if rest else Path.cwd()
                print(dim(f"  [carpeta de salida: {output_dir}]\n"))
            elif cmd == "/model":
                if rest:
                    client.model = rest
                    print(dim(f"  [modelo: {rest}]\n"))
            else:
                print(dim(f"  [desconocido: {cmd}]\n"))
            continue

        history.append({"role":"user","content":user_input})
        print(f"\n{bold(cyan('modelo ›'))} ", end="", flush=True)

        chunks = []
        try:
            if no_stream:
                last_response = client.chat(history, system=system, stream=False)
                print(last_response)
            else:
                for chunk in client.chat(history, system=system, stream=True):
                    print(chunk, end="", flush=True)
                    chunks.append(chunk)
                last_response = "".join(chunks)
        except Exception as e:
            print(red(f"\n❌ {e}"))
            history.pop()
            continue

        print("\n")
        history.append({"role":"assistant","content":last_response})

        # Auto-detectar y guardar archivos
        if not no_save:
            target = _infer_target_filename(user_input)
            files = extract_files(last_response, target_filename=target)
            if files:
                auto_save(last_response, output_dir=output_dir, confirm=False, target_filename=target)


# ── ask ───────────────────────────────────────────────────────────────

def cmd_ask(client: OutlierClient, args):
    prompt = getattr(args, "prompt", "") or ""
    if not prompt and not sys.stdin.isatty():
        prompt = sys.stdin.read().strip()
    if not prompt:
        print(red("❌ Falta el prompt."), file=sys.stderr)
        sys.exit(1)

    system    = getattr(args, "system", "") or ""
    save_path = getattr(args, "save", "") or ""
    no_stream = getattr(args, "no_stream", False)
    out_dir   = Path(getattr(args, "out", "") or Path.cwd())
    no_save   = getattr(args, "no_save", False)

    if IS_TTY:
        print(dim(f"\n[{client.model}]\n"), file=sys.stderr)

    messages = [{"role":"user","content":prompt}]
    chunks   = []

    if no_stream:
        resp = client.chat(messages, system=system, stream=False)
        print(resp)
        chunks = [resp]
    else:
        for chunk in client.chat(messages, system=system, stream=True):
            print(chunk, end="", flush=True)
            chunks.append(chunk)
        print()

    response = "".join(chunks)

    if save_path:
        Path(save_path).write_text(response, encoding="utf-8")
        if IS_TTY:
            print(green(f"\n✅ Guardado en {save_path}"), file=sys.stderr)
    elif not no_save:
        target = _infer_target_filename(prompt)
        files = extract_files(response, target_filename=target)
        if files:
            auto_save(response, output_dir=out_dir, confirm=False, target_filename=target)


# ── review ────────────────────────────────────────────────────────────

def cmd_review(client: OutlierClient, args):
    path = Path(args.file)
    if not path.exists():
        print(red(f"❌ No encontré: {args.file}"), file=sys.stderr)
        sys.exit(1)

    content   = path.read_text(errors="replace")
    ext       = path.suffix.lstrip(".") or "text"
    prompt_t  = getattr(args, "prompt", "Revisa este código y da retroalimentación detallada.")
    prompt    = f"{prompt_t}\n\n```{ext}\n{content}\n```"
    save_path = getattr(args, "save", "") or ""
    out_dir   = Path(getattr(args, "out", "") or Path.cwd())

    if IS_TTY:
        print(dim(f"\n[revisando {path.name} con {client.model}]\n"), file=sys.stderr)

    chunks = []
    for chunk in client.chat([{"role":"user","content":prompt}], stream=True):
        print(chunk, end="", flush=True)
        chunks.append(chunk)
    print()

    response = "".join(chunks)

    if save_path:
        Path(save_path).write_text(response, encoding="utf-8")
        if IS_TTY:
            print(green(f"\n✅ Guardado en {save_path}"), file=sys.stderr)
    else:
        target_path = str(Path(args.file)).replace("\\", "/")
        target = Path(target_path).name if Path(target_path).is_absolute() else target_path
        files = extract_files(response, target_filename=target)
        if files:
            auto_save(response, output_dir=out_dir, confirm=False, target_filename=target)


# ── save ──────────────────────────────────────────────────────────────

def cmd_save(client: OutlierClient, args):
    ext  = Path(args.output).suffix.lstrip(".")
    langs = {"py":"Python","js":"JavaScript","ts":"TypeScript","sh":"Bash",
             "md":"Markdown","html":"HTML","css":"CSS","json":"JSON",
             "rs":"Rust","go":"Go","jsx":"React","tsx":"React TypeScript"}
    lang   = langs.get(ext,"")
    system = getattr(args,"system","") or (
        f"Responde SOLO con el código {lang}, sin explicaciones ni markdown fences." if lang else ""
    )

    if IS_TTY:
        print(dim(f"\n[generando {args.output} con {client.model}]\n"), file=sys.stderr)

    chunks = []
    for chunk in client.chat([{"role":"user","content":args.prompt}], system=system, stream=True):
        print(chunk, end="", flush=True)
        chunks.append(chunk)
    print()

    content = "".join(chunks)
    lines   = content.strip().splitlines()
    if lines and lines[0].startswith("```"):  lines = lines[1:]
    if lines and lines[-1].strip() == "```":  lines = lines[:-1]
    content = "\n".join(lines) + "\n"

    Path(args.output).write_text(content, encoding="utf-8")
    if IS_TTY:
        print(green(f"\n✅ Guardado en {args.output}"), file=sys.stderr)


# ── code (nuevo — modo agente) ────────────────────────────────────────

def cmd_code(client: OutlierClient, args):
    """
    Modo agente: genera un proyecto completo y crea todos los archivos.
    Similar a Claude Code / Codex CLI.
    """
    prompt  = args.prompt
    out_dir = Path(args.out) if getattr(args,"out","") else Path.cwd()
    system  = (
        "Eres un asistente de programación experto. "
        "Cuando generes código, SIEMPRE incluye el nombre del archivo antes de cada bloque, "
        "usando el formato:\n\n"
        "`nombre_archivo.ext`\n```lang\n...código...\n```\n\n"
        "Crea todos los archivos necesarios para un proyecto funcional completo."
    )

    if IS_TTY:
        print(dim(f"\n[{client.model}] generando proyecto...\n"), file=sys.stderr)

    chunks = []
    for chunk in client.chat([{"role":"user","content":prompt}], system=system, stream=True):
        print(chunk, end="", flush=True)
        chunks.append(chunk)
    print()

    response = "".join(chunks)
    saved    = auto_save(response, output_dir=out_dir, confirm=False)

    if not saved:
        print(dim("\n(No se detectaron archivos para guardar)\n"))


# ── models ────────────────────────────────────────────────────────────

def cmd_models(client: OutlierClient):
    print(bold("\nModelos disponibles:\n"))
    for m in client.list_models():
        mid  = m["id"]
        mark = cyan("●") if mid == client.model else " "
        print(f"  {mark} {bold(mid)}  {dim(m.get('name',''))}")
    print(f"\n  Actual: {cyan(client.model)}\n")

# ── workspace (agente interactivo) ───────────────────────────────────

def cmd_workspace(client: OutlierClient, args):
    from .workspace import run_workspace
    out_dir = Path(getattr(args, "out", "") or Path.cwd())
    yolo    = getattr(args, "yolo", False)
    run_workspace(client, project_dir=out_dir, yolo=yolo)
