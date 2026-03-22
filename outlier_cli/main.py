#!/usr/bin/env python3
"""outlier-cli — Outlier Playground desde tu terminal, con creación automática de archivos."""

import argparse, sys
from .client   import OutlierClient
from .commands import (cmd_auth, cmd_chat, cmd_ask, cmd_review,
                       cmd_save, cmd_code, cmd_models, cmd_workspace)

def main():
    p = argparse.ArgumentParser(
        prog="outlier",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  outlier chat                              # chat interactivo (guarda archivos auto)
  outlier ask "crea una API REST en Python" # genera y guarda archivos
  outlier code "app web con login"          # modo agente: proyecto completo
  outlier code "juego snake" --out ./snake  # proyecto en carpeta específica
  outlier review main.py                    # revisa y sugiere correcciones
  outlier save "config de nginx" nginx.conf # genera un archivo específico
  outlier auth --listen                     # servidor para extensión de Chrome
        """
    )
    p.add_argument("--model","-m", default="")
    sub = p.add_subparsers(dest="command")

    # auth
    pa = sub.add_parser("auth", help="Configura credenciales")
    pa.add_argument("--auto",    action="store_true")
    pa.add_argument("--setup",   action="store_true")
    pa.add_argument("--listen",  action="store_true", help="Servidor para extensión Chrome")
    pa.add_argument("--profile", default="Profile 73")

    # chat
    pc = sub.add_parser("chat", help="Chat interactivo con creación automática de archivos")
    pc.add_argument("--system",   "-s", default="")
    pc.add_argument("--no-stream",      action="store_true")
    pc.add_argument("--no-save",        action="store_true", help="No guardar archivos automáticamente")
    pc.add_argument("--out",            default="", help="Carpeta de salida para archivos")

    # ask
    pa2 = sub.add_parser("ask", help="Pregunta rápida — guarda archivos si los genera")
    pa2.add_argument("prompt", nargs="?", default="")
    pa2.add_argument("--system",   "-s", default="")
    pa2.add_argument("--save",           default="", help="Guardar respuesta en este archivo")
    pa2.add_argument("--out",            default="", help="Carpeta de salida para archivos")
    pa2.add_argument("--no-stream",      action="store_true")
    pa2.add_argument("--no-save",        action="store_true")

    # code (modo agente)
    pco = sub.add_parser("code", help="Genera un proyecto completo y crea todos los archivos")
    pco.add_argument("prompt")
    pco.add_argument("--out", default="", help="Carpeta de salida (default: directorio actual)")
    pco.add_argument("--system", "-s", default="")

    # review
    pr = sub.add_parser("review", help="Revisa un archivo")
    pr.add_argument("file")
    pr.add_argument("--prompt","-p", default="Revisa este código y da retroalimentación.")
    pr.add_argument("--save",        default="")
    pr.add_argument("--out",         default="")

    # save
    ps = sub.add_parser("save", help="Genera y guarda un archivo específico")
    ps.add_argument("prompt")
    ps.add_argument("output")
    ps.add_argument("--system","-s", default="")

    # workspace
    pw = sub.add_parser("workspace", aliases=["ws"], help="Agente interactivo con contexto del proyecto")
    pw.add_argument("--out",  default="", help="Carpeta del proyecto")
    pw.add_argument("--yolo", action="store_true", help="Renombra/borra/edita sin pedir permiso (como codex --dangerously-bypass)")

    # models
    sub.add_parser("models")

    args = p.parse_args()
    if not args.command:
        p.print_help()
        sys.exit(0)

    try:
        if args.command == "auth":
            cmd_auth(args)
        else:
            client = OutlierClient.from_config(model_override=args.model)
            {
                "chat":    lambda: cmd_chat(client, args),
                "ask":     lambda: cmd_ask(client, args),
                "code":    lambda: cmd_code(client, args),
                "review":  lambda: cmd_review(client, args),
                "save":    lambda: cmd_save(client, args),
                "models":  lambda: cmd_models(client),
                "workspace": lambda: cmd_workspace(client, args),
                "ws":        lambda: cmd_workspace(client, args),
            }[args.command]()
    except KeyboardInterrupt:
        print("\n[saliendo]")
    except Exception as e:
        print(f"\n❌ {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
