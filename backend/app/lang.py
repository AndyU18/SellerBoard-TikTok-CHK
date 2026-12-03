"""Idioma de la respuesta (es | en) para los textos que escribe el servidor: exportaciones, PDF y asistente.

Decisiones:
- El cliente manda su idioma en la cabecera estándar `Accept-Language` (el frontend la agrega en `authFetch`);
  así no hace falta un parámetro nuevo en cada endpoint ni preflight de CORS.
- El español es el idioma de origen y el valor por defecto: los textos del código SON la clave del catálogo
  (`app.lang_en.EN`), igual que en el frontend. Un texto sin traducción se entrega en español, nunca falla.
- `tr()` solo da formato (`str.format`) cuando recibe argumentos, así que un texto con llaves literales es seguro.
- Las funciones son puras; la única pieza de FastAPI es `request_lang` / `LangDep`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import Depends, Header

from app.lang_en import EN

Lang = Literal["es", "en"]
DEFAULT_LANG: Lang = "es"
SUPPORTED: tuple[Lang, ...] = ("es", "en")


def parse_lang(header: str | None) -> Lang:
    """Idioma preferido de un `Accept-Language` ("en-US,en;q=0.9,es;q=0.8"): el de mayor peso que se soporte."""
    if not header:
        return DEFAULT_LANG
    ranked: list[tuple[float, int, str]] = []
    for position, part in enumerate(header.split(",")):
        tag, _, params = part.strip().partition(";")
        primary = tag.strip().lower().split("-")[0]
        weight = 1.0
        for param in params.split(";"):
            name, _, value = param.strip().partition("=")
            if name == "q":
                try:
                    weight = float(value)
                except ValueError:
                    weight = 0.0
        if primary in SUPPORTED and weight > 0:
            ranked.append((-weight, position, primary))
    return min(ranked)[2] if ranked else DEFAULT_LANG  # type: ignore[return-value]


def request_lang(accept_language: Annotated[str | None, Header()] = None) -> Lang:
    return parse_lang(accept_language)


LangDep = Annotated[Lang, Depends(request_lang)]


def tr(lang: Lang, text: str, **values: Any) -> str:
    """`text` (en español) en el idioma pedido; con `values` rellena los `{marcadores}`."""
    out = text if lang == "es" else EN.get(text, text)
    return out.format(**values) if values else out
