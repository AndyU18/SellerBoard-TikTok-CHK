"""Alertas de vencimiento de los tokens de renovación de TikTok (Shop, Creator y orgánico).

El token de ACCESO se renueva solo cada pocas horas y no merece aviso; el de RENOVACIÓN (refresh) dura meses y,
cuando vence, ya no hay forma de renovarlo: hay que volver a autorizar la cuenta a mano y mientras tanto la
sincronización de esa plataforma se detiene en silencio. Por eso se avisa antes (30 días: aviso, 7 días: crítica) y
cuando ya venció (crítica).

Las rutas de los archivos salen de la configuración de cada conector (en Railway viven en el volumen, no junto al
código) y se leen con `credential_inventory.read_token_facts`: solo se conservan las FECHAS, nunca un token.
Usa la categoría `sync` (la que ya muestra la pantalla de Alertas) con ids `token:*`. La función que arma las alertas
es pura (recibe las fechas ya leídas) para probarla con números a mano.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from app.connectors.tiktok_creator import TikTokCreatorSettings
from app.connectors.tiktok_organic import (
    ConnectedTikTokOrganicSettings,
    discover_accounts,
)
from app.connectors.tiktok_shop import TikTokShopSettings
from app.credential_audit import EXPIRY_WARNING_DAYS
from app.credential_catalog import TIKTOK_CREATOR, TIKTOK_ORGANIC, TIKTOK_SHOP
from app.credential_inventory import SECONDS_PER_DAY, read_token_facts
from app.lang import DEFAULT_LANG, Lang, tr

CATEGORY: Final = "sync"
CRITICAL_DAYS: Final = 7  # desde aquí el aviso es crítico: queda menos de una semana para reautorizar

# Nombre de cada plataforma tal como se muestra en la alerta (en español; `tr` lo traduce).
PLATFORM_TEXT: Final[dict[str, str]] = {
    TIKTOK_SHOP: "TikTok Shop (vendedor)",
    TIKTOK_CREATOR: "TikTok Creator",
    TIKTOK_ORGANIC: "TikTok orgánico",
}


@dataclass(frozen=True, slots=True)
class TokenSource:
    """Dónde están los tokens de una plataforma y qué campo guarda el vencimiento del de renovación."""

    platform: str
    paths: tuple[Path, ...]
    expiry_field: str


def default_sources() -> list[TokenSource]:
    """Archivos de tokens de las plataformas configuradas. Una plataforma sin configurar simplemente no aparece."""
    sources: list[TokenSource] = []
    for platform, field, load in (
        (TIKTOK_SHOP, "refresh_token_expire_in", lambda: (TikTokShopSettings().tokens_file,)),
        (TIKTOK_CREATOR, "refresh_token_expire_in", lambda: (TikTokCreatorSettings().tokens_file,)),
        (
            TIKTOK_ORGANIC,
            "refresh_expires_at",
            lambda: tuple(a.path for a in discover_accounts(ConnectedTikTokOrganicSettings())),
        ),
    ):
        try:
            paths = load()
        except ValueError:  # pydantic.ValidationError: sin claves o sin archivo de tokens = no configurada
            continue
        sources.append(TokenSource(platform, paths, field))
    return sources


def refresh_expiries(sources: Iterable[TokenSource]) -> dict[str, datetime]:
    """Plataforma -> vencimiento más próximo de su token de renovación (varias cuentas orgánicas: la primera en vencer)."""
    found: dict[str, datetime] = {}
    for source in sources:
        for path in source.paths:
            facts = read_token_facts(path, frozenset({source.expiry_field}))
            expires = facts.expiries.get(source.expiry_field)
            if "refresh_token" in facts.fields_present and expires is not None:
                found[source.platform] = min(expires, found.get(source.platform, expires))
    return found


def _alert(key: str, severity: str, title: str, detail: str) -> dict[str, Any]:
    return {"id": key, "severity": severity, "category": CATEGORY, "title": title, "detail": detail, "channel": None, "sku": None}


def token_alerts_from(
    expiries: Mapping[str, datetime], now: datetime, lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Una alerta por plataforma cuyo token de renovación venció o vence en `EXPIRY_WARNING_DAYS` días o menos."""
    out: list[dict[str, Any]] = []
    for platform in sorted(expiries):
        expires = expiries[platform]
        left = (expires - now).total_seconds() / SECONDS_PER_DAY
        if left > EXPIRY_WARNING_DAYS:
            continue
        name = tr(lang, PLATFORM_TEXT.get(platform, platform))
        if left <= 0:
            out.append(
                _alert(
                    f"token:expired:{platform}",
                    "critical",
                    tr(lang, "Hay que reautorizar {platform}: su token de renovación venció", platform=name),
                    tr(
                        lang,
                        "Mientras no se reautorice, la sincronización de {platform} no puede renovarse y sus datos dejan de actualizarse. Autoriza la cuenta de nuevo: el token anterior no se puede recuperar.",
                        platform=name,
                    ),
                )
            )
            continue
        days = max(1, round(left))
        out.append(
            _alert(
                f"token:expiring:{platform}",
                "critical" if left <= CRITICAL_DAYS else "warning",
                tr(lang, "El token de renovación de {platform} vence en {days} d", platform=name, days=days),
                tr(
                    lang,
                    "Vence el {date}. Vuelve a autorizar la cuenta antes de esa fecha para que la sincronización no se interrumpa.",
                    date=expires.astimezone(UTC).date().isoformat(),
                ),
            )
        )
    return out


def token_alerts(now: datetime | None = None, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    """Alertas de vencimiento con los archivos de tokens reales de este despliegue."""
    return token_alerts_from(refresh_expiries(default_sources()), now or datetime.now(UTC), lang)
