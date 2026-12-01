-- 0028: foto de TODAS las órdenes de TikTok Shop (liquidadas o no).
--  sales.sales_order / order_line solo guardan órdenes ya liquidadas (fees reales). El reporte mensual
--  necesita el GMV completo como lo muestra Seller Center: payment.sub_total de cada orden, incluidas
--  canceladas y aún sin liquidar, con la fecha en hora del Pacífico.
--  Solo campos comerciales: estado de destino (nivel L1), carrier e importes. Nunca nombre, dirección,
--  teléfono ni id del comprador. items = [{seller_sku, product_name, original_price, sale_price,
--  seller_discount, platform_discount}] (una entrada por unidad, como la API).

create table sales.order_snapshot (
  id                  bigint generated always as identity primary key,
  account_id          bigint not null references sales.account (id) on delete cascade,
  external_order_id   text not null,
  order_date          date not null,            -- hora del Pacífico (America/Los_Angeles)
  ordered_at          timestamptz not null,
  status              text,
  is_sample           boolean not null default false,
  ship_state          text,
  carrier             text,
  sub_total           numeric(14, 4) not null default 0,  -- GMV de Seller Center
  list_value          numeric(14, 4) not null default 0,
  seller_discount     numeric(14, 4) not null default 0,
  platform_discount   numeric(14, 4) not null default 0,
  shipping_fee        numeric(14, 4) not null default 0,
  tax                 numeric(14, 4) not null default 0,
  total_amount        numeric(14, 4) not null default 0,
  items               jsonb not null default '[]'::jsonb,
  synced_at           timestamptz not null default now(),
  unique (account_id, external_order_id)
);
create index order_snapshot_date_idx on sales.order_snapshot (account_id, order_date);

alter table sales.order_snapshot enable row level security;
create policy read_sales_order_snapshot on sales.order_snapshot
  for select to authenticated using ((select private.has_permission('sales.view')));
grant select on sales.order_snapshot to authenticated;
