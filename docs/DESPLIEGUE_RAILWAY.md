# Despliegue en Railway (plan gratis para la demo, plan de pago después)

Deja CHK Profit (backend + frontend) en Railway, sin servidor que administrar. Pensado para **enseñarlo a la dirección con
el plan gratis** y, si se aprueba, pasar al plan de pago sin rehacer nada. Alternativa 24/7 gratuita con más trabajo manual:
[DESPLIEGUE_ORACLE.md](DESPLIEGUE_ORACLE.md).

> Los límites y nombres de botones de Railway cambian. Confirma el plan vigente en https://railway.com/pricing y la guía de
> red privada en https://docs.railway.com antes de decidir. Lo que sigue lo escribí con información que podría haber cambiado.

## 0. Qué pasa cuando el proyecto se duerme (y cómo se actualiza la data)

En el plan gratis, un servicio sin tráfico entra en reposo y **despierta con la siguiente visita**. Al despertar, el backend
arranca de cero y el propio código recupera lo que faltó:

1. El programador espera `CHK_AUTO_SYNC_START_DELAY_SECONDS` (90 s por defecto; en Railway pon **10**).
2. Hace una corrida de **arranque** de todas las fuentes configuradas, ignorando el intervalo de 6 h
   (salvo que la última corrida tenga menos de 10 minutos).
3. Relee el **hueco completo** desde la última sincronización exitosa: hasta 365 días en TikTok Shop y 180 en TikTok Ads y
   Walmart, más 2 días de traslape (`catch_up_days` en `backend/app/sync_jobs.py`). No hace falta carga manual.

Consecuencias para la demo:
- La **primera visita tras un reposo** carga lento (arranque en frío) y los datos nuevos aparecen **uno o dos minutos
  después**, cuando termina la sincronización. Abre la app **unos 5 minutos antes** de presentar.
- Mientras duerme, no corren la sincronización periódica ni el resumen por correo/Slack. Para eso sirve pagar el plan.
- Tras un hueco muy largo, las fuentes con límite menor (180 días) pueden dejar sin recuperar lo más antiguo.

## 1. Preparación (una vez)

1. Crea la cuenta en https://railway.com (entra con GitHub).
2. Sube el repo a GitHub si aún no está (privado está bien) y autoriza a Railway a leerlo.
3. Ten a mano tu `backend\.env` y las dos variables públicas del frontend (`VITE_SUPABASE_URL`,
   `VITE_SUPABASE_PUBLISHABLE_KEY`).

## 2. Crear el proyecto con dos servicios

1. **New Project → Deploy from GitHub repo** y elige este repo. Se crea un servicio.
2. Ábrelo, **Settings → Source → Root Directory** = `backend`. Renómbralo **`backend`** (el nombre importa: forma la
   dirección interna `backend.railway.internal`).
3. En el lienzo del proyecto: **New → GitHub Repo** (el mismo repo) → Root Directory = `frontend`. Renómbralo **`frontend`**.
4. No agregues Postgres de Railway: la base de datos sigue en Supabase.

## 3. Variables de entorno (de una sola vez)

En cada servicio, pestaña **Variables → Raw Editor**, pega y guarda. Tú pegas los secretos en el navegador; no los
compartas por chat.

**Servicio `backend`**
- Pega **todo el contenido de `backend\.env`** (con `CHK_DATABASE_URL` de Supabase, *Session pooler* puerto 5432, y
  `SUPABASE_URL`). **No definas `CHK_AUTH_REQUIRED`.**
- Agrega además:
  ```
  PORT=8000
  RAILWAY_RUN_UID=0
  CHK_AUTO_SYNC_START_DELAY_SECONDS=10
  ```
  `RAILWAY_RUN_UID=0` es necesario porque el contenedor corre como usuario sin privilegios y los volúmenes de Railway se
  montan como root; sin esto el backend no puede escribir en `/data`.

**Servicio `frontend`**
```
VITE_SUPABASE_URL=https://TU-PROYECTO.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=la-clave-publishable
BACKEND_URL=http://backend.railway.internal:8000
NGINX_RESOLVER=[fd12::10]
```
Solo la clave **publishable** (va dentro del JavaScript del navegador). `NGINX_RESOLVER` es el DNS de la red privada de
Railway; confirma el valor en su documentación de *private networking* y, si la API responde 502, es lo primero que hay
que revisar.

## 4. Volumen y dominio

1. **Volumen** en `backend`: clic derecho sobre el servicio (o ⌘K / Ctrl+K → *volume*) → **Attach volume**, *Mount path*
   = `/data`. Ahí viven los tokens de TikTok (rotan) y las copias de seguridad; sin volumen se pierden en cada despliegue.
2. **Dominio público solo para `frontend`**: Settings → Networking → **Generate Domain**. El backend se queda privado.
3. **Reposo:** en Settings del servicio revisa la opción de *App Sleeping / Serverless*. En el plan gratis puede estar
   forzada. En la prueba inicial los servicios no se duermen.

## 5. Primer despliegue y ajustes

1. Railway construye al guardar las variables. Espera a que ambos estén en **Active**.
2. Abre el dominio del frontend; el login lo da Supabase.
3. **Supabase → Authentication → URL Configuration:** *Site URL* = el dominio de Railway, y agrégalo a *Redirect URLs*.
4. **TikTok (portal de desarrolladores):** registra la URL de redirección nueva y ponla en `TIKTOK_ORGANIC_REDIRECT_URI` y
   `TIKTOK_ORGANIC_PROD_REDIRECT_URI` (variables del backend en Railway). Los tokens se autorizan de nuevo desde la app
   desplegada; no copies archivos de tokens desde tu PC (los refresh tokens rotan).
5. Revisa en la app la pantalla de estado de sincronización y que `https://TU-DOMINIO/api/health` responda.

## 6. Preparar la demo

- Pon la fecha de la demo dentro de los **30 días de la prueba** si quieres servicios siempre encendidos.
- Pasada la prueba, abre la app 5 minutos antes y confirma que la última sincronización sea reciente.
- Ten a mano los avisos de "cargando": el primer arranque tras reposo es lento. No es un error.

## 7. Qué cambia con el plan de pago (para la propuesta)

| | Plan gratis | Plan de pago |
|---|---|---|
| Servicios siempre encendidos | No (reposo) | Sí |
| Sincronización periódica y resumen por correo/Slack | Se detienen al dormir | Continuos |
| Primer acceso | Arranque en frío + 1–2 min de actualización | Inmediato, datos al día |
| Dominio propio | No | Sí |
| Recursos por servicio | Límites bajos | Ajustables a la medida |

Con el plan de pago se pone `CHK_AUTO_SYNC_START_DELAY_SECONDS` de nuevo en un valor normal y se añade el dominio propio.
Precios y topes: ver https://railway.com/pricing.

## Si algo falla

| Síntoma | Qué revisar |
|---|---|
| El frontend responde 502 en `/api` | `BACKEND_URL` (nombre del servicio exacto y puerto 8000) y `NGINX_RESOLVER` |
| El backend no arranca / error en `/data` | Falta `RAILWAY_RUN_UID=0` o el volumen en `/data` |
| Healthcheck del backend falla | Debe existir `PORT=8000` en el backend |
| Login falla | *Site URL* y *Redirect URLs* de Supabase; `SUPABASE_URL` en el backend |
| Datos viejos tras despertar | Espera 1–2 min; revisa los logs del backend y el estado de sincronización |
| Compilación del frontend falla | Las dos `VITE_*` deben estar definidas en el servicio `frontend` |
