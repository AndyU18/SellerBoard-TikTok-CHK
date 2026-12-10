-- Distribución de inventario: el plan que el usuario fija por producto y por tienda (cuántas unidades de la bodega
--  mandar a cada tienda). Se compara con las existencias reales y con la sugerencia calculada en pantalla
--  (Distribución de inventario). Es solo un plan: nada se envía a los marketplaces.
--  Escritura solo por el backend (service role, permiso inventory.edit); los usuarios autenticados leen con
--  profit.view, igual que el resto del inventario. Los cambios quedan en la bitácora de auditoría.

create table ops.distribution_plan (
  id          bigint generated always as identity primary key,
  sku         text not null,
  channel     text not null,
  account     text not null,
  qty         integer not null check (qty > 0),
  updated_at  timestamptz not null default now(),
  unique (sku, channel, account)
);
create index distribution_plan_sku_idx on ops.distribution_plan (sku);

alter table ops.distribution_plan enable row level security;
create policy read_ops_distribution_plan on ops.distribution_plan
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.distribution_plan to authenticated;

create trigger audit_ops_distribution_plan after insert or update or delete on ops.distribution_plan
  for each row execute function private.audit_row();
