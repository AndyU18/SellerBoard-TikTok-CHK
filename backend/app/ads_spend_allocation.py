"""Reparto del gasto de TikTok Ads (GMV Max) por SKU del catálogo, día por día.

La utilidad por producto necesita la publicidad de cada producto. TikTok entrega el gasto por campaña y día, y por
producto de TikTok (item_group_id) y día. Aquí se cruza ese producto con los SKU del catálogo:

  - Un producto de TikTok con un solo SKU: todo su gasto va a ese SKU.
  - Con varios SKU (variantes): se reparte según las ventas de cada SKU en la ventana (o por igual si no vendió).
  - Sin SKU en el catálogo, o el gasto que TikTok no desglosa por producto: queda como publicidad sin SKU (sku None),
    visible en la utilidad como "sin asignar" en lugar de perderse.

El total de cada día NO cambia: siempre suma lo que reportan las campañas (la cifra que ya cuadra con TikTok).
Módulo puro: no toca red ni base.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

MIN_AMOUNT = 0.0001


def allocate_by_sku(
    campaign_rows: Sequence[Mapping[str, Any]],
    item_rows: Sequence[Mapping[str, Any]],
    skus_of: Mapping[str, Sequence[str]],
    weights: Mapping[str, float],
) -> list[dict[str, Any]]:
    """Filas {date, sku, amount} cuyo total por día es el de `campaign_rows`.

    campaign_rows: {date, amount} por campaña y día (la verdad del total).
    item_rows:     {date, item_group_id, amount} por producto de TikTok y día.
    skus_of:       item_group_id -> SKU del catálogo que le corresponden.
    weights:       SKU -> ventas (para repartir un producto de TikTok entre sus variantes).
    """
    totals: dict[date, float] = defaultdict(float)
    for r in campaign_rows:
        totals[r["date"]] += float(r["amount"])
    per_item: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in item_rows:
        per_item[r["date"]][str(r["item_group_id"])] += float(r["amount"])

    out: list[dict[str, Any]] = []
    for day, total in sorted(totals.items()):
        items = per_item.get(day, {})
        listed = sum(items.values())
        # Si el desglose por producto suma más que la campaña (redondeos de TikTok), se escala para no inventar gasto.
        scale = total / listed if listed > total > 0 else 1.0
        by_sku: dict[str | None, float] = defaultdict(float)
        for group, amount in items.items():
            amount *= scale
            skus = list(skus_of.get(group) or [])
            if not skus:
                by_sku[None] += amount
                continue
            w = [max(float(weights.get(s, 0.0)), 0.0) for s in skus]
            denom = sum(w)
            for s, wi in zip(skus, w, strict=True):
                by_sku[s] += amount * (wi / denom if denom else 1 / len(skus))
        by_sku[None] += max(total - sum(by_sku.values()), 0.0)  # lo que TikTok no desglosa por producto
        out.extend({"date": day, "sku": sku, "amount": round(amount, 4)} for sku, amount in by_sku.items() if amount > MIN_AMOUNT)
    return out
