-- Descuentos de promoción de Amazon por día y SKU (cupones, ofertas, Prime Day...), tomados del reporte de órdenes
--  (`item-price` y `item-promotion-discount`). Amazon no pasa por la capa oro y el historial diario solo guarda la venta
--  neta, así que sin esta tabla no se puede comparar su descuento con el de TikTok Shop y Walmart.
--  La llena el backend (service role) al sincronizar las ventas de Amazon: reescribe la misma ventana que
--  ops.sales_history_daily (días posteriores al último sembrado), así que correrlo dos veces da lo mismo.
--  `list_sales` es la venta a precio de lista (antes del descuento) y `promo` el descuento del vendedor; la venta
--  neta es list_sales - promo. Usuarios autenticados leen con profit.view.

create table ops.amazon_promo_daily (
  id          bigint generated always as identity primary key,
  day         date not null,
  sku         text not null,
  units       integer not null,
  list_sales  numeric(14,2) not null default 0,
  promo       numeric(14,2) not null default 0,
  unique (day, sku)
);
create index amazon_promo_daily_sku_idx on ops.amazon_promo_daily (sku);

alter table ops.amazon_promo_daily enable row level security;
create policy read_ops_amazon_promo_daily on ops.amazon_promo_daily
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.amazon_promo_daily to authenticated;
