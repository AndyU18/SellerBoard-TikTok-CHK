"""Inventario endpoint → pantallas (fase 1 del bloqueo por pantalla en el backend).

Cruza las rutas reales del backend (app.main) con las URLs `/api/...` que usa el código de cada pantalla del
frontend (siguiendo los `import` de sus componentes). Escribe:
  - backend/app/nav_access_map.py  (el mapa que usa `app/nav_access.py`; NO editar a mano, se regenera)
  - un informe en Markdown con lo que no se pudo emparejar (para revisarlo a mano).

Uso (desde la raíz del repo):  backend/.venv/Scripts/python.exe scripts/nav_access_inventory.py [informe.md]
Solo lee código; no toca la base de datos ni la red.
"""

from __future__ import annotations

import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
OUT_MAP = ROOT / "backend" / "app" / "nav_access_map.py"

IMPORT_RE = re.compile(r"""(?:from|import)\s+['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)""")
TYPE_IMPORT_RE = re.compile(r"""import\s+type\s+[^;]*?from\s+['"][^'"]+['"];?""", re.S)
API_RE = re.compile(r"""['"`](/api/[A-Za-z0-9_\-/{}$.]*)""")
SCREEN_RE = re.compile(r"current === '(\w+)' && <(\w+)")
TAB_RE = re.compile(r"^\s{2}(\w+):\s*(\w+),\s*$", re.M)
COMP_IMPORT_RE = re.compile(r"import\s*\{([^}]*)\}\s*from\s*'([^']+)'")


def resolve(frm: Path, spec: str) -> Path | None:
    if spec.startswith("@/"):
        base = SRC / spec[2:]
    elif spec.startswith("."):
        base = (frm.parent / spec).resolve()
    else:
        return None
    for cand in (base, base.with_suffix(".ts"), base.with_suffix(".tsx"), base / "index.ts", base / "index.tsx"):
        if cand.is_file():
            return cand
    return None


def imports(path: Path) -> list[Path]:
    text = path.read_text(encoding="utf-8")
    text = TYPE_IMPORT_RE.sub("", text)  # los `import type` no hacen llamadas
    out = []
    for m in IMPORT_RE.finditer(text):
        p = resolve(path, m.group(1) or m.group(2))
        if p:
            out.append(p)
    return out


def reachable(entry: Path, stop: set[Path] = frozenset()) -> set[Path]:
    seen, todo = set(), [entry]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        for p in imports(f):
            if p not in stop or p == entry:
                todo.append(p)
    return seen


def _template_end(text: str, i: int) -> int:
    """Índice del acento grave que cierra una plantilla (`...${ {anidado} }...`) que empieza en `i`."""
    depth = 0
    while i < len(text):
        c = text[i]
        if c == "$" and text[i + 1 : i + 2] == "{":
            depth += 1
            i += 2
            continue
        if depth and c == "{":
            depth += 1
        elif depth and c == "}":
            depth -= 1
        elif c == "`" and depth == 0:
            return i
        i += 1
    return len(text)


def _normalize(raw: str) -> str:
    """`/api/x/${id}?a=${b}` -> `/api/x/{}`; un `${...}` pegado a texto o al final (query) se descarta."""
    out, i = "", 0
    while i < len(raw):
        if raw.startswith("${", i):
            depth, j = 1, i + 2
            while j < len(raw) and depth:
                depth += (raw[j] == "{") - (raw[j] == "}")
                j += 1
            prev_slash = out.endswith("/")
            rest = raw[j:]
            expr = raw[i + 2 : j - 1].strip()
            if not prev_slash and re.fullmatch(r"\w*[pP]ath\w*", expr):
                out += "/**"  # `${BASE}${path}`: cualquier ruta bajo el prefijo
            if prev_slash and (rest == "" or rest.startswith("/") or rest.startswith("?")):
                out += "{}"
            elif prev_slash:  # `/api/x/${a}-${b}`: un solo segmento dinámico
                out += "{}"
            i = j
            continue
        if raw[i] in "?#":
            break
        out += raw[i]
        i += 1
    return out.rstrip("/")


def api_paths(files: set[Path]) -> set[str]:
    found = set()
    for f in files:
        found |= api_paths_text(f.read_text(encoding="utf-8"))
    return found


# Clientes compartidos (`export const api = {...}`): una pantalla solo usa las propiedades que llama.
SHARED = {SRC / "lib" / "api.ts", SRC / "lib" / "analytics.ts"}
KEY_RE = re.compile(r"^  (\w+)\s*[:(]")


def shared_registry() -> dict[str, dict[str, set[str]]]:
    reg: dict[str, dict[str, set[str]]] = {}
    for f in SHARED:
        lines = f.read_text(encoding="utf-8").split("\n")
        obj, key, chunk = None, None, []
        for ln in lines + ["}"]:
            m = re.match(r"export const (\w+) = \{", ln)
            if m:
                obj, key, chunk = m.group(1), None, []
                reg[obj] = {}
                continue
            if obj is None:
                continue
            if ln == "}":
                if key:
                    reg[obj][key] = api_paths_text("\n".join(chunk))
                obj = None
                continue
            k = KEY_RE.match(ln)
            if k:
                if key:
                    reg[obj][key] = api_paths_text("\n".join(chunk))
                key, chunk = k.group(1), [ln]
            else:
                chunk.append(ln)
    return reg


def shared_usage(files: set[Path], reg: dict[str, dict[str, set[str]]]) -> set[str]:
    found = set()
    for f in files - SHARED:
        text = f.read_text(encoding="utf-8")
        for obj, props in reg.items():
            for m in re.finditer(r"\b" + obj + r"\.(\w+)", text):
                found |= props.get(m.group(1), set())
    return found


def screen_apis(files: set[Path], reg: dict[str, dict[str, set[str]]]) -> set[str]:
    return api_paths(files - SHARED) | shared_usage(files, reg)


def api_paths_text(text: str) -> set[str]:
    found = set()
    if True:
        for name, value in re.findall(r"const (\w+) = '(/api/[^']*)'", text):
            text = text.replace("${" + name + "}", value)
        for m in re.finditer(r"""(['"`])(/api/)""", text):
            q, a = m.group(1), m.start(2)
            if q == "`":
                raw = text[a : _template_end(text, a)]
            else:
                end = text.find(q, a)
                raw = text[a:end] if end != -1 else ""
            path = _normalize(raw) if raw else ""
            if re.fullmatch(r"/api(/[A-Za-z0-9_.\-]+|/\{\}|/\*\*)+", path):
                found.add(path)
    return found


def component_files(text: str, frm: Path) -> dict[str, Path]:
    comps = {}
    for names, spec in COMP_IMPORT_RE.findall(text):
        p = resolve(frm, spec)
        if p:
            for n in (x.strip().split(" as ")[-1].strip() for x in names.split(",")):
                if n:
                    comps[n] = p
    return comps


def seg_match(a: str, b: str) -> bool:
    """¿Dos rutas coinciden segmento a segmento? `{...}` (parámetro) coincide con cualquier segmento."""
    sa, sb = a.strip("/").split("/"), b.strip("/").split("/")
    if sa[-1] == "**":  # prefijo comodín del frontend
        sa = sa[:-1]
        return len(sb) > len(sa) and all(x == y or x.startswith("{") or y.startswith("{") for x, y in zip(sa, sb))
    if len(sa) != len(sb):
        return False
    return all(x == y or x.startswith("{") or y.startswith("{") for x, y in zip(sa, sb))


def backend_routes() -> list[tuple[str, str]]:
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.setdefault("CHK_AUTO_SYNC", "false")
    from app.main import app  # noqa: PLC0415

    seen: dict[str, set[str]] = defaultdict(set)
    for path, ops in app.openapi()["paths"].items():  # el esquema trae todas las rutas, también las de routers anidados
        if path.startswith("/api"):
            seen[re.sub(r"\{[^}]*\}", "{}", path)] |= {m.upper() for m in ops}
    return [(p, ",".join(sorted(m))) for p, m in sorted(seen.items())]


def main() -> None:
    report = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    app_tsx = SRC / "App.tsx"
    app_text = app_tsx.read_text(encoding="utf-8")
    comps = component_files(app_text, app_tsx)

    entries: dict[str, Path] = {}
    for sid, comp in SCREEN_RE.findall(app_text):
        if comp in comps:
            entries[f"nav.{sid}"] = comps[comp]
    for sid, comp in (("tiktokAds", "TikTokAdsHub"), ("walmart", "WalmartHub")):
        if comp in comps:
            entries[f"nav.{sid}"] = comps[comp]
    hub = SRC / "pages" / "TikTokHub.tsx"
    hub_text = hub.read_text(encoding="utf-8")
    hub_comps = component_files(hub_text, hub)
    for tab, comp in TAB_RE.findall(hub_text):
        if comp in hub_comps:
            entries[f"nav.tiktok.{tab}"] = hub_comps[comp]

    entries.pop("nav.tiktok", None)  # el hub solo contiene las pestañas; cada una tiene su propio permiso
    screen_files = set(entries.values()) | {SRC / "pages" / "TikTokHub.tsx"}
    shell = reachable(app_tsx, stop=screen_files) - screen_files
    reg = shared_registry()
    shell_apis = screen_apis(shell, reg)

    per_screen = {code: screen_apis(reachable(f), reg) for code, f in entries.items()}
    routes = backend_routes()

    mapping: dict[str, list[str]] = {}
    unmatched: list[tuple[str, str]] = []
    for path, methods in routes:
        users = sorted(c for c, apis in per_screen.items() if any(seg_match(a, path) for a in apis))
        if any(seg_match(a, path) for a in shell_apis):
            mapping[path] = ["*"]  # lo usa la estructura común (franja de KPIs, alertas…): cualquier pantalla alcanza
        elif users:
            mapping[path] = users
        else:
            unmatched.append((path, methods))

    lines = [
        '"""Mapa ruta → pantallas (permisos `nav.*`) que la usan. GENERADO por scripts/nav_access_inventory.py: no editar a mano.',
        "",
        "Valor `*`: la usa la estructura común del sistema; basta con tener cualquier pantalla. Las rutas que no aparecen",
        'aquí (OAuth, webhooks, salud, administración, o que ninguna pantalla llama) siguen solo con su permiso de acción."""',
        "",
        "NAV_MAP: dict[str, tuple[str, ...]] = {",
    ]
    for path, codes in sorted(mapping.items()):
        lines.append(f'    "{path}": ({", ".join(repr(c) for c in codes)},),')
    lines += ["}", ""]
    OUT_MAP.write_text("\n".join(lines), encoding="utf-8")

    star = sum(1 for v in mapping.values() if v == ["*"])
    multi = sum(1 for v in mapping.values() if len(v) > 1 and v != ["*"])
    print(f"pantallas: {len(entries)} · rutas backend: {len(routes)} · mapeadas: {len(mapping)} "
          f"(comunes '*': {star}, en 2+ pantallas: {multi}) · sin pantalla: {len(unmatched)}")
    if report:
        body = ["# Rutas del backend sin pantalla asociada", "", "Siguen solo con su permiso de acción.", ""]
        body += [f"- `{m}` {p}" for p, m in unmatched]
        body += ["", "# Rutas usadas por varias pantallas", ""]
        body += [f"- `{p}`: {', '.join(v)}" for p, v in sorted(mapping.items()) if len(v) > 1 and v != ["*"]]
        report.write_text("\n".join(body), encoding="utf-8")
        print(f"informe: {report}")


if __name__ == "__main__":
    main()
