-- 0030: TikTok orgánico con varias cuentas (p. ej. @creativehomeandkitchen y @victoriacookwareus).
--  * tiktok_organic_account: la foto diaria pasa a ser por cuenta -> clave (account_key, snapshot_date).
--  * tiktok_organic_video: cada video recuerda de qué cuenta es (account_key).
--  account_key = @usuario en minúsculas: estable entre sandbox y producción (el open_id cambia entre apps),
--  así el historial de seguidores no se parte al reautorizar con las claves de producción.
--  Lo que ya existe se asigna a la cuenta de la última foto guardada ('legacy' si aún no hay fotos).
--  tiktok_organic_video_metric no cambia: sus filas cuelgan del video.

alter table ops.tiktok_organic_account add column account_key text;
update ops.tiktok_organic_account
   set account_key = lower(coalesce(nullif(trim(leading '@' from coalesce(username, '')), ''), open_id, 'legacy'));
alter table ops.tiktok_organic_account alter column account_key set not null;
alter table ops.tiktok_organic_account drop constraint tiktok_organic_account_pkey;
alter table ops.tiktok_organic_account add primary key (account_key, snapshot_date);

alter table ops.tiktok_organic_video add column account_key text;
update ops.tiktok_organic_video
   set account_key = coalesce(
     (select a.account_key from ops.tiktok_organic_account a order by a.snapshot_date desc limit 1),
     'legacy');
alter table ops.tiktok_organic_video alter column account_key set not null;
create index tiktok_organic_video_account_idx on ops.tiktok_organic_video (account_key, created_at desc);
