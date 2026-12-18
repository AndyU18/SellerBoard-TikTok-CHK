"""Excel ampliado de TikTok Shop: todo lo que la base guarda y el reporte mensual NO muestra (solo lectura).

Uso (desde backend/):  .venv/Scripts/python.exe scripts/tiktok_extended_workbook.py [carpeta_de_salida]

Complementa TikTok_Shop_Datos_<año>.xlsx (reporte mensual) con hojas de: liquidaciones y tarifas, pagos y retiros,
catálogo y calidad de listings, tráfico/conversión por producto y SKU, cupones y promociones, paquetes y entregas,
videos orgánicos y cuentas, atención al cliente, creadores del mercado, colaboraciones, afiliados, muestras,
rendimiento de videos y devoluciones/cancelaciones por motivo.
No escribe en la base ni exporta datos personales de compradores, avatares ni cuentas bancarias.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "Presentaciones" / "Datos"
TT = "(select id from sales.account where channel_code = 'tiktok_shop')"

# (hoja, qué contiene, SQL). Los encabezados son los alias de las columnas.
SHEETS: list[tuple[str, str, str]] = [
    (
        "Liquidaciones",
        "Cada liquidación (statement) de TikTok: bruto, tarifas, envío, ajustes y pago neto.",
        f"""select external_id as "Liquidación", period_start as "Desde", period_end as "Hasta", payout_date as "Fecha de pago",
        statement_date as "Fecha statement", status as "Estado", gross_amount as "Bruto", fees_amount as "Tarifas",
        shipping_amount as "Envío", adjustment_amount as "Ajustes", net_payout as "Pago neto", currency as "Moneda"
        from sales.settlement where account_id in {TT} order by period_start desc""",
    ),
    (
        "Tarifas por concepto",
        "Suma de tarifas, comisiones y ajustes de TikTok por concepto y mes (de las líneas de liquidación).",
        f"""select to_char(fee_date, 'YYYY-MM') as "Mes", kind as "Tipo", concept as "Concepto", count(*) as "Movimientos",
        round(sum(amount)::numeric, 2) as "Monto", count(distinct external_order_id) as "Órdenes"
        from sales.settlement_fee where account_id in {TT} group by 1, 2, 3 order by 1 desc, abs(sum(amount)) desc""",
    ),
    (
        "Tarifas por mes",
        "Pivote de tarifas por mes: tipo de movimiento contra monto.",
        f"""select to_char(fee_date, 'YYYY-MM') as "Mes", kind as "Tipo", round(sum(amount)::numeric, 2) as "Monto",
        count(*) as "Movimientos" from sales.settlement_fee where account_id in {TT} group by 1, 2 order by 1 desc, 2""",
    ),
    (
        "Pagos",
        "Pagos de TikTok a la cuenta bancaria (sin datos bancarios).",
        """select payment_id as "Pago", status as "Estado", currency as "Moneda", amount as "Monto", settlement_amount as "Liquidado",
        reserve_amount as "Reserva", exchange_rate as "Tipo de cambio", created_at as "Creado", paid_at as "Pagado"
        from ops.tiktok_shop_payment order by created_at desc""",
    ),
    (
        "Retiros",
        "Retiros solicitados desde TikTok Shop.",
        """select withdrawal_id as "Retiro", type as "Tipo", status as "Estado", currency as "Moneda", amount as "Monto",
        created_at as "Creado" from ops.tiktok_shop_withdrawal order by created_at desc""",
    ),
    (
        "Catálogo",
        "Productos publicados: estado, auditoría, calidad del listing, precio y SKUs.",
        """select product_id as "ID producto", title as "Título", status as "Estado", audit_status as "Auditoría",
        audit_reasons::text as "Motivos de auditoría", listing_quality_tier as "Calidad del listing",
        is_not_for_sale as "No a la venta", brand_name as "Marca", sku_count as "SKUs", image_count as "Imágenes",
        min_price as "Precio mín", max_price as "Precio máx", currency as "Moneda", created_at as "Creado", updated_at as "Actualizado"
        from ops.tiktok_shop_product order by title""",
    ),
    (
        "Tráfico por producto",
        "Impresiones, visitas, CTR, conversión y GMV por canal (video, live, tarjeta) por producto y ventana.",
        """select p.title as "Producto", f.product_id as "ID producto", f.snapshot_date as "Corte", f.window_start as "Desde",
        f.window_end as "Hasta", f.impressions as "Impresiones", f.page_views as "Visitas a página", f.page_visitors as "Visitantes",
        f.click_through_rate as "CTR", f.conversion_rate as "Conversión", f.orders as "Órdenes", f.units_sold as "Unidades",
        f.gmv as "GMV", f.gmv_video as "GMV video", f.gmv_live as "GMV live", f.gmv_product_card as "GMV tarjeta"
        from ops.tiktok_shop_product_performance f left join ops.tiktok_shop_product p on p.product_id = f.product_id
        order by f.snapshot_date desc, f.gmv desc nulls last""",
    ),
    (
        "Rendimiento por SKU",
        "GMV, órdenes y unidades por SKU y ventana.",
        """select coalesce(s.seller_sku, f.sku_id) as "SKU", p.title as "Producto", f.snapshot_date as "Corte", f.window_start as "Desde",
        f.window_end as "Hasta", f.orders as "Órdenes", f.units_sold as "Unidades", f.gmv as "GMV"
        from ops.tiktok_shop_sku_performance f
        left join ops.tiktok_shop_product_sku s on s.sku_id = f.sku_id
        left join ops.tiktok_shop_product p on p.product_id = f.product_id
        order by f.snapshot_date desc, f.gmv desc nulls last""",
    ),
    (
        "Cupones",
        "Cupones de la tienda: alcance, descuento, límites, reclamados y canjeados.",
        """select coupon_id as "Cupón", title as "Título", status as "Estado", display_type as "Tipo", promo_code as "Código",
        product_scope as "Alcance", target_segment as "Segmento", discount_type as "Tipo de descuento",
        discount_percent as "% descuento", discount_amount as "Monto descuento", max_discount as "Tope", min_spend as "Gasto mínimo",
        redemption_limit as "Límite total", per_buyer_limit as "Límite por comprador", claimed_count as "Reclamados",
        redeemed_count as "Canjeados", claim_start as "Reclamo desde", claim_end as "Reclamo hasta",
        redeem_start as "Canje desde", redeem_end as "Canje hasta", creation_source as "Origen"
        from ops.tiktok_shop_coupon order by created_at desc""",
    ),
    (
        "Promociones",
        "Campañas y ofertas relámpago de la tienda con fechas y productos incluidos.",
        """select activity_id as "Promoción", title as "Título", activity_type as "Tipo", product_level as "Nivel", status as "Estado",
        duration_type as "Duración", begin_at as "Inicio", end_at as "Fin", product_count as "Productos", discount::text as "Descuento"
        from ops.tiktok_shop_promotion order by begin_at desc""",
    ),
    (
        "Productos en promoción",
        "Qué productos entraron en cada promoción.",
        """select pr.title as "Promoción", pr.activity_type as "Tipo", pr.begin_at as "Inicio", pr.end_at as "Fin",
        pp.product_id as "ID producto", p.title as "Producto"
        from ops.tiktok_shop_promotion_product pp
        join ops.tiktok_shop_promotion pr on pr.activity_id = pp.activity_id
        left join ops.tiktok_shop_product p on p.product_id = pp.product_id order by pr.begin_at desc, p.title""",
    ),
    (
        "Entregas por mes",
        "Paquetes por mes y estado, con días promedio de envío a entrega.",
        """select to_char(created_at, 'YYYY-MM') as "Mes", status as "Estado", count(*) as "Paquetes", sum(unit_count) as "Unidades",
        round(avg(extract(epoch from (delivered_at - created_at)) / 86400)::numeric, 1) as "Días a entrega (prom.)",
        round(max(extract(epoch from (delivered_at - created_at)) / 86400)::numeric, 1) as "Días a entrega (máx.)"
        from ops.tiktok_shop_package group by 1, 2 order by 1 desc, 3 desc""",
    ),
    (
        "Paquetes",
        "Detalle de cada paquete: estado, órdenes, unidades y último evento.",
        """select package_id as "Paquete", status as "Estado", order_count as "Órdenes", unit_count as "Unidades", created_at as "Creado",
        delivered_at as "Entregado", last_event as "Último evento", last_event_at as "Fecha último evento"
        from ops.tiktok_shop_package order by created_at desc""",
    ),
    (
        "Videos orgánicos",
        "Videos publicados con vistas, likes, comentarios y compartidos (última medición) y su cuenta.",
        """with last as (select distinct on (video_id) video_id, snapshot_date, views, likes, comments, shares
        from ops.tiktok_organic_video_metric order by video_id, snapshot_date desc)
        select v.account_key as "Cuenta", v.video_id as "ID video", v.title as "Título", v.created_at as "Publicado",
        v.duration_seconds as "Duración (s)", l.snapshot_date as "Medición", l.views as "Vistas", l.likes as "Likes",
        l.comments as "Comentarios", l.shares as "Compartidos",
        round(((l.likes + l.comments + l.shares)::numeric / nullif(l.views, 0)) * 100, 2) as "Interacción %", v.share_url as "Enlace"
        from ops.tiktok_organic_video v left join last l on l.video_id = v.video_id order by l.views desc nulls last""",
    ),
    (
        "Cuentas orgánicas",
        "Evolución diaria de seguidores, likes y videos de cada cuenta orgánica.",
        """select account_key as "Cuenta", username as "Usuario", snapshot_date as "Fecha", follower_count as "Seguidores",
        following_count as "Siguiendo", likes_count as "Likes", video_count as "Videos", is_verified as "Verificada"
        from ops.tiktok_organic_account order by account_key, snapshot_date desc""",
    ),
    (
        "Atención al cliente",
        "Mensajería diaria: conversaciones, mensajes, tiempos de respuesta, satisfacción y GMV guiado.",
        """select day as "Día", new_conversations as "Conversaciones nuevas", buyer_messages as "Mensajes del comprador",
        seller_messages as "Mensajes del vendedor", responded_conversations as "Respondidas",
        avg_response_seconds as "Respuesta prom. (s)", median_response_seconds as "Respuesta mediana (s)",
        pending_at_close as "Pendientes al cierre", official_sessions as "Sesiones oficiales",
        official_response_percentage as "% respuesta oficial", official_satisfaction_percentage as "% satisfacción",
        official_conversion_percentage as "% conversión", official_guided_gmv as "GMV guiado"
        from ops.tiktok_cs_daily order by day desc""",
    ),
    (
        "Creadores mercado",
        "Creadores del marketplace de afiliados que seguimos: audiencia, GMV, GPM, comisión y calificación.",
        """select username as "Usuario", nickname as "Nombre", region as "Región", follower_count as "Seguidores",
        creator_level as "Nivel", gmv_range as "Rango GMV", units_sold_range as "Rango unidades", gmv_amount as "GMV",
        video_gmv_amount as "GMV video", avg_video_views as "Vistas prom. video", avg_live_viewers as "Espectadores prom. live",
        engagement_rate as "Engagement", live_engagement_rate as "Engagement live", gpm_amount as "GPM",
        avg_gmv_per_buyer as "GMV por comprador", avg_commission_rate as "Comisión prom.", rating as "Calificación",
        promoted_product_num as "Productos promovidos", brand_collaboration_count as "Marcas colaboradas",
        units_sold_total as "Unidades vendidas", first_seen_at as "Visto por 1ª vez", last_seen_at as "Visto por última vez",
        active as "Activo" from ops.tiktok_market_creator order by gmv_amount desc nulls last""",
    ),
    (
        "Colaboración abierta",
        "Productos en colaboración abierta: comisión, vigencia, creadores y vitrinas.",
        """select product_title as "Producto", status as "Estado", product_status as "Estado producto", commission_rate as "Comisión",
        commission_start as "Comisión desde", commission_end as "Comisión hasta", price_min as "Precio mín", price_max as "Precio máx",
        inventory as "Inventario", creator_count as "Creadores", showcase_creator_count as "Con vitrina", active as "Activa"
        from ops.tiktok_open_collaboration order by creator_count desc nulls last""",
    ),
    (
        "Colaboración dirigida",
        "Campañas target: invitados, creadores, muestras gratis y vigencia.",
        """select name as "Campaña", kind as "Tipo", status as "Estado", product_count as "Productos", invited_count as "Invitados",
        creator_count as "Creadores", showcase_creator_count as "Con vitrina", has_free_sample as "Muestra gratis",
        sample_approval_exempt as "Sin aprobar muestra", start_time as "Inicio", end_time as "Fin", active as "Activa"
        from ops.tiktok_target_collaboration order by start_time desc nulls last""",
    ),
    (
        "Afiliados por creador",
        "Comisiones y ventas por creador (afiliados): unidades, base, comisión y tasa.",
        f"""select creator_username as "Creador", count(distinct external_order_id) as "Órdenes", sum(units) as "Unidades",
        round(sum(commission_base)::numeric, 2) as "Base comisionable", round(sum(commission)::numeric, 2) as "Comisión",
        round(avg(commission_rate)::numeric, 3) as "Tasa prom.", min(order_date) as "Primera orden", max(order_date) as "Última orden",
        count(distinct sku) as "SKUs distintos" from sales.affiliate_order where account_id in {TT}
        group by 1 order by sum(commission_base) desc nulls last""",
    ),
    (
        "Afiliados por mes",
        "Comisiones de afiliados por mes, tipo de contenido y estado de liquidación.",
        f"""select to_char(order_date, 'YYYY-MM') as "Mes", content_type as "Contenido", settlement_status as "Liquidación",
        count(distinct external_order_id) as "Órdenes", sum(units) as "Unidades", round(sum(commission_base)::numeric, 2) as "Base",
        round(sum(commission)::numeric, 2) as "Comisión" from sales.affiliate_order where account_id in {TT}
        group by 1, 2, 3 order by 1 desc, 6 desc nulls last""",
    ),
    (
        "Afiliados por SKU",
        "Qué SKUs venden los afiliados y cuánta comisión generan.",
        f"""select sku as "SKU", count(distinct external_order_id) as "Órdenes", sum(units) as "Unidades",
        round(sum(commission_base)::numeric, 2) as "Base", round(sum(commission)::numeric, 2) as "Comisión",
        count(distinct creator_username) as "Creadores" from sales.affiliate_order where account_id in {TT}
        group by 1 order by sum(commission_base) desc nulls last""",
    ),
    (
        "Muestras",
        "Solicitudes de muestra por creador: seguidores, GMV del creador, estado y comisión ofrecida.",
        f"""select creator_username as "Creador", follower_count as "Seguidores", creator_gmv as "GMV del creador", status as "Estado",
        product_title as "Producto", commission_rate as "Comisión", external_order_id as "Orden de la muestra"
        from sales.sample_application where account_id in {TT} order by creator_gmv desc nulls last""",
    ),
    (
        "Muestras por estado",
        "Resumen de solicitudes de muestra por estado.",
        f"""select status as "Estado", count(*) as "Solicitudes", count(distinct creator_username) as "Creadores",
        round(avg(follower_count)::numeric, 0) as "Seguidores prom.", round(avg(creator_gmv)::numeric, 2) as "GMV prom. del creador"
        from sales.sample_application where account_id in {TT} group by 1 order by 2 desc""",
    ),
    (
        "Rendimiento videos",
        "Videos de afiliados con vistas, CTR, GMV, órdenes y unidades.",
        f"""select username as "Creador", title as "Título", posted_at as "Publicado", views as "Vistas", click_through_rate as "CTR",
        orders as "Órdenes", units as "Unidades", gmv as "GMV", window_start as "Desde", window_end as "Hasta"
        from sales.video_performance where account_id in {TT} order by gmv desc nulls last""",
    ),
    (
        "Devoluciones motivos",
        "Devoluciones y cancelaciones por tipo, motivo, quién inicia y estado, con reembolso.",
        f"""select kind as "Clase", case_type as "Tipo", reason as "Motivo", initiated_by as "Inicia", status as "Estado",
        count(*) as "Casos", round(coalesce(sum(refund_total), 0)::numeric, 2) as "Reembolso",
        min(case_date) as "Primer caso", max(case_date) as "Último caso"
        from sales.return_case where account_id in {TT} group by 1, 2, 3, 4, 5 order by 6 desc""",
    ),
    (
        "Devoluciones por mes",
        "Casos de devolución y cancelación por mes y clase.",
        f"""select to_char(case_date, 'YYYY-MM') as "Mes", kind as "Clase", count(*) as "Casos",
        round(coalesce(sum(refund_total), 0)::numeric, 2) as "Reembolso" from sales.return_case where account_id in {TT}
        group by 1, 2 order by 1 desc, 2""",
    ),
    (
        "Órdenes por estado y mes",
        "Órdenes de TikTok por mes y estado: valor de lista, descuentos de vendedor y plataforma, envío, impuesto y ticket.",
        f"""select to_char(order_date, 'YYYY-MM') as "Mes", status as "Estado", is_sample as "Muestra", count(*) as "Órdenes",
        round(sum(list_value)::numeric, 2) as "Valor de lista", round(sum(seller_discount)::numeric, 2) as "Descuento vendedor",
        round(sum(platform_discount)::numeric, 2) as "Descuento plataforma", round(sum(shipping_fee)::numeric, 2) as "Envío",
        round(sum(tax)::numeric, 2) as "Impuesto", round(sum(total_amount)::numeric, 2) as "Total",
        round(avg(total_amount)::numeric, 2) as "Ticket prom."
        from sales.order_snapshot where account_id in {TT} group by 1, 2, 3 order by 1 desc, 4 desc""",
    ),
    (
        "Ventas por estado EE.UU.",
        "Órdenes y total por estado de destino (excluye muestras): dónde compran los clientes.",
        f"""select ship_state as "Estado destino", count(*) as "Órdenes", round(sum(total_amount)::numeric, 2) as "Total",
        round(avg(total_amount)::numeric, 2) as "Ticket prom.",
        round(100.0 * sum(total_amount) / sum(sum(total_amount)) over (), 2) as "% del total"
        from sales.order_snapshot where account_id in {TT} and not coalesce(is_sample, false)
        group by 1 order by sum(total_amount) desc nulls last""",
    ),
    (
        "Transportistas",
        "Órdenes y envío cobrado por transportista y mes.",
        f"""select to_char(order_date, 'YYYY-MM') as "Mes", carrier as "Transportista", count(*) as "Órdenes",
        round(sum(shipping_fee)::numeric, 2) as "Envío cobrado"
        from sales.order_snapshot where account_id in {TT} group by 1, 2 order by 1 desc, 3 desc""",
    ),
    (
        "Perfil creador",
        "Cuentas de creador conectadas: catálogo, vitrina y región (sin avatares).",
        """select snapshot_date as "Corte", username as "Usuario", user_type as "Tipo", seller_type as "Vendedor",
        register_region as "Región registro", selection_region as "Región selección", catalog_total as "Catálogo", showcase_total as "Vitrina"
        from ops.tiktok_creator_profile order by snapshot_date desc, username""",
    ),
]

HEADER_FILL = PatternFill("solid", fgColor="1F2937")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def clean(v: object) -> object:
    """Valores que openpyxl acepta: sin zona horaria, Decimal→float, JSON→texto."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime) and v.tzinfo is not None:
        return v.replace(tzinfo=None)
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def write_sheet(wb: openpyxl.Workbook, name: str, note: str, columns: list[str], rows: list[tuple]) -> None:
    ws = wb.create_sheet(name[:31])
    ws.append([note])
    ws["A1"].font = Font(italic=True, color="555555")
    ws.append(columns)
    for c in ws[2]:
        c.fill, c.font = HEADER_FILL, HEADER_FONT
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append([clean(v) for v in r])
    ws.freeze_panes = "A3"
    if rows:
        ws.auto_filter.ref = f"A2:{get_column_letter(len(columns))}{len(rows) + 2}"
    for i, col in enumerate(columns, 1):
        sample = [len(str(r[i - 1])) for r in rows[:200] if r[i - 1] is not None]
        ws.column_dimensions[get_column_letter(i)].width = min(max([len(col), *sample]) + 2, 60)


async def main(out_dir: Path) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    index: list[tuple[str, str, int]] = []
    async with SessionLocal() as session:
        for name, note, sql in SHEETS:
            result = await session.execute(text(sql))
            rows = [tuple(r) for r in result.fetchall()]
            write_sheet(wb, name, note, list(result.keys()), rows)
            index.append((name, note, len(rows)))
    readme = wb.create_sheet("README", 0)
    readme.append(["TikTok Shop US · datos ampliados (complemento del reporte mensual)"])
    readme["A1"].font = Font(bold=True, size=14)
    readme.append([f"Generado el {date.today():%Y-%m-%d}. Solo lectura; sin datos de compradores, avatares ni cuentas bancarias."])
    readme.append([])
    readme.append(["Hoja", "Qué contiene", "Filas"])
    for c in readme[4]:
        c.fill, c.font = HEADER_FILL, HEADER_FONT
    for row in index:
        readme.append(list(row))
    readme.column_dimensions["A"].width = 28
    readme.column_dimensions["B"].width = 110
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "TikTok_Shop_Datos_Ampliado_2026.xlsx"
    wb.save(out)
    for name, _, n in index:
        print(f"{name}: {n}")
    print(f"-> {out}")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT))
