import sqlite3, subprocess, tempfile, json, sys
from pathlib import Path

profile = "Profile 73"
base = Path.home() / "AppData" / "Local" / "Google" / "Chrome" / "User Data"
cookie_path = base / profile / "Network" / "Cookies"

print(f"Archivo: {cookie_path}")
print(f"Existe: {cookie_path.exists()}, Tamaño: {cookie_path.stat().st_size} bytes\n")

# Copiar con robocopy (ignora bloqueos)
tmp_dir = Path(tempfile.mkdtemp())
result = subprocess.run(
    ["robocopy", str(cookie_path.parent), str(tmp_dir), "Cookies",
     "/COPY:D", "/R:1", "/W:0"],
    capture_output=True, text=True
)
tmp_file = tmp_dir / "Cookies"
print(f"Robocopy exit: {result.returncode}")
print(f"Copiado: {tmp_file.exists()}, Tamaño: {tmp_file.stat().st_size if tmp_file.exists() else 0}\n")

if not tmp_file.exists() or tmp_file.stat().st_size == 0:
    print("❌ robocopy falló. Probando con Volume Shadow Copy...")
    # Intentar leer directo (a veces funciona)
    try:
        data = cookie_path.read_bytes()
        tmp_file.write_bytes(data)
        print(f"Lectura directa: {len(data)} bytes")
    except Exception as e:
        print(f"❌ Lectura directa falló: {e}")
        sys.exit(1)

conn = sqlite3.connect(str(tmp_file))
tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print(f"Tablas: {[t[0] for t in tables]}")

for t in tables:
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t[0]})").fetchall()]
    count = conn.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
    print(f"\n  {t[0]} ({count} filas) — columnas: {cols}")

# Buscar cookies de outlier en cualquier tabla
for t in [t[0] for t in tables]:
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t[0]})").fetchall()]
    if any("host" in c.lower() or "domain" in c.lower() for c in cols):
        host_col = next(c for c in cols if "host" in c.lower() or "domain" in c.lower())
        try:
            rows = conn.execute(f"SELECT * FROM {t[0]} WHERE {host_col} LIKE '%outlier%' LIMIT 3").fetchall()
            if rows:
                print(f"\n✅ Cookies de outlier.ai en tabla '{t[0]}':")
                for r in rows:
                    print(f"  {dict(zip(cols, r))}")
        except: pass

conn.close()
import shutil; shutil.rmtree(tmp_dir, ignore_errors=True)
