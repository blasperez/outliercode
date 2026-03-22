"""
auto_auth.py — Lee cookies de Outlier directo de Chrome (funciona con Chrome abierto).
"""

import base64
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path


def _copy_locked_file(src: Path, dst: Path):
    """Copia un archivo aunque esté bloqueado por otro proceso (Windows)."""
    import ctypes
    import ctypes.wintypes as wt

    GENERIC_READ     = 0x80000000
    FILE_SHARE_READ  = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    FILE_SHARE_DELETE= 0x00000004
    OPEN_EXISTING    = 3
    FILE_FLAG_SEQUENTIAL_SCAN = 0x08000000

    k32 = ctypes.windll.kernel32
    handle = k32.CreateFileW(
        str(src),
        GENERIC_READ,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        None,
        OPEN_EXISTING,
        FILE_FLAG_SEQUENTIAL_SCAN,
        None,
    )
    if handle == ctypes.wintypes.HANDLE(-1).value:
        raise OSError(f"No se pudo abrir: {src}  (error {k32.GetLastError()})")

    try:
        with open(dst, "wb") as out:
            buf = ctypes.create_string_buffer(65536)
            read = ctypes.wintypes.DWORD(0)
            while True:
                ok = k32.ReadFile(handle, buf, len(buf), ctypes.byref(read), None)
                if not ok or read.value == 0:
                    break
                out.write(buf.raw[: read.value])
    finally:
        k32.CloseHandle(handle)


def get_chrome_key():
    try:
        import win32crypt
    except ImportError:
        print("❌ Falta pywin32. Corre:  pip install pywin32")
        sys.exit(1)

    local_state_path = (
        Path.home() / "AppData" / "Local" / "Google" / "Chrome" / "User Data" / "Local State"
    )
    with open(local_state_path, encoding="utf-8") as f:
        local_state = json.load(f)

    encrypted_key = base64.b64decode(local_state["os_crypt"]["encrypted_key"])[5:]
    return win32crypt.CryptUnprotectData(encrypted_key, None, None, None, 0)[1]


def decrypt_cookie(key, encrypted_value: bytes) -> str:
    try:
        from Crypto.Cipher import AES
        import win32crypt
    except ImportError:
        return ""
    try:
        if encrypted_value[:3] in (b"v10", b"v11", b"v20"):
            iv      = encrypted_value[3:15]
            payload = encrypted_value[15:]
            cipher  = AES.new(key, AES.MODE_GCM, nonce=iv)
            return cipher.decrypt(payload)[:-16].decode("utf-8", errors="replace")
        else:
            return win32crypt.CryptUnprotectData(
                encrypted_value, None, None, None, 0
            )[1].decode("utf-8", errors="replace")
    except Exception:
        return ""


def read_outlier_cookies(profile: str = "Profile 73") -> dict:
    base = Path.home() / "AppData" / "Local" / "Google" / "Chrome" / "User Data"
    cookie_path = base / profile / "Network" / "Cookies"
    if not cookie_path.exists():
        cookie_path = base / profile / "Cookies"
    if not cookie_path.exists():
        raise FileNotFoundError(f"No se encontró el archivo de cookies:\n  {cookie_path}")

    key = get_chrome_key()

    # Copiar el archivo con acceso compartido (funciona con Chrome abierto)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    tmp_path = Path(tmp.name)

    try:
        _copy_locked_file(cookie_path, tmp_path)
    except Exception as e:
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(f"No se pudo copiar el archivo de cookies: {e}")

    conn = sqlite3.connect(str(tmp_path))
    cursor = conn.cursor()
    cursor.execute(
        "SELECT name, encrypted_value FROM cookies WHERE host_key LIKE '%outlier.ai%'"
    )
    rows = cursor.fetchall()
    conn.close()
    tmp_path.unlink(missing_ok=True)

    result = {}
    for name, enc_val in rows:
        val = decrypt_cookie(key, enc_val)
        if val:
            result[name] = val
    return result


def run_auto_auth(profile: str = "Profile 73", model: str = "claude-opus-4-6"):
    from .client import CONFIG_PATH

    print(f"\n🔍 Leyendo cookies de Chrome — perfil: {profile}")

    try:
        cookies = read_outlier_cookies(profile)
    except FileNotFoundError as e:
        print(f"❌ {e}")
        sys.exit(1)
    except RuntimeError as e:
        print(f"❌ {e}")
        sys.exit(1)

    jwt     = cookies.get("_jwt", "")
    session = cookies.get("_session", "")
    csrf    = cookies.get("_csrf", "")

    if not jwt or not session:
        print("❌ No se encontraron las cookies _jwt o _session.")
        print(f"   Cookies encontradas: {list(cookies.keys()) or 'ninguna'}")
        print(f"\n   Asegúrate de haber iniciado sesión en Outlier en el perfil '{profile}'")
        sys.exit(1)

    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(
        {"jwt": jwt, "session": session, "csrf": csrf, "model": model},
        indent=2
    ))
    CONFIG_PATH.chmod(0o600)

    print(f"✅ Credenciales guardadas en {CONFIG_PATH}")
    print(f"   _jwt:     {jwt[:40]}...")
    print(f"   _session: {session[:40]}...")
    print(f"\nAhora corre: {chr(27)}[36moutlier auth --setup{chr(27)}[0m\n")
