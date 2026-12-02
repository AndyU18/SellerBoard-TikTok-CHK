-- 0031: apartado TikTok Ads (Marketing API de TikTok for Business).
--  * permiso ads.manage: quien puede ESCRIBIR en TikTok Ads (encender/pausar, presupuesto, crear campañas,
--    subir creativos, audiencias). Leer sigue siendo profit.view. Dueño y Admin lo reciben; Analista y
--    Operaciones no (se les puede dar desde Roles).
--  * ops.ads_action_log: bitácora de TODA escritura (también las bloqueadas y las fallidas): quién, qué, el
--    estado de antes y el resultado. Solo la escribe el backend; los usuarios autenticados solo la leen.
--  * ops.ads_rule: reglas de automatización (condiciones sobre métricas -> pausar / presupuesto). Se
--    evalúan a pedido y proponen cambios; nada se aplica sin confirmación.
--  * ops.ads_saved_report: definiciones de reportes guardados (nivel, dimensiones, métricas, periodo).
--  Nada aquí guarda datos de compradores ni de leads.

insert into app.permission (code, category, description) values
  ('ads.manage', 'ads', 'Crear, encender, pausar y cambiar presupuesto en TikTok Ads; subir creativos y audiencias')
on conflict (code) do nothing;

insert into app.role_permission (role_id, permission_id)
select r.id, p.id from app.role r cross join app.permission p
where r.code in ('owner', 'admin') and p.code = 'ads.manage'
on conflict do nothing;

create table ops.ads_action_log (
  id             bigint generated always as identity primary key,
  created_at     timestamptz not null default now(),
  user_id        uuid,
  user_email     text,
  advertiser_id  text not null,
  action         text not null,                 -- set_status | update_budget | create_campaign | upload_creative | ...
  target_type    text,                          -- campaign | adgroup | ad | audience | creative | event
  target_ids     jsonb not null default '[]'::jsonb,
  request        jsonb not null default '{}'::jsonb,  -- parámetros enviados (sin identificadores de personas)
  before_state   jsonb,
  status         text not null check (status in ('ok', 'error', 'blocked')),
  error          text,
  source         text not null default 'manual' check (source in ('manual', 'rule'))
);
create index ads_action_log_created_idx on ops.ads_action_log (created_at desc);
create index ads_action_log_advertiser_idx on ops.ads_action_log (advertiser_id, created_at desc);

create table ops.ads_rule (
  id             bigint generated always as identity primary key,
  name           text not null check (char_length(name) between 1 and 80),
  description    text check (description is null or char_length(description) <= 500),
  level          text not null check (level in ('campaign', 'adgroup', 'ad')),
  lookback_days  integer not null default 3 check (lookback_days between 1 and 30),
  min_spend      numeric(14, 4) not null default 0 check (min_spend >= 0),
  conditions     jsonb not null,                -- [{"metric": "spend", "op": ">=", "value": 20}, ...] (todas deben cumplirse)
  action         text not null check (action in ('pause', 'enable', 'budget_pct', 'notify')),
  action_value   numeric(8, 2),                 -- % de cambio de presupuesto (+/-) cuando action = budget_pct
  max_budget     numeric(14, 4),                -- tope propio de la regla para subir presupuesto
  enabled        boolean not null default true,
  owner_id       uuid,
  owner_email    text,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create unique index ads_rule_name_uq on ops.ads_rule (lower(name));

create table ops.ads_saved_report (
  id           bigint generated always as identity primary key,
  name         text not null check (char_length(name) between 1 and 80),
  definition   jsonb not null,
  owner_id     uuid,
  owner_email  text,
  is_shared    boolean not null default false,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create unique index ads_saved_report_owner_name_uq
  on ops.ads_saved_report (coalesce(owner_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name));

alter table ops.ads_action_log    enable row level security;
alter table ops.ads_rule          enable row level security;
alter table ops.ads_saved_report  enable row level security;

create policy read_ops_ads_action_log on ops.ads_action_log
  for select to authenticated using ((select private.has_permission('profit.view')));
create policy read_ops_ads_rule on ops.ads_rule
  for select to authenticated using ((select private.has_permission('profit.view')));
create policy read_ops_ads_saved_report on ops.ads_saved_report
  for select to authenticated using (
    (select private.has_permission('profit.view')) and (is_shared or owner_id = (select auth.uid()))
  );

grant select on ops.ads_action_log, ops.ads_rule, ops.ads_saved_report to authenticated;
