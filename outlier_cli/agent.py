"""
agent.py — Parsea respuestas del modelo y crea archivos reales.

Estrategia de detección de nombres:
- Busca `nombre.ext` en backticks en cualquier línea hasta 200 chars antes del bloque
- También detecta **nombre**, File: nombre, comentarios al inicio del bloque
"""

import re
import sys
from pathlib import Path

EXT_MAP = {
    "python":"py","py":"py","javascript":"js","js":"js","typescript":"ts","ts":"ts",
    "jsx":"jsx","tsx":"tsx","html":"html","css":"css","json":"json","yaml":"yaml",
    "yml":"yml","toml":"toml","ini":"ini","bash":"sh","sh":"sh","shell":"sh",
    "rust":"rs","rs":"rs","go":"go","java":"java","cpp":"cpp","c":"c","cs":"cs",
    "php":"php","ruby":"rb","rb":"rb","sql":"sql","md":"md","markdown":"md",
    "dockerfile":"Dockerfile","text":"txt","txt":"txt","env":"env","vue":"vue",
    "svelte":"svelte","kotlin":"kt","swift":"swift",
}

IS_TTY = sys.stdout.isatty()
def _c(code,t): return f"\033[{code}m{t}\033[0m" if IS_TTY else t
def green(t):  return _c("32",t)
def cyan(t):   return _c("36",t)
def yellow(t): return _c("33",t)
def dim(t):    return _c("2",t)
def bold(t):   return _c("1",t)
def red(t):    return _c("31",t)

# Detecta `nombre.ext` en cualquier línea (con prefijos como ##, 📄, etc.)
BACKTICK_RE = re.compile(
    r'(?:^|\n)[^\n`]{0,60}`([\w][\w./\-]{0,79})`[^\n]*',
    re.MULTILINE
)

# Detecta **nombre.ext**, File: nombre, --- nombre ---
OTHER_RE = re.compile(
    r'(?:^|\n)(?:'
        r'\*\*([\w][\w./\-]{0,79}\.[\w]+)\*\*'
        r'|(?:File|Archivo|fichero|filename):\s*`?([\w./\-]{1,80}\.[\w]+)`?'
        r'|---+\s*([\w./\-]{1,80}\.[\w]+)\s*---+'
    r')[^\n]*',
    re.IGNORECASE | re.MULTILINE
)

# Comentario al inicio del bloque: # ruta/archivo.ext
COMMENT_RE = re.compile(
    r'^[ \t]*(?:#|//|/\*|<!--)\s*([\w./\-]+\.[\w]+)',
)


def _is_valid(name: str) -> bool:
    if not name or len(name) > 100:
        return False
    if '.' not in name and name.lower() != 'dockerfile':
        return False
    bad = ('http','www','...','e.g','i.e','etc','example','lorem')
    return not any(b in name.lower() for b in bad)


def _collect_names(response: str) -> dict[int, str]:
    """Mapa posición_fin_de_línea → nombre de archivo."""
    names = {}
    for m in BACKTICK_RE.finditer(response):
        fname = m.group(1)
        if _is_valid(fname):
            names[m.end()] = fname
    for m in OTHER_RE.finditer(response):
        fname = next((g for g in m.groups() if g), None)
        if fname and _is_valid(fname.strip()):
            names[m.end()] = fname.strip()
    return names


def _clean_target_filename(name: str) -> str:
    if not name:
        return ""
    clean = name.strip().strip("`").strip()
    clean = clean.replace("\\", "/")
    if not clean or "\n" in clean or clean.startswith(("http://", "https://", "www.")):
        return ""
    return clean


def extract_files(response: str, target_filename: str = "") -> list[dict]:
    files = []
    seen = {}
    unnamed = {}

    name_positions = _collect_names(response)
    target = _clean_target_filename(target_filename)

    parsed = []
    for block in re.finditer(r'```(\w*)\n(.*?)```', response, re.DOTALL):
        lang    = block.group(1).lower().strip()
        content = block.group(2)
        bstart  = block.start()

        if not content.strip():
            continue

        # Saltar bloques de terminal
        if lang in ("bash","sh","shell","powershell","cmd","console","terminal"):
            first = content.strip().split("\n")[0].strip()
            if any(first.startswith(p) for p in ("$ ","PS ","C:\\","> ",">>> ","#!")):
                continue

        filename = None

        # 1. Nombre en línea previa (búsqueda hacia atrás hasta 200 chars)
        best_pos = -1
        for pos, fname in name_positions.items():
            if pos <= bstart and pos > best_pos and (bstart - pos) <= 200:
                best_pos = pos
                filename = fname

        # 2. Nombre en comentario al inicio del bloque
        if not filename:
            for line in content.strip().split("\n")[:5]:
                m = COMMENT_RE.match(line)
                if m and _is_valid(m.group(1)):
                    filename = m.group(1)
                    content  = content.replace(line, "", 1).lstrip("\n")
                    break

        parsed.append({"filename": filename, "lang": lang, "content": content})

    if not parsed:
        return []

    # Si el modelo no puso nombre, priorizar el archivo objetivo de edición.
    if target and all(p["filename"] != target for p in parsed):
        unnamed_idxs = [i for i, p in enumerate(parsed) if not p["filename"]]
        if unnamed_idxs:
            parsed[unnamed_idxs[0]]["filename"] = target

    for item in parsed:
        filename = item["filename"]
        lang = item["lang"]
        content = item["content"]

        # Nombre por defecto según lenguaje
        if not filename:
            ext = EXT_MAP.get(lang, lang or "txt")
            if ext == "Dockerfile":
                filename = "Dockerfile"
            else:
                idx = unnamed.get(ext, 0)
                unnamed[ext] = idx + 1
                filename = f"main.{ext}" if idx == 0 else f"file_{idx}.{ext}"

        # Desduplicar
        if filename in seen:
            seen[filename] += 1
            parts = filename.rsplit(".", 1)
            filename = f"{parts[0]}_{seen[filename]}.{parts[1]}" if len(parts) == 2 else filename + f"_{seen[filename]}"
        else:
            seen[filename] = 0

        files.append({"filename": filename, "lang": lang, "content": content})

    return files


def save_files(files: list[dict], base_dir: Path = None) -> list[Path]:
    base_dir = base_dir or Path.cwd()
    saved = []
    for f in files:
        path = base_dir / f["filename"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f["content"], encoding="utf-8")
        saved.append(path)
    return saved


def print_tree(saved: list[Path], base_dir: Path = None):
    base_dir = base_dir or Path.cwd()
    if not saved:
        return
    print(f"\n{bold('📁 Archivos guardados:')}\n")
    dirs_shown = set()
    for path in saved:
        try:   rel = path.relative_to(base_dir)
        except: rel = path
        parts = rel.parts
        for i, part in enumerate(parts[:-1]):
            key = "/".join(parts[:i+1])
            if key not in dirs_shown:
                print("  " + "  " * i + dim(f"📂 {part}/"))
                dirs_shown.add(key)
        indent = "  " + "  " * (len(parts) - 1)
        size   = path.stat().st_size if path.exists() else 0
        print(f"{indent}{cyan('📄')} {bold(parts[-1])}  {dim(f'{size:,} bytes')}")
    print()


def auto_save(response: str, output_dir: Path = None, confirm: bool = False, target_filename: str = "") -> list[Path]:
    files = extract_files(response, target_filename=target_filename)
    if not files:
        return []
    output_dir = output_dir or Path.cwd()
    print(f"\n{bold(yellow(f'💾 {len(files)} archivo(s) detectado(s):'))}\n")
    for f in files:
        lines = f["content"].count("\n") + 1
        print(f"  {cyan('•')} {bold(f['filename'])}  {dim(f'({lines} líneas)')}")
    saved = save_files(files, base_dir=output_dir)
    print_tree(saved, base_dir=output_dir)
    return saved
