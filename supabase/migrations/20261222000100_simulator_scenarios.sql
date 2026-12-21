-- Escenarios guardados del simulador de inventario: el plan que el usuario armó (producto, canal, lote, precio, anuncios,
--  costos de llegada…) y un resumen de lo que dio al guardarlo, para compararlos lado a lado.
--  `body` es el mismo JSON que recibe POST /api/inventory-simulator/run, así que un escenario se vuelve a cargar tal cual.
--  Escritura solo por el backend (service role, permiso inventory.edit); los usuarios autenticados leen con profit.view.
--  Los cambios quedan en la bitácora de auditoría.

create table ops.simulator_scenario (
  id          bigint generated always as identity primary key,
  name        text not null check (length(btrim(name)) between 1 and 80),
  sku         text not null,
  channel     text,
  body        jsonb not null,
  summary     jsonb not null,
  created_by  text,
  created_at  timestamptz not null default now()
);
create index simulator_scenario_sku_idx on ops.simulator_scenario (sku, created_at desc);

alter table ops.simulator_scenario enable row level security;
create policy read_ops_simulator_scenario on ops.simulator_scenario
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.simulator_scenario to authenticated;

create trigger audit_ops_simulator_scenario after insert or update or delete on ops.simulator_scenario
  for each row execute function private.audit_row();
