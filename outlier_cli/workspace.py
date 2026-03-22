"""
workspace.py — Agente completo con historial por proyecto, lectura archivo por archivo,
selector de modelos y capacidades completas de edición.
"""

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from .client import CONFIG_PATH
from .agent import extract_files, save_files, print_tree
from .agent import bold, cyan, green, dim, yellow, red, IS_TTY

TEXT_EXTS = {
    ".py",".js",".ts",".jsx",".tsx",".html",".css",".json",".yaml",".yml",
    ".toml",".ini",".env",".sh",".bash",".rs",".go",".java",".cpp",".c",
    ".cs",".php",".rb",".sql",".md",".txt",".vue",".svelte",".kt",".swift",
    ".conf",".cfg",".xml",".svg",".ps1",".bat",".cmd",
}
IGNORE_DIRS  = {
    "node_modules", ".git", "__pycache__", ".venv", "venv", "dist",
    "build", ".next", ".mypy_cache", ".pytest_cache", ".idea", ".vscode",
}
HISTORY_FILE = ".outlier-history.json"
MAX_PROMPT_CHARS      = int(os.environ.get("OUTLIER_MAX_PROMPT_CHARS", "28000"))
MAX_CONTEXT_CHARS     = int(os.environ.get("OUTLIER_CONTEXT_CHARS", "12000"))
MAX_FILE_LIST_ITEMS   = int(os.environ.get("OUTLIER_MAX_FILE_LIST_ITEMS", "180"))
MAX_FILE_LIST_CHARS   = int(os.environ.get("OUTLIER_MAX_FILE_LIST_CHARS", "4500"))
MAX_EMBED_FILE_CHARS  = int(os.environ.get("OUTLIER_MAX_EMBED_FILE_CHARS", "4500"))
READ_CHUNK_CHARS      = int(os.environ.get("OUTLIER_READ_CHUNK_CHARS", "8000"))
READ_CHUNK_OVERLAP    = int(os.environ.get("OUTLIER_READ_CHUNK_OVERLAP", "350"))
SEND_DELAY_SECONDS    = float(os.environ.get("OUTLIER_SEND_DELAY_SECONDS", "1.0"))
CHUNK_MAX_RETRIES     = int(os.environ.get("OUTLIER_CHUNK_MAX_RETRIES", "8"))
CHUNK_RETRY_BASE_SEC  = float(os.environ.get("OUTLIER_CHUNK_RETRY_BASE_SEC", "2.0"))
CHUNK_RETRY_429_SEC   = float(os.environ.get("OUTLIER_CHUNK_RETRY_429_SEC", "8.0"))
CHUNK_RETRY_MAX_WAIT  = float(os.environ.get("OUTLIER_CHUNK_RETRY_MAX_WAIT", "90.0"))

OUTLIER_MODELS = [
    # Anthropic
    {"id": "claude-opus-4-6",              "name": "Claude Opus 4.6",          "company": "Anthropic"},
    {"id": "claude-sonnet-4-6",            "name": "Claude Sonnet 4.6",        "company": "Anthropic"},
    {"id": "claude-haiku-4-5-20251001",    "name": "Claude Haiku 4.5",         "company": "Anthropic"},
    {"id": "claude-opus-4-5-20251101",     "name": "Claude Opus 4.5",          "company": "Anthropic"},
    {"id": "claude-sonnet-4-5-20250929",   "name": "Claude Sonnet 4.5",        "company": "Anthropic"},
    {"id": "claude-opus-4-1-20250805",     "name": "Claude Opus 4.1",          "company": "Anthropic"},
    {"id": "claude-sonnet-4-20250514",     "name": "Claude Sonnet 4",          "company": "Anthropic"},
    # OpenAI
    {"id": "gpt-5.2-chat-latest",          "name": "GPT-5.2",                  "company": "OpenAI"},
    {"id": "gpt-5.2-2025-12-11",           "name": "GPT-5.2 (Thinking)",       "company": "OpenAI"},
    {"id": "gpt-5.1-chat-latest",          "name": "GPT-5.1",                  "company": "OpenAI"},
    {"id": "gpt-5.1-2025-11-13",           "name": "GPT-5.1 (Thinking)",       "company": "OpenAI"},
    {"id": "o3",                           "name": "o3",                        "company": "OpenAI"},
    {"id": "o4-mini",                      "name": "o4-mini",                   "company": "OpenAI"},
    # Google
    {"id": "gemini-3.1-pro-preview",       "name": "Gemini 3.1 Pro",           "company": "Google"},
    {"id": "gemini-3-pro-preview",         "name": "Gemini 3 Pro",             "company": "Google"},
    {"id": "gemini-3-flash",               "name": "Gemini 3 Flash",           "company": "Google"},
    {"id": "gemini-2.5-pro",               "name": "Gemini 2.5 Pro",           "company": "Google"},
    {"id": "gemini-2.5-flash",             "name": "Gemini 2.5 Flash",         "company": "Google"},
    # xAI
    {"id": "grok-3",                          "name": "Grok 3",                        "company": "xAI"},
    {"id": "grok-3-fast",                     "name": "Grok 3 Fast",                   "company": "xAI"},
    {"id": "grok-3-fast-reasoning",           "name": "Grok 3 Fast (Reasoning)",        "company": "xAI"},
    {"id": "grok-3-fast-non-reasoning",       "name": "Grok 3 Fast (Non-Reasoning)",    "company": "xAI"},
    {"id": "grok-4-1-fast-reasoning",      "name": "Grok 4.1 Fast (Reasoning)","company": "xAI"},
    {"id": "grok-4-1-fast-non-reasoning",  "name": "Grok 4.1 Fast",            "company": "xAI"},
    # DeepSeek
    {"id": "deepseek-v3p2",                "name": "DeepSeek v3.2",            "company": "DeepSeek"},
    # Moonshot
    {"id": "kimi-k2p5",                    "name": "Kimi K2.5",                "company": "Moonshot"},
    {"id": "kimi-k2-thinking",             "name": "Kimi K2 (Thinking)",       "company": "Moonshot"},
    # Microsoft
    {"id": "phi-4-multimodal-instruct",    "name": "Phi-4 Multimodal",         "company": "Microsoft"},
    # Mistral
    {"id": "voxtral-small-24b-2507",       "name": "Voxtral Small 1.0",        "company": "Mistral"},
]

# ── Proyecto ──────────────────────────────────────────────────────────

def read_project(project_dir: Path) -> dict[str, str]:
    files = {}
    try:
        for path in sorted(project_dir.rglob("*")):
            if not path.is_file():
                continue
            if any((p in IGNORE_DIRS) or p.endswith(".egg-info") for p in path.parts):
                continue
            if path.name in {HISTORY_FILE, ".DS_Store"}:
                continue
            # Incluir cualquier archivo de texto, sin importar extensión si es pequeño
            size = path.stat().st_size
            is_text = (path.suffix.lower() in TEXT_EXTS
                       or path.name.lower() in ("dockerfile","makefile","readme","license","gitignore")
                       or (not path.suffix and size < 10_000))
            if is_text and size < 200_000:
                try:
                    rel = str(path.relative_to(project_dir))
                    files[rel] = path.read_text(errors="replace")
                except Exception:
                    pass
    except Exception:
        pass
    return files


def progress_bar(current: int, total: int, width: int = 28) -> str:
    pct    = current / total if total else 1
    filled = int(width * pct)
    return f"[{'█'*filled}{'░'*(width-filled)}] {int(pct*100)}% ({current}/{total})"


# ── Historial ─────────────────────────────────────────────────────────

def load_history(project_dir: Path) -> tuple[list, str]:
    path = project_dir / HISTORY_FILE
    if path.exists():
        try:
            data    = json.loads(path.read_text(encoding="utf-8"))
            history = data.get("history", [])
            summary = data.get("summary", "")
            turns   = len(history) // 2
            if turns:
                print(dim(f"  💾 Historial cargado: {turns} turnos previos"))
            return history, summary
        except Exception:
            pass
    return [], ""


def save_history(project_dir: Path, history: list, summary: str = ""):
    path = project_dir / HISTORY_FILE
    try:
        trimmed = history[-80:] if len(history) > 80 else history
        path.write_text(json.dumps({
            "history": trimmed,
            "summary": summary,
            "turns":   len(trimmed) // 2,
        }, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _truncate_middle(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= 100:
        return text[:max_chars]
    head = int(max_chars * 0.65)
    tail = max_chars - head - 30
    return f"{text[:head]}\n...[recortado]...\n{text[-max(0, tail):]}"


def _format_file_list(pfiles: dict[str, str], max_items: int = MAX_FILE_LIST_ITEMS,
                      max_chars: int = MAX_FILE_LIST_CHARS) -> str:
    if not pfiles:
        return "  (vacío)"
    lines = []
    used = 0
    items = sorted(pfiles.items(), key=lambda kv: kv[0].lower())
    for idx, (fname, content) in enumerate(items):
        line = f"  - {fname} ({len(content):,} chars)"
        if idx >= max_items or used + len(line) + 1 > max_chars:
            remaining = len(items) - idx
            lines.append(f"  - ... (+{remaining} archivo(s) más)")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def _extract_focus_terms(text: str) -> list[str]:
    stop = {
        "para", "como", "donde", "cuando", "quiero", "puedes", "hacer",
        "archivo", "file", "read", "leer", "linea", "lineas", "codigo",
        "code", "error", "bug", "fix", "with", "from", "that", "this",
        "the", "and", "pero", "porque", "dame", "necesito", "quieres",
    }
    raw = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text.lower())
    seen = []
    for token in raw:
        if token in stop or token.isdigit():
            continue
        if token not in seen:
            seen.append(token)
        if len(seen) >= 10:
            break
    return seen


def _excerpt_content(content: str, query: str, max_chars: int = MAX_EMBED_FILE_CHARS) -> tuple[str, str]:
    if len(content) <= max_chars:
        return content, ""

    lines = content.splitlines()
    terms = _extract_focus_terms(query)
    snippets = []

    if terms:
        used_ranges = []
        for idx, line in enumerate(lines):
            low = line.lower()
            if not any(t in low for t in terms):
                continue
            a = max(0, idx - 6)
            b = min(len(lines), idx + 7)
            rng = (a, b)
            if rng in used_ranges:
                continue
            used_ranges.append(rng)
            block = "\n".join(f"{ln + 1:>5}: {lines[ln]}" for ln in range(a, b))
            snippets.append(f"# líneas {a + 1}-{b}\n{block}")
            if sum(len(s) for s in snippets) >= int(max_chars * 0.8):
                break

    if snippets:
        joined = "\n\n".join(snippets)
        joined = _truncate_middle(joined, max_chars)
        note = "[archivo grande recortado; se muestran líneas potencialmente relevantes]"
        return joined, note

    head = content[: int(max_chars * 0.65)]
    tail = content[-int(max_chars * 0.25):]
    text = f"{head}\n\n...[contenido omitido por tamaño]...\n\n{tail}"
    note = "[archivo grande recortado; se muestran inicio y final]"
    return text, note


def _chunk_content(content: str, chunk_chars: int = READ_CHUNK_CHARS,
                   overlap_chars: int = READ_CHUNK_OVERLAP) -> list[tuple[int, int, str]]:
    if len(content) <= chunk_chars:
        return [(1, content.count("\n") + 1, content)]

    chunks = []
    start = 0
    total = len(content)
    while start < total:
        rough_end = min(start + chunk_chars, total)
        end = rough_end
        if rough_end < total:
            boundary = content.rfind("\n", start + max(250, chunk_chars // 2), rough_end)
            if boundary > start:
                end = boundary + 1
        if end <= start:
            end = rough_end

        part = content[start:end]
        start_line = content.count("\n", 0, start) + 1
        end_line = start_line + part.count("\n")
        chunks.append((start_line, end_line, part))

        if end >= total:
            break
        nxt = max(end - overlap_chars, start + 1)
        start = nxt
    return chunks


def _chat_turn(client, history: list, system: str, user_msg: str, with_error: bool = False):
    safe_budget = max(2000, MAX_PROMPT_CHARS - len(system) - 300)
    if len(user_msg) > safe_budget:
        print(dim(f"  [contexto recortado a {safe_budget:,} chars para evitar error 500]"))
        user_msg = _truncate_middle(user_msg, safe_budget)

    history.append({"role": "user", "content": user_msg})
    print(f"\n{bold(cyan('modelo ›'))} ", end="", flush=True)
    chunks = []
    try:
        for chunk in client.chat(history, system=system, stream=True):
            print(chunk, end="", flush=True)
            chunks.append(chunk)
    except Exception as e:
        print(f"\n{red(f'❌ {e}')}")
        history.pop()
        return ("", str(e)) if with_error else ""
    print("\n")
    response = "".join(chunks)
    history.append({"role": "assistant", "content": response})
    return (response, "") if with_error else response


# ── Lectura de archivos ───────────────────────────────────────────────

def send_file(
    fname: str,
    content: str,
    client,
    history: list,
    system: str,
    label: str = "",
    start_chunk: int = 1,
) -> tuple[str, bool, int, int]:
    """Manda un archivo al modelo y devuelve la respuesta.
    Si el archivo es grande, lo envía en chunks para evitar 500 por contexto.
    """
    ext = Path(fname).suffix.lstrip(".")
    chunks = _chunk_content(content)
    header = label or f"Archivo: {fname}"

    if len(chunks) == 1:
        msg = f"{header}\n\n```{ext}\n{content}\n```"
        resp = _chat_turn(client, history, system, msg)
        if not resp:
            return "", False, 0, 1
        return resp, True, 1, 1

    print(dim(f"  [archivo grande detectado: {len(content):,} chars, {len(chunks)} chunks]"))
    last_response = ""
    total = len(chunks)
    start_chunk = max(1, min(start_chunk, total))
    if start_chunk > 1:
        print(dim(f"  [reanudar envío desde chunk {start_chunk}/{total}]"))
    last_ok = start_chunk - 1

    for idx in range(start_chunk, total + 1):
        l1, l2, part = chunks[idx - 1]
        is_last = idx == total
        if is_last:
            instr = (
                f"{header}\n"
                f"Chunk final {idx}/{total} del archivo `{fname}` (líneas {l1}-{l2}).\n"
                "Con este último chunk, analiza el archivo completo y responde normalmente."
            )
        else:
            instr = (
                f"{header}\n"
                f"Chunk {idx}/{total} del archivo `{fname}` (líneas {l1}-{l2}).\n"
                "Aún no es el final. Responde solo con una confirmación breve de recepción."
            )

        msg = f"{instr}\n\n```{ext}\n{part}\n```"
        response = ""
        err_msg = ""
        for attempt in range(1, CHUNK_MAX_RETRIES + 1):
            response, err_msg = _chat_turn(client, history, system, msg, with_error=True)
            if err_msg == "":
                break

            is_429 = "429" in err_msg
            base = CHUNK_RETRY_429_SEC if is_429 else CHUNK_RETRY_BASE_SEC
            wait_s = min(CHUNK_RETRY_MAX_WAIT, base * attempt)
            print(dim(
                f"  [reintentando chunk {idx}/{total} en {wait_s:.1f}s "
                f"(intento {attempt}/{CHUNK_MAX_RETRIES}, sin reiniciar desde 1)]"
            ))
            time.sleep(wait_s)

        if err_msg:
            print(red(f"  ❌ No pude completar el chunk {idx}/{total}."))
            return last_response, False, last_ok, total
        last_response = response
        last_ok = idx

        if not is_last and SEND_DELAY_SECONDS > 0:
            time.sleep(SEND_DELAY_SECONDS)

    return last_response, True, last_ok, total


def readall_interactive(project_dir: Path, client, history: list, system: str) -> str:
    """Lee archivos uno por uno, mostrando progreso. El modelo responde a cada uno."""
    pfiles = read_project(project_dir)
    if not pfiles:
        print(dim("  [proyecto vacío]\n"))
        return ""

    items = list(pfiles.items())
    total = len(items)
    print(f"\n{yellow(f'📂 Leyendo {total} archivos uno por uno...')}\n")

    last_response = ""
    for i, (fname, content) in enumerate(items):
        bar = progress_bar(i + 1, total)
        print(f"  {bar}  {dim(fname)}")

        is_last = (i == total - 1)
        if i == 0:
            label = f"📂 Leyendo proyecto '{project_dir.name}' — archivo 1/{total}: `{fname}`\nLee este archivo y espera los demás antes de responder."
        elif is_last:
            label = f"📂 Último archivo ({i+1}/{total}): `{fname}`\nYa tienes todos. Resume qué hace el proyecto y qué puedes mejorar."
        else:
            label = f"📂 Archivo {i+1}/{total}: `{fname}`\nSigue leyendo."

        last_response, _, _, _ = send_file(fname, content, client, history, system, label=label)
        if SEND_DELAY_SECONDS > 0:
            time.sleep(SEND_DELAY_SECONDS / 2)

    print(green("✅ Todos los archivos enviados\n"))
    return last_response


# ── Operaciones de sistema ────────────────────────────────────────────

RENAME_RE = re.compile(r'(?:RENAME|RENOMBRAR)[:\s]+`?([^\s`→\->]+)`?\s*(?:→|->|to|a)\s*`?([^\s`\n]+)`?', re.IGNORECASE)
DELETE_RE = re.compile(r'(?:DELETE|BORRAR|ELIMINAR)[:\s]+`?([^\s`\n,]+)`?', re.IGNORECASE)
MKDIR_RE  = re.compile(r'(?:MKDIR|CREAR CARPETA)[:\s]+`?([^\s`\n]+)`?', re.IGNORECASE)

def apply_fs_ops(response: str, project_dir: Path, yolo: bool = False) -> list:
    ops = []
    for m in RENAME_RE.finditer(response):
        old_n, new_n = m.group(1).strip().strip('`'), m.group(2).strip().strip('`')
        old_p, new_p = project_dir/old_n, project_dir/new_n
        if old_p.exists() and (yolo or _confirm(f"Renombrar {old_n} → {new_n}")):
            new_p.parent.mkdir(parents=True, exist_ok=True)
            old_p.rename(new_p)
            ops.append(f"renombrado: {old_n} → {new_n}")
            print(f"  {cyan('↩')} {dim(old_n)} → {bold(new_n)}")
    for m in DELETE_RE.finditer(response):
        fname = m.group(1).strip().strip('`')
        path  = project_dir/fname
        if path.exists() and (yolo or _confirm(f"Borrar {fname}")):
            path.unlink() if path.is_file() else shutil.rmtree(path)
            ops.append(f"borrado: {fname}")
            print(f"  {red('🗑')} {fname}")
    for m in MKDIR_RE.finditer(response):
        dname = m.group(1).strip().strip('`/')
        dpath = project_dir/dname
        if not dpath.exists() and (yolo or _confirm(f"Crear carpeta {dname}")):
            dpath.mkdir(parents=True, exist_ok=True)
            print(f"  {green('📂')} {dname}/")
    return ops

def _confirm(msg: str) -> bool:
    if not IS_TTY: return True
    print(f"  {yellow('?')} {msg} [S/n] ", end="", flush=True)
    try: return input().strip().lower() not in ("n","no")
    except EOFError: return True


# ── Auto-envío de archivos pedidos ───────────────────────────────────

def _detect_requested_files(response: str, pfiles: dict) -> dict:
    requested = {}
    patterns = [
        r'(?:necesito|enviame|muestrame|enviar|ver|puedes enviar|manda|send)[^\.\n]*?`([^`]+\.[a-zA-Z0-9]+)`',
        r'`([^`]+\.[a-zA-Z0-9]+)`[^\.\n]*?(?:para arreglar|es el que|contiene el bug|donde ocurre|necesito)',
        r'(?:archivo|file)\s+`([^`]+\.[a-zA-Z0-9]+)`',
    ]
    for pat in patterns:
        for m in re.finditer(pat, response, re.IGNORECASE):
            fname = m.group(1).strip()
            if fname in pfiles and fname not in requested:
                requested[fname] = pfiles[fname]
    return requested


def _parse_read_target(raw: str) -> tuple[str, tuple[int, int] | None]:
    raw = raw.strip().strip('"').strip("'")
    m = re.search(r":(\d+)-(\d+)$", raw)
    if not m:
        return raw, None
    base = raw[:m.start()].strip()
    a, b = int(m.group(1)), int(m.group(2))
    if not base:
        return raw, None
    lo, hi = (a, b) if a <= b else (b, a)
    return base, (lo, hi)


def _find_read_matches(project_dir: Path, pfiles: dict[str, str], target: str) -> list[tuple[str, str]]:
    direct = Path(target)
    if not direct.is_absolute():
        direct = project_dir / target

    if direct.exists() and direct.is_file():
        try:
            rel = str(direct.relative_to(project_dir))
        except ValueError:
            rel = direct.name
        return [(rel, direct.read_text(errors="replace"))]

    target_low = target.lower()
    target_name = Path(target).name.lower()
    matches = [
        (f, c) for f, c in pfiles.items()
        if target_low in f.lower()
        or Path(f).name.lower() == target_low
        or Path(f).name.lower() == target_name
    ]
    if matches:
        return matches

    found = list(project_dir.rglob(f"*{Path(target).name}"))
    disk_matches = []
    for fp in found:
        if fp.is_file() and not any((p in IGNORE_DIRS) or p.endswith(".egg-info") for p in fp.parts):
            try:
                rel = str(fp.relative_to(project_dir))
                disk_matches.append((rel, fp.read_text(errors="replace")))
            except Exception:
                pass
    return disk_matches


# ── Selector de modelos ───────────────────────────────────────────────

def select_model_interactive(current_model: str) -> str:
    print(bold("\n🤖 Selecciona el modelo:\n"))
    current_company = ""
    for i, m in enumerate(OUTLIER_MODELS):
        company = m.get("company", "")
        if company != current_company:
            print(f"  {dim(company)}")
            current_company = company
        marker = cyan("►") if m["id"] == current_model else " "
        print(f"    {marker} {i+1:2}. {bold(m['name'])}  {dim(m['id'])}")
    print()
    try:
        sel = input(f"Número [1-{len(OUTLIER_MODELS)}] o Enter para mantener: ").strip()
        if sel and sel.isdigit():
            idx = int(sel) - 1
            if 0 <= idx < len(OUTLIER_MODELS):
                chosen = OUTLIER_MODELS[idx]["id"]
                print(green(f"  [modelo: {chosen}]\n"))
                return chosen
    except (EOFError, ValueError):
        pass
    return current_model


# ── Agente principal ──────────────────────────────────────────────────


def init_project(project_dir: Path, client, history: list, system: str) -> str:
    """
    Analiza el proyecto leyendo solo los archivos clave para entender qué hace.
    Lee en orden de prioridad: config/manifest → entry points → README → samples.
    """
    pfiles = read_project(project_dir)
    if not pfiles:
        return "Proyecto vacío."

    # Prioridad de archivos que definen el propósito del proyecto
    PRIORITY = [
        # Config / manifest
        "manifest.json", "package.json", "pyproject.toml", "setup.py",
        "setup.cfg", "Cargo.toml", "go.mod", "pom.xml", "build.gradle",
        # Documentación
        "README.md", "README.txt", "README", "CHANGELOG.md",
        # Entry points comunes
        "index.js", "index.ts", "index.html", "main.js", "main.ts",
        "main.py", "app.py", "app.js", "app.ts", "server.js", "server.py",
        "background.js", "content.js", "popup.js", "popup.html",
        # Config de proyecto
        ".env.example", "config.js", "config.py", "config.json",
        "requirements.txt", "Pipfile",
    ]

    selected = {}
    total_chars = 0
    max_init = max(6000, min(16000, MAX_PROMPT_CHARS - 5000))

    # 1. Archivos de alta prioridad primero
    for pname in PRIORITY:
        for fname, fcontent in pfiles.items():
            if Path(fname).name.lower() == pname.lower() and fname not in selected:
                excerpt, _ = _excerpt_content(fcontent, "arquitectura proyecto", max_chars=2600)
                if total_chars + len(excerpt) < max_init:
                    selected[fname] = excerpt
                    total_chars += len(excerpt)

    # 2. Si quedan caracteres disponibles, agregar más archivos pequeños
    for fname, fcontent in pfiles.items():
        if fname not in selected and len(fcontent) < 4500:
            excerpt, _ = _excerpt_content(fcontent, "arquitectura proyecto", max_chars=2000)
            if total_chars + len(excerpt) < max_init:
                selected[fname] = excerpt
                total_chars += len(excerpt)

    # Construir contexto
    file_list = _format_file_list(pfiles)
    ctx = f"Proyecto: {project_dir.name}\nTotal archivos: {len(pfiles)}\n\nEstructura completa:\n{file_list}\n\nArchivos analizados ({len(selected)}):\n"
    for fname, fcontent in selected.items():
        ext = Path(fname).suffix.lstrip(".")
        ctx += f"\n--- {fname} ---\n```{ext}\n{fcontent}\n```"

    msg = (
        f"{ctx}\n\n"
        f"Analiza estos archivos y responde:\n"
        f"1. ¿Qué hace esta app/proyecto? (descripción breve)\n"
        f"2. ¿Qué tecnologías usa?\n"
        f"3. ¿Cuál es la estructura principal?\n"
        f"4. ¿Qué archivos son más importantes para hacer cambios?\n"
        f"5. ¿Hay algo que mejorar o que llame la atención?\n\n"
        f"Sé conciso. Después estaré listo para recibir instrucciones."
    )
    return _chat_turn(client, history, system, msg)

def run_workspace(client, project_dir: Path, yolo: bool = False):
    project_dir.mkdir(parents=True, exist_ok=True)

    if yolo:
        print(bold(f"\n🤖 Outlier Workspace {red('[--yolo]')} — {cyan(client.model)}"))
        print(yellow(f"   ⚡ {project_dir}"))
    else:
        print(bold(f"\n🤖 Outlier Workspace — {cyan(client.model)}"))
        print(dim(f"   {project_dir}"))

    print(dim("   /init · /readall · /read <archivo[:linea-linea]> · /files · /model · /cd [dir] · /mkdir [dir] · /reset · /undo · /quit\n"))

    SYSTEM = (
        "Eres un agente de programación experto con acceso completo al proyecto.\n\n"
        "CAPACIDADES:\n"
        "- Crear archivos nuevos\n"
        "- Editar archivos existentes (incluye SIEMPRE el contenido COMPLETO)\n"
        "- Renombrar: RENAME: `viejo.ext` → `nuevo.ext`\n"
        "- Borrar: DELETE: `archivo.ext`\n"
        "- Crear carpetas: MKDIR: `nombre`\n\n"
        "FORMATO para crear/editar archivos:\n"
        "`nombre.ext`\n"
        "```lang\n"
        "contenido completo aquí\n"
        "```\n\n"
        "Siempre explica brevemente qué cambiaste y por qué.\n"
    )

    history, project_summary = load_history(project_dir)
    last_saved: list[Path]   = []
    read_resume: dict[str, int] = {}

    while True:
        pfiles     = read_project(project_dir)
        file_list  = _format_file_list(pfiles)
        hint       = f"{project_dir.name} | {len(pfiles)} archivos | {client.model}"

        try:
            user_input = input(bold(f"\ntú [{dim(hint)}] › ")).strip()
        except EOFError:
            break

        if not user_input: continue

        # ── Comandos ─────────────────────────────────────────────────
        if user_input.startswith("/"):
            parts = user_input.split(None, 1)
            cmd, rest = parts[0], (parts[1] if len(parts) > 1 else "")

            if cmd in ("/quit", "/q", "/exit"):
                save_history(project_dir, history, project_summary)
                break

            elif cmd == "/init":
                print(yellow(f"\n🔍 Analizando proyecto '{project_dir.name}'...\n"))
                project_summary = init_project(project_dir, client, history, SYSTEM)
                save_history(project_dir, history, project_summary)
                print(green("✅ Proyecto inicializado — ya puedes pedir cambios\n"))

            elif cmd == "/files":
                print(bold(f"\n  📂 {project_dir.name}/\n"))
                for f in sorted(pfiles):
                    size = (project_dir/f).stat().st_size
                    print(f"  {cyan('•')} {f}  {dim(f'{size:,} b')}")
                print()

            elif cmd == "/readall":
                project_summary = readall_interactive(project_dir, client, history, SYSTEM)
                save_history(project_dir, history, project_summary)

            elif cmd == "/read":
                if not rest:
                    print(dim("  Uso: /read nombre_archivo.ext[:100-200]\n"))
                    continue
                target, line_range = _parse_read_target(rest)
                matches = _find_read_matches(project_dir, pfiles, target)

                if not matches:
                    print(red(f"  ❌ No encontré '{target}' en {project_dir}\n"))
                    # Mostrar archivos disponibles como ayuda
                    print(dim("  Archivos disponibles:"))
                    for f in sorted(pfiles)[:10]:
                        print(dim(f"    {f}"))
                    if len(pfiles) > 10:
                        print(dim(f"    ... y {len(pfiles)-10} más (/files para ver todos)"))
                    print()
                    continue

                for fname, fcontent in matches:
                    send_name = fname
                    send_content = fcontent
                    if line_range:
                        lo, hi = line_range
                        lines = fcontent.splitlines()
                        if lines:
                            lo = max(1, min(lo, len(lines)))
                            hi = max(lo, min(hi, len(lines)))
                            send_content = "\n".join(lines[lo-1:hi])
                            send_name = f"{fname}:{lo}-{hi}"

                    print(f"\n{yellow(f'📄 Enviando {fname}...')}")
                    resume_key = send_name
                    start_chunk = read_resume.get(resume_key, 1)
                    _, completed, last_ok, total = send_file(
                        send_name,
                        send_content,
                        client,
                        history,
                        SYSTEM,
                        label=f"Lee este archivo y comenta qué hace:\n`{send_name}`",
                        start_chunk=start_chunk,
                    )
                    if completed:
                        read_resume.pop(resume_key, None)
                    else:
                        next_chunk = min(last_ok + 1, total)
                        read_resume[resume_key] = next_chunk
                        print(yellow(
                            f"  [pendiente: vuelve a correr /read {send_name} y continuará en chunk {next_chunk}/{total}]"
                        ))
                    save_history(project_dir, history, project_summary)
                    # /read es solo diagnóstico: no escribir archivos automáticamente.

            elif cmd == "/model":
                new_model = select_model_interactive(client.model)
                if new_model != client.model:
                    client.model = new_model
                    # Guardar en config
                    if CONFIG_PATH.exists():
                        cfg = json.loads(CONFIG_PATH.read_text())
                        cfg["model"] = new_model
                        CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
                    # Reiniciar conversación para el nuevo modelo
                    client.new_conv()
                    print(green(f"  [guardado como default: {new_model}]\n"))

            elif cmd == "/cd":
                save_history(project_dir, history, project_summary)
                project_dir = project_dir.parent if rest == ".." else project_dir / rest
                project_dir.mkdir(parents=True, exist_ok=True)
                history, project_summary = load_history(project_dir)
                read_resume.clear()
                client.new_conv()
                turns = len(history) // 2
                msg   = f"{turns} turnos previos" if turns else "proyecto nuevo"
                print(green(f"  [→ {project_dir.name} | {msg}]\n"))

            elif cmd == "/mkdir":
                (project_dir / rest).mkdir(parents=True, exist_ok=True)
                print(green(f"  [📂 {rest}/]\n"))

            elif cmd == "/reset":
                history.clear()
                project_summary = ""
                read_resume.clear()
                save_history(project_dir, [], "")
                client.new_conv()
                print(dim("  [historial limpiado]\n"))

            elif cmd == "/undo":
                for p in last_saved:
                    if p.exists():
                        p.unlink()
                        print(dim(f"  [eliminado: {p.name}]"))
                last_saved = []
                print()

            else:
                print(dim("  Comandos: /readall /read <archivo[:100-200]> /files /model /cd /mkdir /reset /undo /quit\n"))
            continue

        # ── Construir contexto y mandar al modelo ─────────────────────
        # Incluir contenido recortado de archivos mencionados por nombre
        content_ctx = ""
        user_low = user_input.lower()
        matches = []
        for fname, fcontent in pfiles.items():
            if fname.lower() in user_low or Path(fname).name.lower() in user_low:
                matches.append((fname, fcontent))

        for fname, fcontent in matches[:4]:
            ext = Path(fname).suffix.lstrip(".")
            excerpt, note = _excerpt_content(fcontent, user_input)
            note_line = f"{note}\n" if note else ""
            chunk = f"\n\n--- {fname} ---\n{note_line}```{ext}\n{excerpt}\n```"
            if len(content_ctx) + len(chunk) > MAX_CONTEXT_CHARS:
                break
            content_ctx += chunk

        ctx = f"Proyecto: {project_dir.name}\nArchivos:\n{file_list}{content_ctx}"
        if project_summary:
            ctx = f"[Resumen previo del proyecto]\n{project_summary}\n\n" + ctx

        msg = f"[PROYECTO]\n{ctx}\n\n[INSTRUCCIÓN]\n{user_input}"
        response = _chat_turn(client, history, SYSTEM, msg)
        if not response:
            continue
        save_history(project_dir, history, project_summary)

        # Operaciones de sistema
        ops = apply_fs_ops(response, project_dir, yolo=yolo)
        if ops: print()

        # Guardar archivos generados
        preferred_target = matches[0][0] if len(matches) == 1 else ""
        new_files = extract_files(response, target_filename=preferred_target)
        if new_files:
            saved = save_files(new_files, base_dir=project_dir)
            last_saved = saved
            print_tree(saved, base_dir=project_dir)

        # Auto-enviar archivos pedidos por el modelo
        requested = _detect_requested_files(response, pfiles)
        if requested:
            names = ", ".join(requested.keys())
            print(yellow(f"  📤 Auto-enviando: {names}\n"))
            for fname, fcontent in requested.items():
                resp2, _, _, _ = send_file(
                    fname,
                    fcontent,
                    client,
                    history,
                    SYSTEM,
                    label=f"Aquí está `{fname}` que pediste:",
                )
                save_history(project_dir, history, project_summary)
                auto_new = extract_files(resp2, target_filename=fname)
                if auto_new:
                    saved2 = save_files(auto_new, base_dir=project_dir)
                    last_saved = saved2
                    print_tree(saved2, base_dir=project_dir)
