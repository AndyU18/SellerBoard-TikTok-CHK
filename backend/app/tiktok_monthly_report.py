"""Reporte mensual de TikTok Shop (guía de la presentación mensual, una hoja por diapositiva).

`build_report(session, params)` arma las secciones elegidas para una ventana y su ventana de
comparación. Cada sección tiene tablas (los "indicadores" que el usuario puede quitar o agregar);
la tabla comparativa de S02 además deja elegir métrica por métrica.

Decisiones:
- GMV y órdenes salen de `sales.order_snapshot` (todas las órdenes, liquidadas o no): es la definición
  de Seller Center (payment.sub_total, sin muestras, incluye canceladas, fecha en hora del Pacífico).
- Filtros de producto (familia Victoria / Navidad y SKU, con sus alias de plataforma): se aplican a lo
  que tiene SKU (órdenes, afiliados, muestras, P&L por orden). En el P&L, los costos que TikTok cobra
  por orden completa (fees, comisiones, envío) se prorratean por la parte de la venta de las líneas
  elegidas.
- Filtro de canal (Target / Open / Shop Ads / otra tasa / sin creador): canal inferido por la tasa de
  comisión del afiliado. Una orden pasa si alguno de sus afiliados está en los canales elegidos; sin
  afiliado cuenta como "sin creador".
- Lo que TikTok solo da a nivel tienda (Analytics, campañas, videos, LIVE, pagos) no se puede partir
  por producto ni canal; cada sección declara en sus notas cuánto le aplican los filtros activos.
- Cada sección se arma por separado: si una consulta falla, la sección sale con el error en sus notas
  y el resto del reporte sigue.
- Solo lectura (SELECT). Las consultas usan funciones de PostgreSQL (la base de producción).
"""

from __future__ import annotations

import logging
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.lang import DEFAULT_LANG, Lang, tr
from app.models import Account, AffiliateOrder, OrderSnapshot, Product, SkuAlias

log = logging.getLogger(__name__)

Row = dict[str, Any]
NAVIDAD = "Navidad (XMAS)"
VICTORIA = "Victoria Cast Iron"
FAMILIES = {"victoria": VICTORIA, "navidad": NAVIDAD}
VOID = ("CANCELLED", "UNPAID")  # no cuentan como venta neta
HERO_SKU = "TOR-003"  # prensa 8": referencia de envío de la guía
BRAND_ACCOUNT = "victoriacookwareus"  # cuenta orgánica de marca que debe aparecer en S12

REGIONS = {
    "Florida": ["Florida"],
    "Southeast": ["Georgia", "South Carolina", "North Carolina", "Alabama", "Mississippi", "Tennessee",
                  "Louisiana", "Arkansas", "Kentucky", "Virginia", "West Virginia"],
    "Texas/Oklahoma": ["Texas", "Oklahoma"],
    "Northeast": ["New York", "New Jersey", "Pennsylvania", "Massachusetts", "Connecticut", "Rhode Island",
                  "New Hampshire", "Vermont", "Maine", "Maryland", "Delaware", "District of Columbia",
                  "Washington DC", "Puerto Rico"],
    "Midwest": ["Ohio", "Michigan", "Indiana", "Illinois", "Wisconsin", "Minnesota", "Iowa", "Missouri",
                "Kansas", "Nebraska", "South Dakota", "North Dakota"],
    "California": ["California"],
    "West (sin CA)": ["Washington", "Oregon", "Nevada", "Arizona", "Utah", "Colorado", "New Mexico", "Idaho",
                      "Montana", "Wyoming", "Alaska", "Hawaii"],
}
STATE_REGION = {s: r for r, states in REGIONS.items() for s in states}


# --------------------------------------------------------------------------------------- catálogo
@dataclass(frozen=True)
class TableDef:
    id: str
    name: str


@dataclass(frozen=True)
class SectionDef:
    id: str
    sheet: str
    title: str
    label: str
    tables: tuple[TableDef, ...]
    notes: tuple[str, ...]
    # Si los filtros aplican a la sección: "full" (todas sus tablas), "partial" (solo algunas) o "store"
    # (no aplican: TikTok da esos datos solo a nivel tienda).
    product_scope: str  # filtros de producto: familia y SKU
    channel_scope: str  # filtro de canal de atribución (Target / Open / Shop Ads / sin creador)


def _t(*pairs: tuple[str, str]) -> tuple[TableDef, ...]:
    return tuple(TableDef(i, n) for i, n in pairs)


SECTIONS: tuple[SectionDef, ...] = (
    SectionDef("S02", "S02 Resumen", "Report at a glance (Executive Summary)", "ACTUAL DATA", _t(
        ("glance", "Comparativa: ventana anterior vs actual"),
        ("family_cur", "Por familia: ventana actual"),
        ("family_prev", "Por familia: ventana anterior"),
        ("breakdown", "Desglose de la venta (órdenes de clientes)"),
    ), (
        ("Store GMV / órdenes = todas las órdenes de clientes (sin muestras, incluye canceladas, fecha en hora del "
        "Pacífico). Es la definición de Seller Center."),
        ("GMV = precio de lista - descuento del vendedor - descuento financiado por TikTok (sub_total). No incluye "
        "impuestos ni envío pagado por el comprador."),
        "Las filas 'según Analytics' son la analítica oficial de TikTok (nivel tienda, puede ir 1 día atrasada).",
        ("Creator GMV 'pagado' = lo que pagó el cliente en órdenes con afiliado; 'base de comisión' = precio de "
        "lista que usa TikTok para comisionar."),
        ("Ad spend / ROAS: la API de TikTok Ads no devuelve gasto de GMV Max para el anunciante conectado. "
        "PENDIENTE: llenar desde Ads Manager."),
    ), "partial", "partial"),
    SectionDef("MIX", "Mezcla productos", "Product mix: Victoria vs Navidad", "ACTUAL DATA", _t(
        ("by_family", "Por familia de producto"),
        ("by_sku", "Por SKU"),
    ), (
        ("gmv = precio de lista - descuento del vendedor - descuento de TikTok (misma definición que Store GMV). "
        "net_gmv = sin unidades canceladas."),
    ), "full", "full"),
    SectionDef("S03", "S03 Embudo creadores", "The creator funnel", "ACTUAL DATA", _t(
        ("by_status", "Muestras del periodo por estatus actual (COMPLETED = ya publicó)"),
        ("maturity", "Tasa de publicación madura vs reciente"),
        ("backlog", "Backlog actual: creadores con muestra que aún no publican (a hoy)"),
        ("invites", "Invitaciones vs aceptaciones (campañas Target)"),
    ), (
        ("Invited→Accepted = campañas Target (S05, nivel tienda). Accepted→Posted se aproxima con las muestras: "
        "COMPLETED = contenido publicado; CONTENT_PENDING = recibió la muestra y no ha publicado."),
        "Tasa madura = muestras con 14+ días desde la orden.",
    ), "partial", "store"),
    SectionDef("S04", "S04 Contenido", "Content output", "ACTUAL DATA", _t(
        ("summary", "Resumen"),
        ("distribution", "Distribución de videos por creador"),
        ("videos", "Videos publicados en el periodo por creador"),
        ("sellers", "Creadores con venta en el periodo (órdenes de afiliado)"),
        ("lives", "Sesiones LIVE del periodo por creador"),
    ), (
        ("Videos = API 'video performance' (videos de creadores con el producto). La API devuelve videos con "
        "actividad en su ventana: el total es un mínimo. Videos y LIVE son nivel tienda."),
        "Hit rate = creadores que publicaron y vendieron / creadores que publicaron.",
    ), "partial", "partial"),
    SectionDef("S05", "S05 Campañas", "Campaign results (Target Collaboration)", "ACTUAL DATA", _t(
        ("campaigns", "Campañas creadas en el periodo"),
        ("by_prefix", "Agrupadas por prefijo (EXP, LIV, LFS, REP...)"),
        ("totals", "Totales: nuevas vs anteriores"),
    ), (
        ("Fuente: API de TikTok Shop (Affiliate → Target collaborations). Conteos ACUMULADOS a la fecha de "
        "extracción (la API no da historia)."),
        "PENDIENTE: 'How creators were chosen' (filtros de cada campaña) no está en la API.",
    ), "store", "store"),
    SectionDef("S06", "S06 Target vs Open", "How we find creators: Target vs Open Collaboration", "ACTUAL DATA", _t(
        ("channels", "Atribución por canal (inferido por tasa de comisión)"),
        ("both", "Creadores que vendieron en ambos canales"),
        ("share", "Creator share of store GMV"),
    ), (
        ("La API no trae el tipo de colaboración; se infiere por la tasa: Target = 20%; Open = 12%-16.5%. "
        "'Sin tasa' = Shop Ads u órdenes no elegibles."),
        "PENDIENTE: los creadores flat fee se separan a mano dentro de Target.",
    ), "full", "full"),
    SectionDef("S08", "S08 Ventas diarias", "Sales so far (daily and weekly GMV)", "ACTUAL DATA", _t(
        ("daily", "Ventas diarias (órdenes + Analytics + canal)"),
        ("weekly", "GMV por semana (lunes a domingo)"),
        ("peak", "Top 5 días por órdenes"),
    ), (
        ("orders / gmv = órdenes de clientes por día (hora del Pacífico); analytics_* y gmv_video/live/"
        "product_card = Analytics oficial (nivel tienda)."),
    ), "partial", "partial"),
    SectionDef("S09", "S09 Origen ordenes", "Where the orders came from (paid vs non-ad)", "ACTUAL DATA", _t(
        ("origin", "Órdenes por origen"),
        ("by_content", "GMV por canal de contenido (Analytics)"),
    ), (
        "orders_with_shop_ads_commission = órdenes liquidadas con comisión de anuncios de afiliado: es un MÍNIMO.",
        "PENDIENTE: el conteo de órdenes GMV Max sale de Ads Manager. Non-Ad Orders = total - GMV Max.",
    ), "partial", "partial"),
    SectionDef("S10-S11", "S10-S11 Ads", "Ads (GMV Max)", "ACTUAL DATA", _t(
        ("spend", "Gasto de anuncios en la base"),
    ), (
        "PENDIENTE: export de TikTok Ads Manager → GMV Max (gasto, ingresos, órdenes, ROAS, CPA, creativos).",
        "PENDIENTE: Shop rank (Kitchenware) y ranking de Kalodata (captura manual).",
    ), "store", "store"),
    SectionDef("S12", "S12 Embudo superior", "Upper funnel and Amazon halo", "TIKTOK + AMAZON", _t(
        ("funnel", "Embudo de la tienda (Analytics)"),
        ("by_source", "Impresiones / visitas / GMV por canal"),
        ("organic_account", "Cuentas orgánicas conectadas: seguidores, likes y videos"),
        ("organic_videos", "Videos publicados en el periodo por cuenta orgánica"),
    ), (
        "Analytics de TikTok Shop (nivel tienda). VIDEO + LIVE = impresiones desde contenido de creadores.",
        ("Cuentas orgánicas: las que se conectaron en TikTok orgánico → Conexión. Seguidores y vistas son las cifras "
        "actuales de TikTok; el crecimiento sale de nuestras fotos diarias (solo desde que se conectó cada cuenta)."),
        "PENDIENTE: Amazon Brand Analytics (búsquedas de marca semanales y comparativo YoY).",
    ), "store", "store"),
    SectionDef("S13", "S13 Muestras", "Sample program", "REAL + ESTIMATED", _t(
        ("kpis", "KPIs"),
        ("cost", "Costo real de las muestras"),
        ("by_sku", "Muestras por SKU"),
        ("detail", "Detalle por muestra"),
    ), (
        ("COGS = costo landed vigente a la fecha de la orden. Envío real = etiqueta Redo o envío de TikTok "
        "liquidado; sin cargo todavía = estimado al promedio real del periodo."),
    ), "full", "partial"),
    SectionDef("S14", "S14 Envios", "Shipping cost and delivery times", "REAL + ESTIMATED", _t(
        ("hero_region", "Prensa 8\" (TOR-003, 1 unidad): etiqueta Redo y entrega por región"),
        ("hero_region_carrier", "Prensa 8\" por región × carrier"),
        ("by_carrier", "Órdenes no canceladas por carrier y tipo"),
        ("by_family_carrier", "Órdenes no canceladas por familia y carrier"),
        ("customers_region", "Clientes por región"),
        ("redo_charges", "Cargos de Redo del periodo por tipo (todos los canales)"),
    ), (
        "Etiqueta = costo real cobrado por Redo. Amazon MCF no lleva etiqueta Redo (su tarifa no está en las APIs).",
        "median_transit_days = recolección → entrega; solo órdenes ya entregadas.",
    ), "partial", "partial"),
    SectionDef("S15", "S15 Unit economics", "Unit economics per paid order", "REAL + ESTIMATED", _t(
        ("pnl", "P&L por orden pagada liquidada (promedios; family vacía = TOTAL)"),
        ("coverage", "Cobertura del P&L"),
        ("no_cogs", "SKUs vendidos SIN costo (COGS) cargado"),
        ("rates", "Órdenes de afiliado por tasa de comisión"),
        ("referral", "Tasa efectiva de referral fee (% del bruto)"),
    ), (
        "Base: órdenes pagadas ya liquidadas (fees y comisiones reales) con costo real de envío.",
        ("Contribución antes de anuncios = ventas después de descuento - fees - comisiones - envío - COGS. "
        "Un SKU sin COGS cuenta como $0 (ver tabla de SKUs sin costo)."),
    ), "partial", "partial"),
    SectionDef("S16", "S16 Gasto", "Spend in the month", "REAL + ESTIMATED", _t(
        ("lines", "Líneas de gasto"),
        ("efficiency", "Base para eficiencia"),
    ), (
        "PENDIENTE: GMV Max, herramientas, flat fee, eventos y LIVE/creativos salen de Ads Manager y contabilidad.",
        "Las comisiones de afiliado no son gasto de caja fijo: van en fila separada.",
    ), "partial", "partial"),
    SectionDef("S17-S18", "S17-S18 Acumulado", "Plan view (cumulative)", "CUMULATIVE", _t(
        ("cumulative", "Acumulado mensual"),
    ), (
        "PENDIENTE: el Financial Plan V2 (plan a Day X por línea) no está en la base.",
    ), "partial", "partial"),
    SectionDef("S20-S21", "S20-S21 Plataforma", "Platform health, payouts, returns, promotions and service",
               "ACTUAL DATA", _t(
        ("payouts", "Pagos a banco (payouts) del periodo"),
        ("statements", "Estados de liquidación del periodo"),
        ("returns", "Devoluciones / reembolsos / cancelaciones"),
        ("reasons", "Principales motivos"),
        ("promotions", "Promociones activas en el periodo"),
        ("coupons", "Cupones activos en el periodo"),
        ("service", "Servicio al cliente por día"),
    ), (
        "PENDIENTE: Shop Performance Score, Shop Rank y nivel de liquidación (captura de Seller Center).",
    ), "store", "store"),
)
SECTION_BY_ID = {s.id: s for s in SECTIONS}

GLANCE_METRICS: tuple[tuple[str, str, str], ...] = (
    # (id, etiqueta, filtros que respeta: "p" = producto (familia/SKU), "c" = canal; "" = nivel tienda)
    ("store_gmv_per_day", "Store GMV per day ($)", "pc"),
    ("store_gmv", "Store GMV ($)", "pc"),
    ("store_orders", "Store orders (#)", "pc"),
    ("cancelled_orders", "Cancelled orders (#)", "pc"),
    ("net_gmv", "Net GMV sin cancelaciones ($)", "pc"),
    ("aov", "Average order value ($)", "pc"),
    ("analytics_gmv", "Store GMV según Analytics ($)", ""),
    ("analytics_orders", "Store orders según Analytics (#)", ""),
    ("analytics_last_day", "Analytics: último día con datos", ""),
    ("buyers", "Buyers (#, Analytics)", ""),
    ("creator_gmv_paid", "Creator-attributed GMV, pagado por cliente ($)", "pc"),
    ("creator_gmv_base", "Creator-attributed GMV, base de comisión ($)", "pc"),
    ("creators_with_sale", "Creators with a sale (#)", "pc"),
    ("creator_orders", "Creator orders (#)", "pc"),
    ("target_campaigns", "New Target campaigns created (#)", ""),
    ("target_invited", "New Target invitations (#)", ""),
    ("target_accepted", "Accepted in those campaigns (#, a hoy)", ""),
    ("samples_shipped", "Free samples shipped (#)", "p"),
    ("ad_spend", "Ad spend ($)", ""),
    ("ad_spend_per_day", "Ad spend per day ($)", ""),
    ("calendar_days", "Calendar days in window", ""),
)

MANUAL: tuple[tuple[str, str, str], ...] = (
    ("S02, S09, S10-S11, S16", "TikTok Ads Manager → GMV Max",
     "Gasto diario, ingresos atribuidos, órdenes de anuncios, ROAS, CPA; nivel creativo (vistas 6s, CTR)."),
    ("S10, S20", "Seller Center → Rankings", "Shop rank en Kitchenware (captura con fecha) y promedio de 30 días."),
    ("S10, S20", "Kalodata", "Ranking de búsqueda 'tortilla press' de los SKUs principales vs #1."),
    ("S12", "Amazon Brand Analytics", "Búsquedas semanales de marca y comparativo YoY."),
    ("S12", "TikTok Studio (solo si la cuenta no está conectada)",
     "Impresiones, alcance y demografía de la cuenta de marca: la API no los entrega aunque la cuenta esté conectada."),
    ("S16, S17", "Contabilidad / facturas", "Herramientas, flat fee y pagos fijos a creadores, eventos, LIVE y creativos."),
    ("S17-S19", "Financial Plan V2", "Plan a Day X por línea, metas (Gates) y supuestos."),
    ("S21", "Seller Center → Account health / Finance", "Shop Performance Score, nivel de liquidación y violaciones."),
    ("S05", "Nomenclatura interna de campañas", "Filtros con que se eligió a los creadores de cada campaña."),
    ("S15", "Costos landed", "COGS de los SKUs en 'SKUs vendidos SIN costo' (hoy cuentan como $0)."),
)


# Canal de atribución de una orden, inferido por la tasa de comisión del afiliado (la API no da el tipo).
CHANNELS: dict[str, str] = {
    "target": "Target Collaboration (20%)",
    "open": "Open Collaboration (12-16.5%)",
    "shop_ads": "Sin tasa (Shop Ads / no elegible)",
    "other": "Otra tasa de comisión",
    "none": "Sin creador (venta directa de la tienda)",
}
METRIC_IDS = frozenset(m[0] for m in GLANCE_METRICS)
TABLE_IDS = frozenset(f"{s.id}.{t.id}" for s in SECTIONS for t in s.tables)


def catalog() -> dict[str, Any]:
    """Lo que el usuario puede elegir: secciones, tablas, métricas, familias, canales y pendientes."""
    return {
        "sections": [
            {"id": s.id, "sheet": s.sheet, "title": s.title, "label": s.label,
             "product_scope": s.product_scope, "channel_scope": s.channel_scope,
             "tables": [{"id": f"{s.id}.{t.id}", "name": t.name} for t in s.tables]}
            for s in SECTIONS
        ],
        "metrics": [{"id": i, "label": label, "product_filtered": "p" in f, "channel_filtered": "c" in f}
                    for i, label, f in GLANCE_METRICS],
        "families": [{"id": k, "label": v} for k, v in FAMILIES.items()],
        "channels": [{"id": k, "label": v} for k, v in CHANNELS.items()],
        "manual": [{"slides": a, "source": b, "missing": c} for a, b, c in MANUAL],
    }


# --------------------------------------------------------------------------------------- parámetros
@dataclass(frozen=True)
class ReportParams:
    start: date
    end: date
    prev_start: date
    prev_end: date
    family: str | None = None  # clave de FAMILIES
    include_cancelled: bool = True
    sections: frozenset[str] | None = None  # None = todas
    tables: frozenset[str] | None = None  # "S02.glance"...; None = todas
    metrics: frozenset[str] | None = None  # ids de GLANCE_METRICS; None = todas
    skus: frozenset[str] | None = None  # SKU del vendedor; None = todos
    channels: frozenset[str] | None = None  # claves de CHANNELS; None = todos

    @property
    def family_label(self) -> str | None:
        return FAMILIES.get(self.family) if self.family else None

    @property
    def product_filtered(self) -> bool:
        return bool(self.family or self.skus)

    @property
    def channel_filtered(self) -> bool:
        return self.channels is not None and set(self.channels) != set(CHANNELS)

    def product_filter_labels(self, lang: Lang = DEFAULT_LANG) -> list[str]:
        """Filtros de producto activos (familia y SKU), legibles en `lang`."""
        out = []
        if self.family:
            out.append(tr(lang, "familia {name}", name=self.family_label))
        if self.skus:
            out.append(tr(lang, "SKU {skus}", skus=", ".join(sorted(self.skus))))
        return out

    def channel_filter_labels(self, lang: Lang = DEFAULT_LANG) -> list[str]:
        """Filtro de canal de atribución activo, legible en `lang`."""
        if not self.channel_filtered:
            return []
        names = ", ".join(tr(lang, CHANNELS[c]) for c in sorted(self.channels or ()))
        return [tr(lang, "canal {names}", names=names)]

    def filter_labels(self, lang: Lang = DEFAULT_LANG) -> list[str]:
        """Descripción legible de los filtros activos (para notas, README y metadatos)."""
        out = [*self.product_filter_labels(lang), *self.channel_filter_labels(lang)]
        if not self.include_cancelled:
            out.append(tr(lang, "sin canceladas"))
        return out


def previous_window(start: date, end: date) -> tuple[date, date]:
    """Mes calendario anterior si la ventana es un mes completo; si no, la ventana del mismo largo justo antes."""
    if start.day == 1 and (end + timedelta(days=1)).day == 1:
        prev_end = start - timedelta(days=1)
        return prev_end.replace(day=1), prev_end
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


# --------------------------------------------------------------------------------------- funciones puras
def fam_of(sku: str | None, name: str | None = None) -> str:
    s = (sku or "").upper()
    if s.startswith("XMAS"):
        return NAVIDAD
    if s.startswith(("TOR", "GDL", "SKL", "GAD")) or "victoria" in (name or "").lower():
        return VICTORIA
    return "Otros" if s else "Sin SKU"


def region_of(state: str | None) -> str:
    if not state:
        return "Sin estado"
    return STATE_REGION.get(state, "Otro: " + state)


def ratio(a: Any, b: Any, digits: int = 4) -> float | None:
    try:
        return round(a / b, digits) if a is not None and b else None
    except TypeError:
        return None


def item_paid(i: Row) -> float:
    return (i.get("original_price") or 0) - (i.get("seller_discount") or 0) - (i.get("platform_discount") or 0)


def channel_key(rate: Any) -> str:
    """Clave de CHANNELS para una orden de afiliado según su tasa de comisión."""
    if rate is None:
        return "shop_ads"
    r = float(rate)
    if r >= 0.195:
        return "target"
    if 0.10 <= r <= 0.19:
        return "open"
    return "other"


def channel_of(rate: Any) -> str:
    """Etiqueta del canal de afiliado (la tasa exacta cuando no es Target ni Open)."""
    key = channel_key(rate)
    return f"Otra tasa ({float(rate):.1%})" if key == "other" else CHANNELS[key]


def expand_skus(selected: frozenset[str] | None, aliases: list[tuple[str, str]]) -> frozenset[str] | None:
    """Agrega los alias de plataforma de cada SKU elegido (y el SKU maestro de cada alias elegido).

    `aliases` = [(alias, sku maestro)]. Así un filtro por "XMAS-8027" también toma "XMAS8027"."""
    if not selected:
        return selected
    out = set(selected)
    for alias, master in aliases:
        if master in selected:
            out.add(alias)
        if alias in selected:
            out.add(master)
    return frozenset(out)


def metric_filter_status(dims: str, p: ReportParams) -> str:
    """'aplica' / 'parcial' / 'nivel tienda': cuánto de los filtros activos respeta una métrica."""
    active = {d for d, on in (("p", p.product_filtered), ("c", p.channel_filtered)) if on}
    hit = active & set(dims)
    if not active or hit == active:
        return "aplica"
    return "parcial" if hit else "nivel tienda"


def scope_note(kind: str, scope: str, labels: list[str], lang: Lang = DEFAULT_LANG) -> str | None:
    """Nota de una sección sobre cuánto le aplican los filtros activos de un tipo (producto o canal).

    `kind` es "producto" o "canal" (en español, como clave del catálogo).
    """
    if not labels or scope == "full":
        return None
    what = ", ".join(labels)
    if scope == "partial":
        return tr(
            lang,
            "Filtro de {kind} ({what}): aplica solo a las tablas que tienen ese dato; el resto es nivel tienda.",
            kind=tr(lang, kind),
            what=what,
        )
    return tr(
        lang,
        "Filtro de {kind} ({what}): no aplica (TikTok da estos datos solo a nivel tienda).",
        kind=tr(lang, kind),
        what=what,
    )


ItemFilter = Callable[[Row], bool]


def item_filter(family: str | None, skus: frozenset[str] | None) -> ItemFilter | None:
    """Predicado de unidad para los filtros de producto; None si no hay filtro."""
    if not family and not skus:
        return None

    def keep(i: Row) -> bool:
        if family and fam_of(i.get("seller_sku"), i.get("product_name")) != family:
            return False
        return not skus or (i.get("seller_sku") or "") in skus

    return keep


def _clean(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


@dataclass
class Order:
    """Orden ya filtrada por producto: importes e items solo de las unidades que pasan el filtro."""

    id: str
    day: str
    status: str | None
    is_sample: bool
    state: str | None
    carrier: str | None
    items: list[Row]
    gmv: float
    list_value: float
    seller_discount: float
    platform_discount: float
    shipping_fee: float | None
    tax: float | None
    total: float | None

    @property
    def void(self) -> bool:
        return self.status in VOID


def view_order(snap: Row, keep: ItemFilter | None) -> Order | None:
    """Convierte una fila de order_snapshot en Order. Con filtro de producto (`keep`), solo las unidades que lo
    pasan y sus importes; None si la orden no tiene ninguna."""
    items = list(snap.get("items") or [])
    if keep is not None:
        items = [i for i in items if keep(i)]
        if not items:
            return None
        money = {
            "gmv": round(sum(item_paid(i) for i in items), 2),
            "list_value": round(sum(i.get("original_price") or 0 for i in items), 2),
            "seller_discount": round(sum(i.get("seller_discount") or 0 for i in items), 2),
            "platform_discount": round(sum(i.get("platform_discount") or 0 for i in items), 2),
            "shipping_fee": None, "tax": None, "total": None,  # no se pueden partir por producto
        }
    else:
        f = lambda k: float(snap.get(k) or 0)
        money = {"gmv": f("sub_total"), "list_value": f("list_value"), "seller_discount": f("seller_discount"),
                 "platform_discount": f("platform_discount"), "shipping_fee": f("shipping_fee"),
                 "tax": f("tax"), "total": f("total_amount")}
    day = snap["order_date"]
    return Order(id=snap["external_order_id"], day=day.isoformat() if isinstance(day, date) else str(day),
                 status=snap.get("status"), is_sample=bool(snap.get("is_sample")), state=snap.get("ship_state"),
                 carrier=snap.get("carrier"), items=items, **money)


def order_kpis(orders: list[Order]) -> Row:
    """Venta de clientes (sin muestras) de una lista de órdenes."""
    cust = [o for o in orders if not o.is_sample]
    net = [o for o in cust if not o.void]
    s = lambda lst, k: round(sum((getattr(o, k) or 0) for o in lst), 2)
    gmv = s(cust, "gmv")
    return {
        "orders": len(cust), "gmv": gmv,
        "cancelled_orders": len(cust) - len(net), "cancelled_gmv": round(gmv - s(net, "gmv"), 2),
        "net_orders": len(net), "net_gmv": s(net, "gmv"),
        "list_value": s(cust, "list_value"), "seller_discount": s(cust, "seller_discount"),
        "platform_discount": s(cust, "platform_discount"), "buyer_shipping_paid": s(cust, "shipping_fee"),
        "tax": s(cust, "tax"), "total_charged": s(cust, "total"),
        "sample_orders": len(orders) - len(cust),
        "avg_order_value": ratio(gmv, len(cust)),
    }


def product_mix(orders: list[Order]) -> tuple[list[Row], list[Row]]:
    """(por familia, por SKU) con GMV, descuentos y cancelaciones; solo órdenes de clientes."""
    by_sku: dict[tuple[str, str], Row] = {}
    by_fam: dict[str, Row] = {}
    for o in orders:
        if o.is_sample:
            continue
        for i in o.items:
            fam = fam_of(i.get("seller_sku"), i.get("product_name"))
            for key, store in (((fam, i.get("seller_sku") or "(sin sku)"), by_sku), (fam, by_fam)):
                e = store.setdefault(key, {"orders": set(), "units": 0, "gmv": 0.0, "list": 0.0, "sd": 0.0, "pd": 0.0,
                                           "c_units": 0, "c_gmv": 0.0, "name": i.get("product_name")})
                e["orders"].add(o.id)
                e["units"] += 1
                e["gmv"] += item_paid(i)
                e["list"] += i.get("original_price") or 0
                e["sd"] += i.get("seller_discount") or 0
                e["pd"] += i.get("platform_discount") or 0
                if o.void:
                    e["c_units"] += 1
                    e["c_gmv"] += item_paid(i)
    total = sum(e["gmv"] for e in by_fam.values()) or 1

    def out(e: Row) -> Row:
        return {"orders": len(e["orders"]), "units": e["units"], "gmv": round(e["gmv"], 2),
                "share_gmv": round(e["gmv"] / total, 4), "list_value": round(e["list"], 2),
                "seller_discount": round(e["sd"], 2), "platform_discount": round(e["pd"], 2),
                "avg_price_paid_per_unit": ratio(e["gmv"], e["units"]),
                "discount_pct_of_list": ratio(e["sd"] + e["pd"], e["list"]),
                "cancelled_units": e["c_units"], "cancelled_gmv": round(e["c_gmv"], 2),
                "net_gmv": round(e["gmv"] - e["c_gmv"], 2)}

    fam_rows = sorted(({"family": k, **out(e)} for k, e in by_fam.items()), key=lambda r: -r["gmv"])
    sku_rows = sorted(({"family": k[0], "sku": k[1], "product": e["name"], **out(e)} for k, e in by_sku.items()),
                      key=lambda r: -r["gmv"])
    return fam_rows, sku_rows


def daily_sales(orders: list[Order]) -> dict[str, Row]:
    out: dict[str, Row] = {}
    for o in orders:
        r = out.setdefault(o.day, {"day": o.day, "orders": 0, "gmv": 0.0, "cancelled": 0, "gmv_victoria": 0.0,
                                   "gmv_navidad": 0.0, "sample_orders": 0})
        if o.is_sample:
            r["sample_orders"] += 1
            continue
        r["orders"] += 1
        r["gmv"] += o.gmv
        r["cancelled"] += o.void
        for i in o.items:
            key = "gmv_navidad" if fam_of(i.get("seller_sku"), i.get("product_name")) == NAVIDAD else "gmv_victoria"
            r[key] += item_paid(i)
    for r in out.values():
        for k in ("gmv", "gmv_victoria", "gmv_navidad"):
            r[k] = round(r[k], 2)
    return out


def weekly(daily: list[Row]) -> list[Row]:
    wk: dict[str, Row] = {}
    for r in daily:
        d = date.fromisoformat(r["day"])
        start = (d - timedelta(days=d.weekday())).isoformat()
        e = wk.setdefault(start, {"week_start": start, "first_day": r["day"], "last_day": r["day"], "days": 0,
                                  "orders": 0, "gmv": 0.0})
        e["last_day"] = r["day"]
        e["days"] += 1
        e["orders"] += r.get("orders") or 0
        e["gmv"] += r.get("gmv") or 0
    return [{**e, "gmv": round(e["gmv"], 2), "gmv_per_day": round(e["gmv"] / e["days"], 2)} for e in wk.values()]


# --------------------------------------------------------------------------------------- contexto
SectionResult = tuple[list[Row], list[str]]  # (tablas [{id, rows}], notas extra)


@dataclass
class _Ctx:
    session: AsyncSession
    p: ReportParams
    tt: int | None
    orders: dict[str, Order] = field(default_factory=dict)  # id -> orden (ambas ventanas, ya filtradas)
    names: dict[str, str] = field(default_factory=dict)
    memo: dict[str, Any] = field(default_factory=dict)
    skus: frozenset[str] | None = None  # SKU elegidos + sus alias (ver expand_skus)
    lang: Lang = DEFAULT_LANG  # idioma de las notas y estados que arma cada sección

    @property
    def fam(self) -> str | None:
        return self.p.family_label

    @property
    def channels(self) -> frozenset[str] | None:
        return self.p.channels if self.p.channel_filtered else None

    def days(self, a: date, b: date) -> int:
        return max((min(b, datetime.now(UTC).date()) - a).days + 1, 0)

    async def rows(self, sql: str, **params: Any) -> list[Row]:
        p = {"d0": self.p.start, "d1": self.p.end, "tt": self.tt, **params}
        result = await self.session.execute(text(sql), p)
        cols = list(result.keys())
        return [{k: _clean(v) for k, v in zip(cols, row, strict=True)} for row in result.fetchall()]

    async def one(self, sql: str, **params: Any) -> Row:
        rows = await self.rows(sql, **params)
        return rows[0] if rows else {}

    def window(self, a: date, b: date) -> list[Order]:
        lo, hi = a.isoformat(), b.isoformat()
        return [o for o in self.orders.values() if lo <= o.day <= hi]

    def paid(self, ids: set[str]) -> float:
        return round(sum(self.orders[i].gmv for i in ids if i in self.orders), 2)

    def sku_ok(self, sku: str | None) -> bool:
        """¿Pasa este SKU los filtros de producto (familia y SKU)?"""
        if self.fam and fam_of(sku, self.names.get(sku or "")) != self.fam:
            return False
        return not self.skus or (sku or "") in self.skus

    def affiliate_ok(self, row: Row) -> bool:
        """¿Pasa esta orden de afiliado los filtros de producto y de canal?"""
        if not self.sku_ok(row["sku"]):
            return False
        return self.channels is None or channel_key(row["commission_rate"]) in self.channels

    async def memoize(self, key: str, fn: Callable[[], Awaitable[Any]]) -> Any:
        if key not in self.memo:
            self.memo[key] = await fn()
        return self.memo[key]

    # ---- datos compartidos entre secciones
    async def affiliates(self, a: date, b: date) -> list[Row]:
        async def load() -> list[Row]:
            rows = await self.rows(
                """select external_order_id, order_date, creator_username, sku, commission_base, commission,
                   commission_rate, content_id, content_type
                   from sales.affiliate_order where account_id=:tt and order_date between :a and :b""", a=a, b=b)
            return [r for r in rows if self.affiliate_ok(r)]
        return await self.memoize(f"aff:{a}:{b}", load)

    async def samples(self, a: date, b: date) -> list[Row]:
        """Una fila por orden de muestra con COGS, etiqueta, creador y estatus de la solicitud."""
        async def load() -> list[Row]:
            rows = await self.rows(
                """with s as (select sl.external_order_id, min(sl.order_date) order_date, sum(sl.units) units,
                      string_agg(distinct sl.sku, ',') skus from sales.sample_line sl
                      where sl.account_id=:tt and sl.order_date between :a and :b group by 1),
                   c as (select s.external_order_id, sum(sl.units * coalesce((select h.amount
                         from catalog.product_cost_history h join catalog.product p on p.id=h.product_id
                         where p.sku=sl.sku and h.component_type_id=1 and h.valid_from<=sl.order_date
                         order by h.valid_from desc limit 1),0)) cogs
                      from s join sales.sample_line sl on sl.external_order_id=s.external_order_id group by 1),
                   lab as (select external_order_id, sum(amount) amount from sales.shipping_label_cost
                      where source='redo' group by 1),
                   tts as (select external_order_id, -sum(amount) amount from sales.settlement_fee
                      where concept='shipping' group by 1)
                   select s.order_date, s.external_order_id, s.skus, s.units, c.cogs, lab.amount redo_label,
                     tts.amount tiktok_shipping, a.creator_username creator, a.status
                   from s join c using (external_order_id) left join lab using (external_order_id)
                     left join tts using (external_order_id)
                     left join lateral (select creator_username, status from sales.sample_application sa
                       where sa.external_order_id=s.external_order_id limit 1) a on true
                   order by s.order_date""", a=a, b=b)
            return [r for r in rows if any(self.sku_ok(k) for k in (r["skus"] or "").split(","))]
        return await self.memoize(f"smp:{a}:{b}", load)

    async def sample_cost(self) -> Row:
        smp = await self.samples(self.p.start, self.p.end)
        real = [r for r in smp if r["redo_label"] is not None or r["tiktok_shipping"] is not None]
        ship_real = sum((r["redo_label"] if r["redo_label"] is not None else r["tiktok_shipping"]) or 0 for r in real)
        avg_label = ratio(ship_real, len(real), 2)
        cogs = sum(r["cogs"] or 0 for r in smp)
        n_est = len(smp) - len(real)
        ship_est = (avg_label or 0) * n_est
        total = cogs + ship_real + ship_est
        return {"n": len(smp), "real": len(real), "ship_real": ship_real, "avg_label": avg_label, "cogs": cogs,
                "n_est": n_est, "ship_est": ship_est, "total": total}

    async def creator(self, a: date, b: date) -> Row:
        aff = await self.affiliates(a, b)
        ids = {r["external_order_id"] for r in aff}
        return {"orders": len(ids), "creators": len({r["creator_username"] for r in aff if r["creator_username"]}),
                "commission_base": round(sum(r["commission_base"] or 0 for r in aff), 2),
                "commission_est": round(sum(r["commission"] or 0 for r in aff), 2),
                "creator_gmv_paid": self.paid(ids)}

    async def store(self, a: date, b: date) -> Row:
        return await self.memoize(f"store:{a}:{b}", lambda: self.one(
            """select sum(gmv) gmv, sum(orders) orders, sum(buyers) buyers, sum(units) units,
               sum(impressions) impressions, sum(page_views) page_views, sum(visitors) visitors,
               count(*) days, max(day) last_day
               from sales.traffic_daily where account_id=:tt and source='ALL' and day between :a and :b""", a=a, b=b))

    async def invites(self, a: date, b: date) -> Row:
        return await self.one(
            """select count(*) campaigns, sum(invited_count) invited, sum(creator_count) accepted
               from ops.tiktok_target_collaboration where created_time::date between :a and :b""", a=a, b=b)

    async def ad_spend(self, a: date, b: date) -> Row:
        return await self.one(
            """select sum(spend) spend, count(*) days_with_spend from sales.ad_spend_daily
               where account_id=:tt and spend_date between :a and :b""", a=a, b=b)

    async def sellers(self) -> list[Row]:
        acc: dict[str, Row] = {}
        for r in await self.affiliates(self.p.start, self.p.end):
            e = acc.setdefault(r["creator_username"] or "(sin usuario)", {
                "creator_username": r["creator_username"], "orders": set(), "commission_base": 0.0,
                "commission": 0.0, "contents": set(), "content_types": set()})
            e["orders"].add(r["external_order_id"])
            e["commission_base"] += r["commission_base"] or 0
            e["commission"] += r["commission"] or 0
            if r["content_id"]:
                e["contents"].add(r["content_id"])
            if r["content_type"]:
                e["content_types"].add(r["content_type"])
        rows = [{"creator_username": e["creator_username"], "orders": len(e["orders"]),
                 "creator_gmv_paid": self.paid(e["orders"]), "commission_base": round(e["commission_base"], 2),
                 "commission": round(e["commission"], 2), "contents": len(e["contents"]),
                 "content_types": ",".join(sorted(e["content_types"]))} for e in acc.values()]
        return sorted(rows, key=lambda r: -r["commission_base"])


# --------------------------------------------------------------------------------------- secciones
async def _s02(c: _Ctx) -> SectionResult:
    p = c.p

    async def kpis(a: date, b: date) -> Row:
        days = c.days(a, b)
        o = order_kpis(c.window(a, b))
        s, cr, iv, ad = await c.store(a, b), await c.creator(a, b), await c.invites(a, b), await c.ad_spend(a, b)
        smp = await c.samples(a, b)
        return {
            "store_gmv_per_day": ratio(o["gmv"], days, 2), "store_gmv": o["gmv"], "store_orders": o["orders"],
            "cancelled_orders": o["cancelled_orders"], "net_gmv": o["net_gmv"], "aov": o["avg_order_value"],
            "analytics_gmv": s.get("gmv"), "analytics_orders": s.get("orders"),
            "analytics_last_day": s.get("last_day"), "buyers": s.get("buyers"),
            "creator_gmv_paid": cr["creator_gmv_paid"], "creator_gmv_base": cr["commission_base"],
            "creators_with_sale": cr["creators"], "creator_orders": cr["orders"],
            "target_campaigns": iv.get("campaigns"), "target_invited": iv.get("invited"),
            "target_accepted": iv.get("accepted"), "samples_shipped": len(smp),
            "ad_spend": ad.get("spend"), "ad_spend_per_day": ratio(ad.get("spend"), days, 2),
            "calendar_days": days,
        }

    cur, prev = await kpis(p.start, p.end), await kpis(p.prev_start, p.prev_end)
    cur_l, prev_l = f"Actual ({p.start} a {p.end})", f"Anterior ({p.prev_start} a {p.prev_end})"
    glance = []
    for mid, label, dims in GLANCE_METRICS:
        if p.metrics is not None and mid not in p.metrics:
            continue
        pv, cv = prev[mid], cur[mid]
        num = isinstance(cv, (int, float)) and isinstance(pv, (int, float))
        row = {"Metric": label, prev_l: pv, cur_l: cv, "Change (x)": ratio(cv, pv) if num else None}
        if p.product_filtered or p.channel_filtered:
            row["Filtros"] = metric_filter_status(dims, p)
        glance.append(row)

    async def by_family(a: date, b: date) -> list[Row]:
        days = c.days(a, b)
        acc: dict[str, Row] = {}
        for o in c.window(a, b):
            if o.is_sample:
                continue
            fams = set()
            for i in o.items:
                f = fam_of(i.get("seller_sku"), i.get("product_name"))
                e = acc.setdefault(f, {"orders": set(), "units": 0, "gmv": 0.0})
                e["units"] += 1
                e["gmv"] += item_paid(i)
                fams.add(f)
            for f in fams:
                acc[f]["orders"].add(o.id)
        aff = await c.affiliates(a, b)
        smp = await c.samples(a, b)
        fam_of_sku = lambda s: fam_of(s, c.names.get(s or ""))
        out = []
        for f in sorted(set(acc) | {fam_of_sku(r["sku"]) for r in aff}):
            e = acc.get(f, {"orders": set(), "units": 0, "gmv": 0.0})
            af = [r for r in aff if fam_of_sku(r["sku"]) == f]
            out.append({"family": f, "gmv": round(e["gmv"], 2), "gmv_per_day": ratio(e["gmv"], days, 2),
                        "orders": len(e["orders"]), "units": e["units"],
                        "creator_orders": len({r["external_order_id"] for r in af}),
                        "creators_with_a_sale": len({r["creator_username"] for r in af}),
                        "creator_gmv_commission_base": round(sum(r["commission_base"] or 0 for r in af), 2),
                        "samples_shipped": sum(1 for r in smp if any(
                            fam_of_sku(k) == f for k in (r["skus"] or "").split(",")))})
        return out

    breakdown = [{"window": prev_l, **order_kpis(c.window(p.prev_start, p.prev_end))},
                 {"window": cur_l, **order_kpis(c.window(p.start, p.end))}]
    return [{"id": "glance", "rows": glance}, {"id": "family_cur", "rows": await by_family(p.start, p.end)},
            {"id": "family_prev", "rows": await by_family(p.prev_start, p.prev_end)},
            {"id": "breakdown", "rows": breakdown}], []


async def _mix(c: _Ctx) -> SectionResult:
    fam_rows, sku_rows = product_mix(c.window(c.p.start, c.p.end))
    return [{"id": "by_family", "rows": fam_rows}, {"id": "by_sku", "rows": sku_rows}], []


async def _campaign_totals(c: _Ctx) -> list[Row]:
    return await c.rows("""select case when created_time::date < :d0 then 'Campañas anteriores (referencia)'
          else 'Campañas nuevas del periodo' end grp, count(*) campaigns, sum(invited_count) invited,
          sum(creator_count) accepted, round(100.0*sum(creator_count)/nullif(sum(invited_count),0),1) accept_pct,
          sum(showcase_creator_count) showcase_creators
        from ops.tiktok_target_collaboration where created_time::date <= :d1 group by 1 order by 1 desc""")


async def _s03(c: _Ctx) -> SectionResult:
    smp = await c.samples(c.p.start, c.p.end)
    st: dict[str, Row] = {}
    for r in smp:
        e = st.setdefault(r["status"] or "(sin solicitud ligada)", {"samples": 0, "creators": set()})
        e["samples"] += 1
        if r["creator"]:
            e["creators"].add(r["creator"])
    by_status = sorted(({"status": k, "samples": e["samples"], "creators": len(e["creators"])} for k, e in st.items()),
                       key=lambda r: -r["samples"])
    cutoff = (c.p.end - timedelta(days=14)).isoformat()
    groups: dict[str, list[Row]] = {}
    for r in smp:
        key = "Muestras con 14+ días (maduras)" if str(r["order_date"]) <= cutoff else "Muestras de los últimos 14 días"
        groups.setdefault(key, []).append(r)
    maturity = []
    for k, lst in groups.items():
        posted = sum(1 for r in lst if r["status"] in ("COMPLETED", "OPS_COMPLETED"))
        maturity.append({"group": k, "samples": len(lst), "posted": posted,
                         "posted_pct": ratio(100 * posted, len(lst), 1)})
    backlog = await c.one("""select count(distinct creator_username) creators_pending, count(*) applications
        from sales.sample_application
        where account_id=:tt and status in ('CONTENT_PENDING','SHIPPED','AWAITING_SHIPMENT')""")
    return [{"id": "by_status", "rows": by_status}, {"id": "maturity", "rows": maturity},
            {"id": "backlog", "rows": [backlog]}, {"id": "invites", "rows": await _campaign_totals(c)}], []


async def _s04(c: _Ctx) -> SectionResult:
    vids = await c.rows("""select username, count(*) videos, sum(views) views, sum(gmv) gmv, sum(orders) orders
        from sales.video_performance where account_id=:tt and posted_at::date between :d0 and :d1
        group by 1 order by videos desc, gmv desc""")
    dist = {"1 video": 0, "2 videos": 0, "3-4 videos": 0, "5-9 videos": 0, "10+ videos": 0}
    for v in vids:
        n = v["videos"]
        dist["1 video" if n == 1 else "2 videos" if n == 2 else "3-4 videos" if n <= 4
             else "5-9 videos" if n <= 9 else "10+ videos"] += 1
    total_v = sum(v["videos"] for v in vids)
    sellers = await c.sellers()
    lives = await c.rows("""select username, count(*) sessions, sum(gmv) gmv, sum(orders) orders, sum(units) units
        from sales.live_session where account_id=:tt and start_at::date between :d0 and :d1
        group by 1 order by sessions desc""")
    tot_l = sum(r["sessions"] for r in lives)
    posted = {v["username"] for v in vids}
    sold = {s["creator_username"] for s in sellers}
    summary = {"creators_with_videos": len(vids), "videos_posted": total_v,
               "avg_videos_per_creator": ratio(total_v, len(vids), 2),
               "median_videos_per_creator": statistics.median(v["videos"] for v in vids) if vids else None,
               "top4_creators_share_of_videos": ratio(sum(v["videos"] for v in vids[:4]), total_v),
               "creators_with_a_sale": len(sellers), "creators_who_posted_and_sold": len(posted & sold),
               "hit_rate": ratio(len(posted & sold), len(posted)), "live_sessions": tot_l,
               "live_creators": len(lives), "top_live_creator": lives[0]["username"] if lives else None,
               "top_live_creator_share": ratio(lives[0]["sessions"], tot_l) if lives else None}
    return [{"id": "summary", "rows": [summary]},
            {"id": "distribution", "rows": [{"bucket": k, "creators": v} for k, v in dist.items()]},
            {"id": "videos", "rows": vids}, {"id": "sellers", "rows": sellers}, {"id": "lives", "rows": lives}], []


async def _s05(c: _Ctx) -> SectionResult:
    camps = await c.rows("""select name, split_part(name,'-',1) code, created_time::date created,
          end_time::date valid_until, status, has_free_sample, invited_count invited, creator_count accepted,
          round(100.0*creator_count/nullif(invited_count,0),1) accept_pct, showcase_creator_count showcase_creators,
          product_count
        from ops.tiktok_target_collaboration where created_time::date between :d0 and :d1 order by created_time""")
    prefix = await c.rows("""select substring(split_part(name,'-',1) from '^[A-Z]+') prefix,
          string_agg(split_part(name,'-',1), ', ' order by created_time) campaigns, count(*) n,
          sum(invited_count) invited, sum(creator_count) accepted,
          round(100.0*sum(creator_count)/nullif(sum(invited_count),0),1) accept_pct
        from ops.tiktok_target_collaboration where created_time::date between :d0 and :d1
        group by 1 order by 4 desc""")
    return [{"id": "campaigns", "rows": camps}, {"id": "by_prefix", "rows": prefix},
            {"id": "totals", "rows": await _campaign_totals(c)}], []


async def _s06(c: _Ctx) -> SectionResult:
    aff = await c.affiliates(c.p.start, c.p.end)
    acc: dict[str, Row] = {}
    for r in aff:
        e = acc.setdefault(channel_of(r["commission_rate"]), {"ids": set(), "creators": set(), "base": 0.0, "comm": 0.0})
        e["ids"].add(r["external_order_id"])
        if r["creator_username"]:
            e["creators"].add(r["creator_username"])
        e["base"] += r["commission_base"] or 0
        e["comm"] += r["commission"] or 0
    total = sum(c.paid(e["ids"]) for e in acc.values()) or None
    chan = sorted(({"channel": k, "orders": len(e["ids"]), "creators": len(e["creators"]),
                    "commission_base": round(e["base"], 2), "commission": round(e["comm"], 2),
                    "customer_paid_gmv": c.paid(e["ids"]), "share_of_creator_gmv": ratio(c.paid(e["ids"]), total)}
                   for k, e in acc.items()), key=lambda r: -r["orders"])
    kinds: dict[str, set[str]] = {}
    for r in aff:
        ch = channel_of(r["commission_rate"])
        if r["creator_username"] and ch.startswith(("Target", "Open")):
            kinds.setdefault(r["creator_username"], set()).add(ch)
    cr = await c.creator(c.p.start, c.p.end)
    gmv = order_kpis(c.window(c.p.start, c.p.end))["gmv"]
    return [{"id": "channels", "rows": chan},
            {"id": "both", "rows": [{"creators_in_both": sum(1 for v in kinds.values() if len(v) == 2)}]},
            {"id": "share", "rows": [{"creator_gmv_paid": cr["creator_gmv_paid"], "store_gmv": gmv,
                                      "share": ratio(cr["creator_gmv_paid"], gmv)}]}], []


async def _s08(c: _Ctx) -> SectionResult:
    api = daily_sales(c.window(c.p.start, c.p.end))
    an = {r["day"]: r for r in await c.rows("""select day, gmv, orders, buyers, impressions, page_views, visitors
        from sales.traffic_daily where account_id=:tt and source='ALL' and day between :d0 and :d1""")}
    src = {r["day"]: r for r in await c.rows("""select day,
          sum(gmv) filter (where source='VIDEO') gmv_video, sum(gmv) filter (where source='LIVE') gmv_live,
          sum(gmv) filter (where source='PRODUCT_CARD') gmv_product_card,
          sum(impressions) filter (where source='VIDEO') imp_video,
          sum(impressions) filter (where source='LIVE') imp_live,
          sum(impressions) filter (where source='PRODUCT_CARD') imp_product_card
        from sales.traffic_daily where account_id=:tt and day between :d0 and :d1 group by day""")}
    daily = []
    for day in sorted(set(api) | set(an)):
        r = {"day": day, **{k: v for k, v in api.get(day, {}).items() if k != "day"}}
        r.update({"analytics_" + k: v for k, v in an.get(day, {}).items() if k != "day"})
        r.update({k: v for k, v in src.get(day, {}).items() if k != "day"})
        daily.append(r)
    peak = sorted(daily, key=lambda r: r.get("orders") or 0, reverse=True)[:5]
    return [{"id": "daily", "rows": daily}, {"id": "weekly", "rows": weekly(daily)}, {"id": "peak", "rows": peak}], []


async def _origin(c: _Ctx) -> Row:
    async def load() -> Row:
        aff_ids = {r["external_order_id"] for r in await c.rows(
            "select distinct external_order_id from sales.affiliate_order where account_id=:tt")}
        ads_ids = {r["external_order_id"] for r in await c.rows(
            "select distinct external_order_id from sales.settlement_fee where concept='affiliate_ads_commission'")}
        settled = {r["external_order_id"] for r in await c.rows(
            "select distinct external_order_id from sales.settlement_fee")}
        cust = [o for o in c.window(c.p.start, c.p.end) if not o.is_sample]
        gm = lambda lst: round(sum(o.gmv for o in lst), 2)
        w_cre = [o for o in cust if o.id in aff_ids]
        w_ads = [o for o in cust if o.id in ads_ids]
        sellers = await c.sellers()
        top5 = sum(r["commission_base"] for r in sellers[:5])
        total = sum(r["commission_base"] for r in sellers) or None
        return {"store_orders": len(cust), "store_gmv": gm(cust),
                "orders_with_creator": len(w_cre), "gmv_with_creator": gm(w_cre),
                "share_orders_with_creator": ratio(len(w_cre), len(cust)),
                "orders_without_creator": len(cust) - len(w_cre),
                "gmv_without_creator": round(gm(cust) - gm(w_cre), 2),
                "orders_with_shop_ads_commission": len(w_ads), "gmv_with_shop_ads_commission": gm(w_ads),
                "orders_already_settled": sum(1 for o in cust if o.id in settled),
                "top5_creators_share_of_creator_gmv": ratio(top5, total),
                "top5_creators": ", ".join(r["creator_username"] or "" for r in sellers[:5])}
    return await c.memoize("origin", load)


async def _s09(c: _Ctx) -> SectionResult:
    by_content = await c.rows("""select source, sum(gmv) gmv, sum(impressions) impressions, sum(page_views) page_views
        from sales.traffic_daily where account_id=:tt and day between :d0 and :d1 group by 1 order by 2 desc""")
    return [{"id": "origin", "rows": [await _origin(c)]}, {"id": "by_content", "rows": by_content}], []


async def _s10(c: _Ctx) -> SectionResult:
    ad = await c.ad_spend(c.p.start, c.p.end)
    row = ad if ad.get("spend") else {
        "status": tr(c.lang, "PENDIENTE: la API de TikTok Ads no devuelve gasto de GMV Max para el anunciante conectado")}
    return [{"id": "spend", "rows": [row]}], []


async def _s12(c: _Ctx) -> SectionResult:
    p = c.p
    funnel = await c.rows("""select source, sum(impressions) impressions, sum(page_views) page_views,
          sum(visitors) visitors, sum(gmv) gmv, round(100.0*sum(page_views)/nullif(sum(impressions),0),2) ctr_pct
        from sales.traffic_daily where account_id=:tt and day between :d0 and :d1 group by 1 order by 2 desc""")
    s, ps = await c.store(p.start, p.end), await c.store(p.prev_start, p.prev_end)
    days, prev_days = c.days(p.start, p.end), c.days(p.prev_start, p.prev_end)
    vi = sum((r["impressions"] or 0) for r in funnel if r["source"] in ("VIDEO", "LIVE"))
    conv = {"impressions": s.get("impressions"), "page_views": s.get("page_views"), "visitors": s.get("visitors"),
            "orders": s.get("orders"), "buyers": s.get("buyers"),
            "impressions_per_day": ratio(s.get("impressions"), days, 0),
            "prev_impressions_per_day": ratio(ps.get("impressions"), prev_days, 0),
            "impressions_per_day_change_x": ratio(ratio(s.get("impressions"), days),
                                                  ratio(ps.get("impressions"), prev_days)),
            "creator_impressions_share": ratio(vi, s.get("impressions")),
            "click_to_order_pct": ratio(100 * (s.get("orders") or 0), s.get("page_views"), 2),
            "prev_click_to_order_pct": ratio(100 * (ps.get("orders") or 0), ps.get("page_views"), 2),
            "visitor_conversion_pct": ratio(100 * (s.get("buyers") or 0), s.get("visitors"), 2)}
    # Cuentas orgánicas (una fila por cuenta conectada): foto del cierre, foto al inicio y lo publicado en el periodo.
    accounts = await c.rows("""with latest as (select distinct on (account_key) * from ops.tiktok_organic_account
              where snapshot_date <= :d1 order by account_key, snapshot_date desc),
          prior as (select distinct on (account_key) account_key, follower_count
              from ops.tiktok_organic_account where snapshot_date <= :d0 order by account_key, snapshot_date desc),
          tracked as (select account_key, min(snapshot_date) tracking_since, count(*) snapshots
              from ops.tiktok_organic_account group by 1)
        select a.account_key, a.username, a.display_name, a.snapshot_date last_snapshot,
          a.follower_count followers_end, p.follower_count followers_start,
          a.follower_count - p.follower_count follower_growth,
          round(100.0*(a.follower_count - p.follower_count)/nullif(p.follower_count,0),2) follower_growth_pct,
          a.likes_count likes_total, a.video_count videos_total, t.tracking_since, t.snapshots
        from latest a left join prior p on p.account_key = a.account_key
          left join tracked t on t.account_key = a.account_key
        order by a.follower_count desc nulls last""")
    posted = await c.rows("""select v.account_key, count(*) videos_posted, sum(m.views) views_to_date,
          sum(m.likes) likes, sum(m.comments) comments, sum(m.shares) shares,
          round(avg(m.views),0) avg_views
        from ops.tiktok_organic_video v left join lateral (select * from ops.tiktok_organic_video_metric mm
          where mm.video_id=v.video_id order by snapshot_date desc limit 1) m on true
        where v.created_at::date between :d0 and :d1 group by 1 order by 2 desc""")
    notes = []
    if not any(a["account_key"] == BRAND_ACCOUNT for a in accounts):
        notes.append(tr(
            c.lang,
            "PENDIENTE: la cuenta de marca @{account} aún no está conectada. Conéctala en TikTok "
            "orgánico → Conexión (inicia sesión en TikTok con esa cuenta) y aparecerá aquí.",
            account=BRAND_ACCOUNT,
        ))
    elif any(a["account_key"] == BRAND_ACCOUNT and a["followers_start"] is None for a in accounts):
        notes.append(tr(
            c.lang,
            "@{account}: se conectó dentro o después del periodo, así que no hay foto de seguidores "
            "al inicio; el crecimiento solo se calcula con las fotos desde la conexión.",
            account=BRAND_ACCOUNT,
        ))
    return [{"id": "funnel", "rows": [conv]}, {"id": "by_source", "rows": funnel},
            {"id": "organic_account", "rows": accounts}, {"id": "organic_videos", "rows": posted}], notes


async def _s13(c: _Ctx) -> SectionResult:
    smp = await c.samples(c.p.start, c.p.end)
    k = await c.sample_cost()
    cost = [
        {"line": "Product cost (COGS landed)", "amount": round(k["cogs"], 2),
         "per_sample": ratio(k["cogs"], k["n"], 2)},
        {"line": f"Shipping, real labels ({k['real']})", "amount": round(k["ship_real"], 2),
         "per_sample": k["avg_label"]},
        {"line": f"Shipping, estimated labels ({k['n_est']}) al promedio real", "amount": round(k["ship_est"], 2),
         "per_sample": k["avg_label"]},
        {"line": "TOTAL", "amount": round(k["total"], 2), "per_sample": ratio(k["total"], k["n"], 2)},
    ]
    sampled_ever = {r["creator_username"] for r in await c.rows("""select distinct creator_username
        from sales.sample_application where account_id=:tt and external_order_id in
          (select external_order_id from sales.sample_line where order_date <= :d1)""")}
    sellers = await c.sellers()
    sg = sum(r["commission_base"] for r in sellers if r["creator_username"] in sampled_ever)
    total_base = sum(r["commission_base"] for r in sellers) or None
    vids = await c.rows("""select username, count(*) videos from sales.video_performance
        where account_id=:tt and posted_at::date between :d0 and :d1 group by 1""")
    by_sku: dict[str, Row] = {}
    for r in smp:
        for sku in (r["skus"] or "").split(","):
            if sku and c.sku_ok(sku):
                e = by_sku.setdefault(sku, {"sku": sku, "samples": 0})
                e["samples"] += 1
    missing = sorted({r["skus"] for r in smp if not r["cogs"] and r["skus"]})
    kpis = {"free_samples_shipped": k["n"], "units": sum(r["units"] or 0 for r in smp),
            "creators_sampled_in_period": len({r["creator"] for r in smp if r["creator"]}),
            "videos_by_sampled_creators": sum(v["videos"] for v in vids if v["username"] in sampled_ever),
            "creator_gmv_from_sampled_creators": round(sg, 2), "share_of_creator_gmv": ratio(sg, total_base),
            "real_cost_per_sample": ratio(k["total"], k["n"], 2),
            "shipping_share_of_sample_cost": ratio(k["ship_real"] + k["ship_est"], k["total"]),
            "skus_without_cogs": ", ".join(missing) or "ninguno"}
    return [{"id": "kpis", "rows": [kpis]}, {"id": "cost", "rows": cost},
            {"id": "by_sku", "rows": sorted(by_sku.values(), key=lambda r: -r["samples"])},
            {"id": "detail", "rows": smp}], []


def _carrier(o: Order) -> str:
    return (o.carrier or "(sin carrier aún)").replace("�", "").replace("®", "")


async def _s14(c: _Ctx) -> SectionResult:
    labels = {r["external_order_id"]: r["amount"] for r in await c.rows(
        "select external_order_id, sum(amount) amount from sales.shipping_label_cost where source='redo' group by 1")}
    shp = {r["external_order_id"]: r for r in await c.rows("""select distinct on (external_order_id) external_order_id,
          extract(epoch from (delivered_at - collected_at))/86400 transit_days,
          extract(epoch from (delivered_at - ordered_at))/86400 o2d_days
        from sales.shipment where account_id=:tt and order_date between cast(:d0 as date) - 2 and cast(:d1 as date) + 2
        order by external_order_id, delivered_at desc nulls last""")}
    window = [o for o in c.window(c.p.start, c.p.end) if not o.void]

    def agg(keyf: Callable[[Order], Row], only: Callable[[Order], bool] | None = None) -> list[Row]:
        acc: dict[tuple, Row] = {}
        for o in window:
            if only and not only(o):
                continue
            k = tuple(keyf(o).items())
            e = acc.setdefault(k, {"orders": 0, "labels": [], "transit": [], "o2d": []})
            e["orders"] += 1
            if o.id in labels:
                e["labels"].append(labels[o.id])
            s = shp.get(o.id) or {}
            if s.get("transit_days") is not None:
                e["transit"].append(s["transit_days"])
            if s.get("o2d_days") is not None:
                e["o2d"].append(s["o2d_days"])
        out = []
        for k, e in sorted(acc.items(), key=lambda kv: -kv[1]["orders"]):
            t, lab = e["transit"], e["labels"]
            out.append({**dict(k), "orders": e["orders"], "with_redo_label": len(lab),
                        "avg_redo_label": round(statistics.mean(lab), 2) if lab else None,
                        "median_redo_label": round(statistics.median(lab), 2) if lab else None,
                        "delivered": len(t), "median_transit_days": round(statistics.median(t), 1) if t else None,
                        "median_order_to_delivery_days": round(statistics.median(e["o2d"]), 1) if e["o2d"] else None,
                        "pct_transit_le_3d": round(100 * sum(1 for v in t if v <= 3) / len(t), 1) if t else None})
        return out

    def hero(o: Order) -> bool:
        return not o.is_sample and len(o.items) == 1 and o.items[0].get("seller_sku") == HERO_SKU

    def family(o: Order) -> str:
        if o.is_sample:
            return "Muestra"
        fams = {fam_of(i.get("seller_sku"), i.get("product_name")) for i in o.items}
        return NAVIDAD if NAVIDAD in fams else VICTORIA

    redo = await c.rows("""select subtype, count(*) n, round(sum(amount),2) amount from ops.redo_charge
        where created_at::date between :d0 and :d1 group by rollup(1) order by 3 desc""")
    return [
        {"id": "hero_region", "rows": agg(lambda o: {"region": region_of(o.state)}, hero)},
        {"id": "hero_region_carrier",
         "rows": agg(lambda o: {"region": region_of(o.state), "carrier": _carrier(o)}, hero)},
        {"id": "by_carrier",
         "rows": agg(lambda o: {"carrier": _carrier(o), "kind": "muestra" if o.is_sample else "cliente"})},
        {"id": "by_family_carrier", "rows": agg(lambda o: {"family": family(o), "carrier": _carrier(o)})},
        {"id": "customers_region", "rows": agg(lambda o: {"region": region_of(o.state)}, lambda o: not o.is_sample)},
        {"id": "redo_charges", "rows": redo},
    ], []


# P&L por orden liquidada. Con filtro de producto solo cuentan las líneas elegidas (`sel`); los costos que
# TikTok cobra por orden completa (fees, comisiones, envío) se prorratean por la parte de la venta de esas
# líneas (`w`). Sin filtro, sel = todas las líneas y w = 1. `:ids` limita a las órdenes que pasan el filtro
# de canal. El family de cada SKU replica fam_of() (prefijo del SKU o "victoria" en el nombre).
SQL_FAMILY = """case when upper(p.sku) like 'XMAS%' then 'Navidad (XMAS)'
         when upper(p.sku) like any (array['TOR%','GDL%','SKL%','GAD%']) or p.name ilike '%victoria%'
           then 'Victoria Cast Iron'
         when p.sku is null then 'Sin SKU' else 'Otros' end"""

UNIT_ECONOMICS = f"""with lines as (
      select o.external_order_id, l.gross_sales, l.promo, l.platform_discount, {SQL_FAMILY} sku_family,
        l.units * coalesce((select h.amount from catalog.product_cost_history h where h.product_id=l.product_id
             and h.component_type_id=1 and h.valid_from<=o.order_date order by h.valid_from desc limit 1),0) cogs,
        ((cast(:fam as text) is null or {SQL_FAMILY} = :fam)
          and (cast(:skus as text[]) is null or p.sku = any(cast(:skus as text[]))
               or exists (select 1 from catalog.sku_alias a where a.product_id = l.product_id
                          and a.alias = any(cast(:skus as text[]))))) sel
      from sales.sales_order o join sales.order_line l on l.order_id=o.id
        left join catalog.product p on p.id=l.product_id
      where o.account_id=:tt and o.order_date between :d0 and :d1 and l.gross_sales>0
        and (cast(:ids as text[]) is null or o.external_order_id = any(cast(:ids as text[])))),
    o as (select external_order_id,
        case when bool_and(sku_family = 'Navidad (XMAS)') filter (where sel) then 'Navidad (XMAS)'
             when bool_or(sku_family = 'Navidad (XMAS)') filter (where sel) then 'Mixta'
             else 'Victoria Cast Iron' end family,
        sum(gross_sales-promo) filter (where sel) sales_after_seller,
        sum(gross_sales) filter (where sel) list_sales,
        sum(platform_discount) filter (where sel) platform_disc,
        sum(cogs) filter (where sel) cogs,
        coalesce(sum(gross_sales-promo) filter (where sel) / nullif(sum(gross_sales-promo),0), 1) w
      from lines group by 1 having bool_or(sel)),
    f as (select external_order_id,
        -sum(amount) filter (where concept in ('referral_fee','other_fees','smart_promotion_fee','smart_promotion_campaign_fee')) tiktok_fees,
        -sum(amount) filter (where concept='referral_fee') referral_fee,
        -sum(amount) filter (where concept in ('other_fees','smart_promotion_fee','smart_promotion_campaign_fee')) other_fees,
        -sum(amount) filter (where concept='affiliate_commission') aff_comm,
        -sum(amount) filter (where concept='affiliate_ads_commission') aff_ads_comm,
        -sum(amount) filter (where concept='shipping') tts_shipping,
        sum(amount) filter (where concept='refunds') refunds
      from sales.settlement_fee group by 1),
    lab as (select external_order_id, sum(amount) amount from sales.shipping_label_cost where source='redo' group by 1),
    x as (select o.family, o.list_sales, o.sales_after_seller, o.platform_disc, o.cogs, f.refunds,
        o.w*coalesce(f.tiktok_fees,0) tiktok_fees, o.w*coalesce(f.referral_fee,0) referral_fee,
        o.w*coalesce(f.other_fees,0) other_fees,
        o.w*(coalesce(f.aff_comm,0)+coalesce(f.aff_ads_comm,0)) commissions,
        o.w*coalesce(lab.amount, f.tts_shipping, 0) shipping, lab.amount redo_label, f.tts_shipping
      from o join f using (external_order_id) left join lab using (external_order_id)
      where coalesce(lab.amount, f.tts_shipping) is not null)
    select family, count(*) settled_orders,
      round(avg(list_sales),2) list_price, round(avg(sales_after_seller),2) sales_after_seller_discount,
      round(avg(sales_after_seller - platform_disc),2) customer_paid,
      round(avg(platform_disc),2) tiktok_funded_discount,
      round(avg(tiktok_fees),2) tiktok_fees, round(avg(referral_fee),2) referral_fee,
      round(avg(other_fees),2) smart_promo_and_other_fees,
      round(avg(commissions),2) affiliate_commissions, round(avg(shipping),2) shipping,
      count(redo_label) orders_with_redo_label, count(tts_shipping) orders_with_tiktok_shipping,
      round(avg(cogs),2) cogs,
      round(avg(sales_after_seller - tiktok_fees - commissions - shipping - cogs),2) contribution_before_ads,
      round(100*sum(tiktok_fees)/nullif(sum(sales_after_seller),0),1) fees_pct,
      round(100*sum(commissions)/nullif(sum(sales_after_seller),0),1) commissions_pct,
      round(100*sum(shipping)/nullif(sum(sales_after_seller),0),1) shipping_pct,
      round(100*sum(cogs)/nullif(sum(sales_after_seller),0),1) cogs_pct,
      round(100*sum(sales_after_seller - tiktok_fees - commissions - shipping - cogs)
            /nullif(sum(sales_after_seller),0),1) contribution_pct,
      count(*) filter (where refunds < 0) orders_with_refund
    from x group by rollup(family) order by 2 desc"""


async def _s15(c: _Ctx) -> SectionResult:
    ids = sorted({o.id for o in c.window(c.p.start, c.p.end)}) if c.channels is not None else None
    pnl = await c.rows(UNIT_ECONOMICS, fam=c.fam, skus=sorted(c.skus) if c.skus else None, ids=ids)
    have_cost = {r["sku"] for r in await c.rows("""select distinct p.sku from catalog.product p
        join catalog.product_cost_history h on h.product_id=p.id and h.component_type_id=1""")}
    window = [o for o in c.window(c.p.start, c.p.end) if not o.is_sample and not o.void]
    nocogs: dict[str, Row] = {}
    for o in window:
        for i in o.items:
            if i.get("seller_sku") not in have_cost:
                e = nocogs.setdefault(i.get("seller_sku") or "(sin sku)", {
                    "sku": i.get("seller_sku"), "product": i.get("product_name"), "units": 0, "gmv": 0.0})
                e["units"] += 1
                e["gmv"] += item_paid(i)
    nocogs_rows = sorted(({**e, "gmv": round(e["gmv"], 2)} for e in nocogs.values()), key=lambda r: -r["gmv"])
    settled_ids = {r["external_order_id"] for r in await c.rows("""select distinct o.external_order_id
        from sales.sales_order o where o.account_id=:tt and o.order_date between cast(:d0 as date) - 2 and cast(:d1 as date) + 2
          and o.external_order_id in (select external_order_id from sales.settlement_fee)""")}
    label_ids = {r["external_order_id"] for r in await c.rows(
        "select distinct external_order_id from sales.shipping_label_cost where source='redo'")}
    coverage = {"paid_orders": len(window), "with_settlement": sum(1 for o in window if o.id in settled_ids),
                "with_redo_label": sum(1 for o in window if o.id in label_ids),
                "shipped_by_amazon_mcf": sum(1 for o in window if "MCF" in (o.carrier or ""))}
    rates: dict[str, set[str]] = {}
    for r in await c.affiliates(c.p.start, c.p.end):
        rate = r["commission_rate"]
        key = f"{float(rate):.2%}" if rate is not None else "(sin tasa: Shop Ads / no elegible)"
        rates.setdefault(key, set()).add(r["external_order_id"])
    rate_rows = sorted(({"rate": k, "orders": len(v)} for k, v in rates.items()), key=lambda r: -r["orders"])
    rate_rows.append({"rate": "(sin creador)", "orders": (await _origin(c))["orders_without_creator"]})
    referral = await c.rows("""with o as (select distinct external_order_id from sales.sales_order
          where account_id=:tt and order_date between :d0 and :d1),
        g as (select external_order_id, sum(amount) gross from sales.settlement_fee
          where concept='gross_sales' group by 1),
        r as (select external_order_id, -sum(amount) ref from sales.settlement_fee
          where concept='referral_fee' group by 1)
        select round(100*ref/nullif(gross,0)) referral_pct_of_gross, count(*) orders
        from o join g using (external_order_id) join r using (external_order_id) where gross>0
        group by 1 order by 2 desc""")
    return [{"id": "pnl", "rows": pnl}, {"id": "coverage", "rows": [coverage]},
            {"id": "no_cogs", "rows": nocogs_rows or [{"sku": "ninguno"}]},
            {"id": "rates", "rows": rate_rows}, {"id": "referral", "rows": referral}], []


async def _s16(c: _Ctx) -> SectionResult:
    k = await c.sample_cost()
    ad = await c.ad_spend(c.p.start, c.p.end)
    comm = await c.one("""select -sum(amount) filter (where concept='affiliate_commission') aff,
          -sum(amount) filter (where concept='affiliate_ads_commission') ads
        from sales.settlement_fee where external_order_id in
          (select external_order_id from sales.sales_order where account_id=:tt and order_date between :d0 and :d1)""")
    cr = await c.creator(c.p.start, c.p.end)
    pend = "PENDIENTE"
    lines = [
        {"Spend line": "GMV Max ads", "Amount": ad.get("spend"), "Fuente": f"{pend}: TikTok Ads Manager"},
        {"Spend line": "Product samples (COGS + envío)", "Amount": round(k["total"], 2),
         "Fuente": "S13 (real + estimado)"},
        {"Spend line": "Tools and software", "Amount": None, "Fuente": f"{pend}: facturas"},
        {"Spend line": "Flat fee / pagos fijos a creadores", "Amount": None, "Fuente": f"{pend}: contabilidad"},
        {"Spend line": "Event co-funding", "Amount": None, "Fuente": pend},
        {"Spend line": "Live and creative", "Amount": None, "Fuente": pend},
        {"Spend line": "Affiliate commissions (ya liquidadas, nivel tienda)",
         "Amount": round((comm.get("aff") or 0) + (comm.get("ads") or 0), 2), "Fuente": "Liquidaciones TikTok"},
        {"Spend line": "Affiliate commissions (estimado total del periodo)", "Amount": cr["commission_est"],
         "Fuente": "Órdenes de afiliado (incluye no liquidadas)"},
    ]
    days = c.days(c.p.start, c.p.end)
    gmv = order_kpis(c.window(c.p.start, c.p.end))["gmv"]
    prev = await c.samples(c.p.prev_start, c.p.prev_end)
    eff = {"store_gmv": gmv, "samples_cost": round(k["total"], 2), "store_gmv_per_day": ratio(gmv, days, 2),
           "samples_cost_per_day": ratio(k["total"], days, 2), "prev_samples_shipped": len(prev)}
    return [{"id": "lines", "rows": lines}, {"id": "efficiency", "rows": [eff]}], []


async def _s17(c: _Ctx) -> SectionResult:
    analytics = await c.rows("""select date_trunc('month', day)::date as month, sum(gmv) analytics_gmv,
          sum(orders) analytics_orders, sum(impressions) impressions
        from sales.traffic_daily where account_id=:tt and source='ALL' and day <= :d1 group by 1""")
    smp = await c.rows("""select date_trunc('month', order_date)::date as month,
          count(distinct external_order_id) samples
        from sales.sample_line where account_id=:tt and order_date <= :d1 group by 1""")
    vids = await c.rows("""select date_trunc('month', posted_at)::date as month, count(*) videos
        from sales.video_performance where account_id=:tt and posted_at::date <= :d1 group by 1""")
    comm = await c.rows("""select date_trunc('month', fee_date)::date as month, -sum(amount) commissions_settled
        from sales.settlement_fee where concept in ('affiliate_commission','affiliate_ads_commission')
          and fee_date <= :d1 group by 1""")
    snap: dict[str, Row] = {}
    for o in c.orders.values():  # solo meses cargados (ventanas del reporte)
        if o.is_sample:
            continue
        e = snap.setdefault(o.day[:7] + "-01", {"gmv": 0.0, "orders": 0})
        e["gmv"] += o.gmv
        e["orders"] += 1
    by: dict[str, Row] = {}
    for lst in (analytics, smp, vids, comm):
        for r in lst:
            by.setdefault(r["month"], {"month": r["month"]}).update({k: v for k, v in r.items() if k != "month"})
    for m, e in snap.items():
        by.setdefault(m, {"month": m}).update({"gmv": round(e["gmv"], 2), "orders": e["orders"]})
    out, acc = [], {"analytics_gmv": 0.0, "samples": 0, "videos": 0, "commissions_settled": 0.0}
    for m in sorted(by):
        r = by[m]
        for k in list(acc):
            acc[k] = acc[k] + (r.get(k) or 0)
            r["cum_" + k] = round(acc[k], 2)
        out.append(r)
    return [{"id": "cumulative", "rows": out}], [
        ("gmv / orders = órdenes completas (solo meses de las ventanas del reporte); analytics_gmv = Analytics "
        "oficial (nivel tienda, todos los meses).")]


async def _s20(c: _Ctx) -> SectionResult:
    pays = await c.rows("""select created_at::date created, paid_at::date paid, status, amount, settlement_amount,
          reserve_amount, round(cast(extract(epoch from (paid_at - created_at))/86400 as numeric),1) days_to_bank
        from ops.tiktok_shop_payment
        where created_at::date between :d0 and :d1 or paid_at::date between :d0 and :d1 order by created_at""")
    stl = await c.rows("""select statement_date, period_start, period_end, payout_date, gross_amount, fees_amount,
          shipping_amount, net_payout, status
        from sales.settlement where account_id=:tt and statement_date between :d0 and :d1 order by statement_date""")
    ret = await c.rows("""select kind, case_type, status, count(*) cases, round(sum(refund_total),2) refund_total
        from sales.return_case where account_id=:tt and case_date::date between :d0 and :d1
        group by rollup(1,2,3) order by 1 nulls first, 2 nulls first, 3 nulls first""")
    reasons = await c.rows("""select reason, count(*) cases, round(sum(refund_total),2) refund_total
        from sales.return_case where account_id=:tt and case_date::date between :d0 and :d1
        group by 1 order by 2 desc limit 15""")
    promos = await c.rows("""select title, activity_type, status, begin_at::date begin_date, end_at::date end_date,
          product_count, discount::text discount
        from ops.tiktok_shop_promotion where begin_at::date <= :d1 and end_at::date >= :d0 order by begin_at""")
    coupons = await c.rows("""select title, status, discount_type, discount_percent, discount_amount, min_spend,
          claim_start::date claim_start, claim_end::date claim_end, claimed_count, redeemed_count
        from ops.tiktok_shop_coupon
        where coalesce(claim_start::date, :d0) <= :d1 and coalesce(claim_end::date, :d1) >= :d0""")
    cs = await c.rows("""select day, new_conversations, buyer_messages, responded_conversations,
          avg_response_seconds, median_response_seconds, pending_at_close, official_response_percentage,
          official_response_seconds, official_satisfaction_percentage
        from ops.tiktok_cs_daily where day between :d0 and :d1 order by day""")
    return [{"id": "payouts", "rows": pays}, {"id": "statements", "rows": stl}, {"id": "returns", "rows": ret},
            {"id": "reasons", "rows": reasons}, {"id": "promotions", "rows": promos},
            {"id": "coupons", "rows": coupons}, {"id": "service", "rows": cs}], []


BUILDERS: dict[str, Callable[[_Ctx], Awaitable[SectionResult]]] = {
    "S02": _s02, "MIX": _mix, "S03": _s03, "S04": _s04, "S05": _s05, "S06": _s06, "S08": _s08, "S09": _s09,
    "S10-S11": _s10, "S12": _s12, "S13": _s13, "S14": _s14, "S15": _s15, "S16": _s16, "S17-S18": _s17,
    "S20-S21": _s20,
}


# --------------------------------------------------------------------------------------- armado
async def _tiktok_account(session: AsyncSession) -> int | None:
    return await session.scalar(
        select(Account.id).where(Account.channel_code == "tiktok_shop").order_by(Account.id).limit(1))


def _snapshot_row(snap: OrderSnapshot) -> Row:
    return {col: getattr(snap, col) for col in (
        "external_order_id", "order_date", "status", "is_sample", "ship_state", "carrier", "sub_total",
        "list_value", "seller_discount", "platform_discount", "shipping_fee", "tax", "total_amount", "items")}


async def _order_channels(c: _Ctx, lo: date, hi: date) -> dict[str, set[str]]:
    """Orden -> canales de sus afiliados. Las fechas de afiliados van en UTC: se amplía la ventana 2 días."""
    stmt = select(AffiliateOrder.external_order_id, AffiliateOrder.commission_rate).where(
        AffiliateOrder.account_id == c.tt,
        AffiliateOrder.order_date >= lo - timedelta(days=2), AffiliateOrder.order_date <= hi + timedelta(days=2))
    out: dict[str, set[str]] = {}
    for oid, rate in await c.session.execute(stmt):
        out.setdefault(oid, set()).add(channel_key(rate))
    return out


async def _load_orders(c: _Ctx) -> None:
    """Carga las órdenes de ambas ventanas aplicando los filtros de producto, canal y canceladas."""
    lo, hi = min(c.p.start, c.p.prev_start), max(c.p.end, c.p.prev_end)
    keep = item_filter(c.fam, c.skus)
    channels = c.channels
    by_order = await _order_channels(c, lo, hi) if channels is not None else {}
    stmt = select(OrderSnapshot).where(
        OrderSnapshot.account_id == c.tt, OrderSnapshot.order_date >= lo, OrderSnapshot.order_date <= hi)
    for snap in await c.session.scalars(stmt):
        o = view_order(_snapshot_row(snap), keep)
        if o is None or (not c.p.include_cancelled and o.void):
            continue
        if channels is not None and not (by_order.get(o.id) or {"none"}) & channels:
            continue
        c.orders[o.id] = o


async def _sku_aliases(session: AsyncSession) -> list[tuple[str, str]]:
    stmt = select(SkuAlias.alias, Product.sku).join(Product, Product.id == SkuAlias.product_id)
    return [(a, m) for a, m in await session.execute(stmt)]


async def sku_options(session: AsyncSession, start: date, end: date) -> list[Row]:
    """SKU vendidos en la ventana (órdenes de clientes), para el selector del filtro de SKU."""
    tt = await _tiktok_account(session)
    if tt is None:
        return []
    stmt = select(OrderSnapshot).where(OrderSnapshot.account_id == tt, OrderSnapshot.order_date >= start,
                                       OrderSnapshot.order_date <= end, OrderSnapshot.is_sample.is_(False))
    acc: dict[str, Row] = {}
    for snap in await session.scalars(stmt):
        for i in snap.items or []:
            sku = i.get("seller_sku")
            if not sku:
                continue
            e = acc.setdefault(sku, {"sku": sku, "product": i.get("product_name"),
                                     "family": fam_of(sku, i.get("product_name")), "orders": set(),
                                     "units": 0, "gmv": 0.0})
            e["orders"].add(snap.external_order_id)
            e["units"] += 1
            e["gmv"] += item_paid(i)
    rows = [{**e, "orders": len(e["orders"]), "gmv": round(e["gmv"], 2)} for e in acc.values()]
    return sorted(rows, key=lambda r: -r["gmv"])


async def _safe_rows(c: _Ctx, sql: str) -> list[Row]:
    try:
        return await c.rows(sql)
    except Exception:  # noqa: BLE001 - metadatos opcionales
        await c.session.rollback()
        return []


async def _meta(c: _Ctx) -> Row:
    meta: Row = {"freshness": await _safe_rows(c, """select job_type, max(finished_at) last_success
        from ops.sync_run where status in ('success','partial') group by 1 order by 1""")}
    for sql in ("select max(day) last_analytics_day from sales.traffic_daily where account_id=:tt",
                ("select max(order_date) last_order_day, min(order_date) first_order_day, count(*) snapshot_orders "
                "from sales.order_snapshot where account_id=:tt"),
                "select max(fee_date) last_settlement_fee from sales.settlement_fee"):
        rows = await _safe_rows(c, sql)
        if rows:
            meta.update(rows[0])
    return meta


async def build_report(session: AsyncSession, p: ReportParams, lang: Lang = DEFAULT_LANG) -> dict[str, Any]:
    """Arma el reporte: {meta, sections: [{id, sheet, title, label, notes, tables: [{id, name, rows}]}]}.

    `lang` solo cambia los textos que se arman al vuelo (filtros, notas con datos, errores): los títulos, hojas y
    notas fijas siguen en español y se traducen al exportar (ver `app.tiktok_report_export`).
    """
    c = _Ctx(session=session, p=p, tt=await _tiktok_account(session), lang=lang)
    if c.tt is not None:
        c.names = {r["sku"]: r["name"] for r in await _safe_rows(c, "select sku, name from catalog.product")}
        c.skus = expand_skus(p.skus, await _sku_aliases(session)) if p.skus else None
        await _load_orders(c)
    product_labels = p.product_filter_labels(lang)
    channel_labels = p.channel_filter_labels(lang)
    sections_out: list[Row] = []
    for sdef in SECTIONS:
        if p.sections is not None and sdef.id not in p.sections:
            continue
        notes = list(sdef.notes)
        for note in (scope_note("producto", sdef.product_scope, product_labels, lang),
                     scope_note("canal", sdef.channel_scope, channel_labels, lang)):
            if note:
                notes.append(note)
        tables: list[Row] = []
        if c.tt is None:
            notes.append(tr(lang, "No hay cuenta de TikTok Shop en la base."))
        else:
            try:
                built, extra = await BUILDERS[sdef.id](c)
                names = {t.id: t.name for t in sdef.tables}
                tables = [{"id": f"{sdef.id}.{t['id']}", "name": names.get(t["id"], t["id"]), "rows": t["rows"]}
                          for t in built if p.tables is None or f"{sdef.id}.{t['id']}" in p.tables]
                notes.extend(extra)
            except Exception as exc:
                log.exception("reporte mensual TikTok: falló la sección %s", sdef.id)
                await session.rollback()
                notes.append(tr(
                    lang,
                    "ERROR al armar esta sección ({error}); el resto del reporte sí se armó.",
                    error=type(exc).__name__,
                ))
        sections_out.append({"id": sdef.id, "sheet": sdef.sheet, "title": sdef.title, "label": sdef.label,
                             "notes": notes, "tables": tables})
    meta: Row = {"window": [p.start.isoformat(), p.end.isoformat()],
                 "previous_window": [p.prev_start.isoformat(), p.prev_end.isoformat()],
                 "family": p.family_label, "include_cancelled": p.include_cancelled,
                 "skus": sorted(p.skus) if p.skus else None,
                 "channels": sorted(p.channels) if p.channel_filtered and p.channels is not None else None,
                 "filters": p.filter_labels(lang),
                 "generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "orders_loaded": len(c.orders)}
    if c.tt is not None:
        meta.update(await _meta(c))
    return {"meta": meta, "sections": sections_out}
