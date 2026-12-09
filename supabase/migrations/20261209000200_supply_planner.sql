-- Planificador de inventario: bodega (descarga de NetSuite) y unidades en producción / en tránsito.
--  Se cargan con el Excel del tracker (POST /api/import/planner); cada importación reemplaza la foto anterior
--  de lo que trae el archivo. Escritura solo por el backend (service role); los usuarios autenticados leen
--  con profit.view, igual que el resto del inventario.

create table ops.warehouse_stock (
  id            bigint generated always as identity primary key,
  sku           text not null unique,
  description   text,
  vendor        text,
  pack_size     integer,
  on_hand       numeric(14,2) not null default 0,
  on_po         numeric(14,2) not null default 0,
  committed     numeric(14,2) not null default 0,
  back_ordered  numeric(14,2) not null default 0,
  to_order      numeric(14,2) not null default 0,
  in_transit    numeric(14,2) not null default 0,
  source        text not null default 'inventory_tracker',
  imported_at   timestamptz not null default now()
);

create table ops.supply_line (
  id             bigint generated always as identity primary key,
  kind           text not null check (kind in ('production', 'transit')),
  sku            text not null,
  qty            integer not null check (qty > 0),
  reference      text not null default '',
  container      text,
  vendor_po      text,
  status         text,
  eta_warehouse  date,
  eta_fba        date,
  source         text not null default 'inventory_tracker',
  imported_at    timestamptz not null default now()
);
create index supply_line_kind_idx on ops.supply_line (kind);
create index supply_line_sku_idx on ops.supply_line (sku);

alter table ops.warehouse_stock enable row level security;
alter table ops.supply_line enable row level security;
create policy read_ops_warehouse_stock on ops.warehouse_stock
  for select to authenticated using ((select private.has_permission('profit.view')));
create policy read_ops_supply_line on ops.supply_line
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.warehouse_stock, ops.supply_line to authenticated;
