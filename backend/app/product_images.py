"""Imagen de referencia por SKU, para mostrarla al pasar el mouse sobre el código en Inventario.

Hoy la única fuente guardada es el catálogo de TikTok Shop (`ops.tiktok_shop_product.main_image_url`, unido por
`seller_sku`). Un SKU de otro canal (Walmart, Amazon) recibe esa imagen si TikTok vende el mismo SKU o si el SKU
maestro (listados de otros canales y alias) lo une con un listado de TikTok. Para sumar otra fuente (p. ej. imágenes
de Walmart o Amazon) basta con agregar un cargador que devuelva `{sku: url}` y anotarlo en `SOURCES`, en orden de
preferencia. Solo lectura: devuelve URLs, nunca descarga ni reescribe las imágenes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ChannelListing,
    Product,
    SkuAlias,
    TikTokShopProduct,
    TikTokShopProductSku,
)

ID_CHUNK: Final = 500
SOURCE_TIKTOK: Final = "tiktok"

Image = dict[str, str]  # {"url": ..., "source": ...}
Loader = Callable[[AsyncSession, list[str]], Awaitable[dict[str, str]]]


def _chunks[T](values: list[T]) -> Iterable[list[T]]:
    for i in range(0, len(values), ID_CHUNK):
        yield values[i : i + ID_CHUNK]


def pick_image(sku: str, aliases: set[str], found: dict[str, str]) -> str | None:
    """Imagen del propio SKU; si no hay, la de un SKU equivalente (en orden alfabético, para ser estable)."""
    if sku in found:
        return found[sku]
    for alias in sorted(aliases):
        if alias in found:
            return found[alias]
    return None


async def _product_ids(session: AsyncSession, skus: list[str]) -> dict[str, set[int]]:
    """SKU -> productos maestros a los que pertenece (por SKU maestro, listado de cualquier canal o alias)."""
    owners: dict[str, set[int]] = {}
    for chunk in _chunks(skus):
        for stmt in (
            select(Product.sku, Product.id).where(Product.sku.in_(chunk)),
            select(ChannelListing.channel_sku, ChannelListing.product_id).where(ChannelListing.channel_sku.in_(chunk)),
            select(SkuAlias.alias, SkuAlias.product_id).where(SkuAlias.alias.in_(chunk)),
        ):
            for sku, product_id in (await session.execute(stmt)).all():
                owners.setdefault(sku, set()).add(product_id)
    return owners


async def _skus_of(session: AsyncSession, product_ids: list[int]) -> dict[int, set[str]]:
    """Producto maestro -> todos sus SKU conocidos (maestro, listados de cada canal y alias)."""
    skus: dict[int, set[str]] = {}
    for chunk in _chunks(product_ids):
        for stmt in (
            select(Product.id, Product.sku).where(Product.id.in_(chunk)),
            select(ChannelListing.product_id, ChannelListing.channel_sku).where(ChannelListing.product_id.in_(chunk)),
            select(SkuAlias.product_id, SkuAlias.alias).where(SkuAlias.product_id.in_(chunk)),
        ):
            for product_id, sku in (await session.execute(stmt)).all():
                skus.setdefault(product_id, set()).add(sku)
    return skus


async def _aliases(session: AsyncSession, skus: list[str]) -> dict[str, set[str]]:
    """SKU -> los otros SKU del mismo producto maestro."""
    owners = await _product_ids(session, skus)
    skus_of = await _skus_of(session, sorted({pid for ids in owners.values() for pid in ids}))
    return {sku: {other for pid in ids for other in skus_of.get(pid, set())} - {sku} for sku, ids in owners.items()}


async def _tiktok_images(session: AsyncSession, skus: list[str]) -> dict[str, str]:
    """seller_sku -> imagen principal del producto de TikTok Shop."""
    found: dict[str, str] = {}
    for chunk in _chunks(skus):
        rows = await session.execute(
            select(TikTokShopProductSku.seller_sku, TikTokShopProduct.main_image_url)
            .join(TikTokShopProduct, TikTokShopProduct.product_id == TikTokShopProductSku.product_id)
            .where(TikTokShopProductSku.seller_sku.in_(chunk), TikTokShopProduct.main_image_url.is_not(None))
            .order_by(TikTokShopProductSku.sku_id)
        )
        for seller_sku, url in rows.all():
            if seller_sku and url:
                found.setdefault(seller_sku, url)
    return found


SOURCES: Final[tuple[tuple[str, Loader], ...]] = ((SOURCE_TIKTOK, _tiktok_images),)


async def image_index(session: AsyncSession, skus: Iterable[str]) -> dict[str, Image]:
    """Imagen de referencia por SKU ({"url", "source"}); los SKU sin imagen no aparecen."""
    wanted = sorted({s for s in skus if s})
    if not wanted:
        return {}
    aliases = await _aliases(session, wanted)
    candidates = sorted({*wanted, *(a for group in aliases.values() for a in group)})
    result: dict[str, Image] = {}
    for source, load in SOURCES:
        found = await load(session, candidates)
        for sku in wanted:
            if sku in result:
                continue
            url = pick_image(sku, aliases.get(sku, set()), found)
            if url:
                result[sku] = {"url": url, "source": source}
    return result
