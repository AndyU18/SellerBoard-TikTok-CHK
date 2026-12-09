-- Correos pre-aprobados: el Dueño registra correo + rol antes de que la persona se registre.
-- Al crearse el usuario en Supabase Auth, el trigger le da ese rol y consume la invitación
-- (entra sin quedar «pendiente»). Los permisos de pantalla (`nav.*`) se crean desde la app
-- al guardar la matriz de permisos; no hace falta sembrarlos aquí.

create table if not exists app.user_invite (
  id          bigint generated always as identity primary key,
  email       text   not null unique check (email = lower(email)),
  role_id     bigint not null references app.role (id) on delete cascade,
  invited_by  uuid,
  created_at  timestamptz not null default now()
);

alter table app.user_invite enable row level security;   -- sin política: solo el backend (rol de servicio) la lee

create or replace function private.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  invited_role bigint;
begin
  insert into app.profile (user_id, email, full_name)
  values (new.id, new.email, new.raw_user_meta_data ->> 'full_name');

  if not exists (select 1 from app.user_role) then
    insert into app.user_role (user_id, role_id)
    select new.id, id from app.role where code = 'owner';
  else
    select role_id into invited_role from app.user_invite where email = lower(new.email);
    if invited_role is not null then
      insert into app.user_role (user_id, role_id) values (new.id, invited_role)
      on conflict do nothing;
      delete from app.user_invite where email = lower(new.email);
    end if;
  end if;
  return new;
end;
$$;
revoke execute on function private.handle_new_user() from public, anon, authenticated;
