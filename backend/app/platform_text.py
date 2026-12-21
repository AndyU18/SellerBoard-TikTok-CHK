"""Textos que llegan de las plataformas (Walmart, TikTok...) o de sus conectores, en el idioma del usuario.

Tres funciones puras `(lang, texto) -> texto`:

- `publication_status`: el estado de publicación de un listado (`PUBLISHED`, `UNPUBLISHED`...), un código de la
  plataforma que se muestra con un nombre legible en cada idioma.
- `publication_reasons`: los motivos de no publicación (texto libre de la plataforma separado por "; ").
- `platform_error`: el error guardado de una sincronización (`ops.sync_run.error`). Se guarda tal como lo escribió
  el conector (español) o la plataforma (inglés) y se traduce al LEER, así el mismo registro sirve en ambos idiomas.

Regla común: lo que no se reconoce se entrega SIN CAMBIOS. Nunca se inventa una traducción ni se pierde el dato; el
texto original de la plataforma sigue siendo la fuente de verdad. Para cubrir un texto nuevo basta una línea en la
tabla que corresponda.
"""

from __future__ import annotations

import re

from app.lang import Lang

# ---------------------------------------------------------------------------- estado de publicación
# Código normalizado -> (español, inglés).
_PUBLICATION_STATUS: dict[str, tuple[str, str]] = {
    "PUBLISHED": ("Publicado", "Published"),
    "UNPUBLISHED": ("Despublicado", "Unpublished"),
    "STAGE": ("En preparación", "Staged"),
    "SYSTEM_PROBLEM": ("Problema del sistema", "System problem"),
    "IN_PROGRESS": ("En proceso", "In progress"),
    "READY_TO_PUBLISH": ("Listo para publicar", "Ready to publish"),
}


def publication_status(lang: Lang, raw: str | None) -> str | None:
    """Nombre legible del estado; un código desconocido pasa igual (español) o se humaniza (inglés)."""
    if raw is None or not raw.strip():
        return None
    code = re.sub(r"[\s-]+", "_", raw.strip()).upper()
    known = _PUBLICATION_STATUS.get(code)
    if known:
        return known[0] if lang == "es" else known[1]
    return raw.strip() if lang == "es" else raw.strip().replace("_", " ").capitalize()


# ---------------------------------------------------------------------------- motivos de no publicación
# Texto de la plataforma en minúsculas -> (español, inglés). Se amplía con lo que Walmart vaya devolviendo.
_UNPUBLISHED_REASONS: dict[str, tuple[str, str]] = {
    "missing image": ("Falta la imagen", "Missing image"),
    "missing images": ("Faltan imágenes", "Missing images"),
    "missing required attributes": ("Faltan atributos obligatorios", "Missing required attributes"),
    "missing price": ("Falta el precio", "Missing price"),
    "no inventory": ("Sin inventario", "No inventory"),
    "out of stock": ("Sin existencias", "Out of stock"),
    "prohibited product": ("Producto prohibido", "Prohibited product"),
    "content quality": ("Calidad del contenido", "Content quality"),
    "image quality": ("Calidad de la imagen", "Image quality"),
}


def publication_reasons(lang: Lang, raw: str | None) -> str | None:
    """Motivos en `lang`; cada motivo se traduce por separado y el que no se conoce queda tal cual."""
    if raw is None or not raw.strip():
        return None
    parts = [p.strip() for p in raw.split(";") if p.strip()]
    translated = [_UNPUBLISHED_REASONS[p.lower()][0 if lang == "es" else 1] if p.lower() in _UNPUBLISHED_REASONS else p for p in parts]
    return "; ".join(translated)


# ---------------------------------------------------------------------------- errores de sincronización
# Mensajes fijos de los conectores (español) -> inglés.
_ERRORS_EN: dict[str, str] = {
    "no autorizado (revisa REDO_API_KEY y REDO_STORE_ID)": "unauthorized (check REDO_API_KEY and REDO_STORE_ID)",
    "ese anunciante no está configurado en TTADS_ADVERTISER_IDS": "that advertiser is not configured in TTADS_ADVERTISER_IDS",
    "las escrituras están congeladas (TTADS_READ_ONLY=true)": "writes are frozen (TTADS_READ_ONLY=true)",
    "la respuesta de TikTok no es JSON": "the TikTok response is not JSON",
    "TikTok Creator no está autorizado: falta el archivo de tokens": "TikTok Creator is not authorized: the tokens file is missing",
    "La respuesta de renovación de Creator vino incompleta": "The Creator token-refresh response was incomplete",
    "TikTok orgánico no está autorizado: falta el archivo de tokens": "TikTok Organic is not authorized: the tokens file is missing",
    "TikTok no devolvió el identificador de la cuenta": "TikTok did not return the account identifier",
    "el archivo de tokens no tiene el formato esperado": "the tokens file does not have the expected format",
    "no se pudo leer el archivo de tokens": "the tokens file could not be read",
    "la respuesta no trae access_token y refresh_token": "the response has no access_token and refresh_token",
    "falta TIKTOK_ORGANIC_REDIRECT_URI": "TIKTOK_ORGANIC_REDIRECT_URI is missing",
    "la respuesta no es JSON": "the response is not JSON",
    "la respuesta no es un objeto JSON": "the response is not a JSON object",
    "la cuenta aún no fue autorizada": "the account has not been authorized yet",
    "el refresh token venció: hay que volver a autorizar": "the refresh token expired: you must authorize again",
}

# Mensajes con datos: (patrón sobre el texto en español, plantilla en inglés con los mismos grupos).
_ERROR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), template)
    for pattern, template in (
        (r"falta el permiso (?P<scope>.+)", "missing permission {scope}"),
        (
            r"Amazon (?P<status>\S+): no se pudo obtener el token \(revisa las variables AMZ_\*\)",
            "Amazon {status}: could not get the token (check the AMZ_* variables)",
        ),
        (
            r"Amazon (?P<status>\S+): Amazon no pudo generar el reporte de órdenes",
            "Amazon {status}: Amazon could not generate the orders report",
        ),
        (
            r"Amazon (?P<status>\S+): el reporte de órdenes de Amazon tardó más de 10 minutos",
            "Amazon {status}: the Amazon orders report took more than 10 minutes",
        ),
        (
            r"Amazon (?P<status>\S+): no se pudo descargar el reporte",
            "Amazon {status}: the report could not be downloaded",
        ),
        (
            r"Amazon (?P<status>\S+): Amazon sigue sin responder tras 4 intentos",
            "Amazon {status}: Amazon still does not respond after 4 attempts",
        ),
        (
            r"TikTok Creator no respondió tras (?P<n>\d+) intentos: (?P<kind>.+)",
            "TikTok Creator did not respond after {n} attempts: {kind}",
        ),
        (
            r"faltan las claves de TikTok orgánico del entorno (?P<env>.+)",
            "TikTok Organic keys are missing for environment {env}",
        ),
    )
)


def _error_piece(piece: str) -> str:
    known = _ERRORS_EN.get(piece)
    if known:
        return known
    for pattern, template in _ERROR_PATTERNS:
        match = pattern.fullmatch(piece)
        if match:
            return template.format(**match.groupdict())
    return piece


def platform_error(lang: Lang, raw: str | None) -> str | None:
    """Error de sincronización en `lang`; en español se entrega tal cual (idioma de los conectores).

    Un error compuesto ("a; b") se traduce pieza por pieza y lo que no se reconoce pasa sin cambios.
    """
    if raw is None or lang == "es":
        return raw
    return "; ".join(_error_piece(piece) for piece in raw.split("; "))
