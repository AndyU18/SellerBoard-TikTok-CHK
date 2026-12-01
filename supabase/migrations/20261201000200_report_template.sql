-- 0029: plantillas guardadas de reportes (fase 2 del reporte mensual de TikTok).
--  config = filtros y selección validados por el backend (app/tiktok_report_schemas.TemplateConfig):
--  periodo relativo (mes anterior / mes en curso) o fijo, comparación, familia, SKU, canales, hojas,
--  tablas y métricas. Las plantillas de fábrica viven en el código, no en esta tabla.
--  owner_id = usuario que la creó; is_shared la deja ver (no editar) al resto con profit.view.
--  Escritura solo por el backend (service role); los usuarios autenticados solo leen.

create table ops.report_template (
  id            bigint generated always as identity primary key,
  report_type   text not null default 'tiktok_monthly',
  name          text not null check (char_length(name) between 1 and 80),
  description   text check (description is null or char_length(description) <= 500),
  config        jsonb not null,
  owner_id      uuid,
  owner_email   text,
  is_shared     boolean not null default false,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index report_template_owner_idx on ops.report_template (report_type, owner_id);
-- Un usuario no repite nombre dentro del mismo tipo de reporte (sin importar mayúsculas).
create unique index report_template_owner_name_uq
  on ops.report_template (report_type, coalesce(owner_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name));

alter table ops.report_template enable row level security;
create policy read_ops_report_template on ops.report_template
  for select to authenticated using (
    (select private.has_permission('profit.view')) and (is_shared or owner_id = (select auth.uid()))
  );
grant select on ops.report_template to authenticated;
