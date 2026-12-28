-- Fotos de la configuración de las campañas GMV Max de TikTok Ads, una por cada cambio detectado.
--  TikTok no guarda historial de cambios (presupuesto, ROAS objetivo, productos, estado, calendario): solo
--  entrega el estado actual. El sync de TikTok Ads (cada 2 h) compara el estado actual con la última foto y,
--  si algo cambió, guarda una foto nueva; del cruce de fotos sale la línea de tiempo "qué se hizo" de la pantalla
--  Ads > Historial. Solo guarda desde que se aplica esta migración: los cambios anteriores no se pueden recuperar.
--  `state` es un JSON pequeño con los campos vigilados (nombre, estado, presupuesto, ROAS objetivo, productos...).
--  La escribe el backend (service role); usuarios autenticados leen con profit.view.

create table ops.ads_campaign_snapshot (
  id             bigint generated always as identity primary key,
  advertiser_id  text not null,
  campaign_id    text not null,
  captured_at    timestamptz not null default now(),
  state          jsonb not null default '{}'::jsonb
);
create index ads_campaign_snapshot_campaign_idx on ops.ads_campaign_snapshot (campaign_id, captured_at);

alter table ops.ads_campaign_snapshot enable row level security;
create policy read_ops_ads_campaign_snapshot on ops.ads_campaign_snapshot
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.ads_campaign_snapshot to authenticated;
