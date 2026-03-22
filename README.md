# outlier-cli

CLI para usar modelos de Outlier Playground desde terminal, con modo `workspace` tipo agente (leer/editar/crear/borrar/renombrar archivos).

## Instalación

```bash
pip install -e .
```

## Autenticación

### Opción 1: manual (`cookie` + `x-csrf-token`)

```bash
outlier auth
```

En DevTools (`turn-streaming`) copia:
- `cookie: ...`
- `x-csrf-token`

### Opción 2: variables de entorno

```bash
export OUTLIER_COOKIE="cookie-completa"
export OUTLIER_CSRF="token"
```

También se soporta compatibilidad con:

```bash
export OUTLIER_JWT="..."
export OUTLIER_SESSION="..."
export OUTLIER_CSRF="..."
```

## Uso rápido

```bash
outlier chat
outlier ask "explica closures en JS"
outlier review app.py
outlier save "script Python para CSV" convertir.py
outlier workspace --out .
```

## Modo workspace (agente)

Comandos principales:
- `/init`
- `/files`
- `/readall`
- `/read archivo.py`
- `/read archivo.py:120-220` (leer rango de líneas)
- `/mkdir carpeta/nueva`
- `/model`
- `/reset`
- `/undo`

### Manejo de archivos grandes

El workspace ahora:
- divide archivos grandes en chunks automáticos,
- limita contexto por request para evitar `500`,
- recorta snippets cuando el archivo es muy grande,
- aplica un pequeño throttle entre envíos.

Variables opcionales:

```bash
export OUTLIER_MAX_PROMPT_CHARS=28000
export OUTLIER_READ_CHUNK_CHARS=4200
export OUTLIER_READ_CHUNK_OVERLAP=350
export OUTLIER_SEND_DELAY_SECONDS=0.35
```
