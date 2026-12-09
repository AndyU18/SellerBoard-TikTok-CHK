# Despliegue en Railway (plan gratis para la demo, plan de pago después)

> 🇬🇧 English version: [DEPLOY_RAILWAY.en.md](DEPLOY_RAILWAY.en.md)

Deja CHK Profit (backend + frontend) en Railway, sin servidor que administrar. Pensado para **enseñarlo a la dirección con
el plan gratis** y, si se aprueba, pasar al plan de pago sin rehacer nada. Alternativa 24/7 gratuita con más trabajo manual:
[DESPLIEGUE_ORACLE.md](DESPLIEGUE_ORACLE.md).

> Los límites y los nombres de botones de Railway cambian. Confirma el plan vigente en https://railway.com/pricing.
> Esta guía refleja un despliegue real hecho en diciembre de 2026 (proyecto `chk-profit`, entorno `production`).

## 0. Qué pasa cuando el proyecto se duerme (y cómo se actualiza la data)

Con **Serverless** activado (o en planes que lo fuerzan), un servicio sin tráfico se duerme y **despierta con la siguiente
visita**. Al despertar, el backend arranca de cero y el propio código recupera lo que faltó:

1. El programador espera `CHK_AUTO_SYNC_START_DELAY_SECONDS` (90 s por defecto; en Railway usamos **10**).
2. Hace una corrida de **arranque** de todas las fuentes configuradas, ignorando el intervalo de 6 h
   (salvo que la última corrida tenga menos de 10 minutos).
3. Relee el **hueco completo** desde la última sincronización exitosa: hasta 365 días en TikTok Shop y 180 en TikTok Ads y
   Walmart, más 2 días de traslape (`catch_up_days` en `backend/app/sync_jobs.py`). No hace falta carga manual.

Para la demo: la primera visita tras un reposo carga lento y los datos nuevos aparecen 1 o 2 minutos después. Con
**Serverless apagado** (el valor por defecto) esto no ocurre, pero el crédito se consume mientras el servicio está encendido.

## 1. Requisitos

- Cuenta en https://railway.com y el repo en GitHub (privado está bien).
- **CLI de Railway reciente.** Una 4.x antigua no veía el proyecto y no podía crear nada. Instala la última:
  `npm install -g @railway/cli@latest`, y comprueba con `railway --version`.
- Tu `backend\.env` y `frontend\.env.local` con los valores de producción.

## 2. Crear el proyecto y los servicios

1. Inicia sesión con `railway login` en una **terminal interactiva** (en un entorno sin terminal responde
   "Cannot login in non-interactive mode").
2. Crea el proyecto vacío `chk-profit`. Si el CLI se niega a crearlo, hazlo en el panel (**New Project → Empty Project**).
3. Enlázalo: `railway link -p <ID-DEL-PROYECTO> -e production`.
4. Crea los dos servicios con sus variables no secretas:
   ```bash
   railway add -s backend  -v PORT=8000 -v RAILWAY_RUN_UID=0 -v CHK_AUTO_SYNC_START_DELAY_SECONDS=10
   railway add -s frontend -v BACKEND_URL=http://backend.railway.internal:8000 -v 'NGINX_RESOLVER=[fd12::10]'
   ```
   Los nombres `backend` y `frontend` importan: forman la dirección interna `backend.railway.internal`.
5. **Volumen del backend** en `/data` (en Git Bash en Windows antepón `MSYS_NO_PATHCONV=1`, o `/data` se convierte en una
   ruta de Windows):
   ```bash
   railway service link backend
   MSYS_NO_PATHCONV=1 railway volume add -m /data
   ```
6. **Dominio público solo para el frontend:** `railway domain -s frontend`. El backend se queda privado.

## 3. Variables de entorno

**Backend** (todas las de `backend\.env` más las de abajo). No definas `CHK_AUTH_REQUIRED`. `CHK_DATABASE_URL` debe ser el
*Session pooler* de Supabase (puerto 5432).

| Variable | Valor | Para qué |
|---|---|---|
| `PORT` | `8000` | Puerto del backend |
| `RAILWAY_RUN_UID` | `0` | Los volúmenes de Railway se montan como root; sin esto no se puede escribir en `/data` |
| `CHK_AUTO_SYNC_START_DELAY_SECONDS` | `10` | Sincronizar pronto tras despertar |
| `TIKTOK_ORGANIC_TOKENS_FILE` | `/data/tiktok_organic_tokens.json` | **Obligatoria:** sin ella el token de TikTok orgánico vive en el disco del contenedor y se pierde en cada despliegue |
| `TTS_CREATOR_TOKENS_FILE` | `/data/tokens_creator.json` | Ídem para el token de Creator |

`TTS_TOKENS_FILE` (TikTok Shop) ya apunta a `/data` desde el Dockerfile.

**Frontend:** `VITE_SUPABASE_URL` y `VITE_SUPABASE_PUBLISHABLE_KEY` (solo la clave *publishable*; van dentro del JavaScript
del navegador), más `BACKEND_URL` y `NGINX_RESOLVER=[fd12::10]` (verificado: el proxy `/api` funciona con ese resolver).

**Cómo subirlas sin exponerlas:** pega el contenido de `backend\.env` en *Raw Editor* del servicio (pestaña Variables), o
por CLI con un script que lea el archivo en el momento (`railway variables --service backend --skip-deploys --set K=V ...`)
sin imprimir valores. Tras subirlas, el panel muestra un aviso "Apply N changes": el siguiente despliegue las aplica.

## 4. Desplegar

Con el CLI (sube el código local, no necesita que esté en GitHub):
```bash
railway up backend  --path-as-root -s backend  -d
railway up frontend --path-as-root -s frontend -d
```
Alternativa: conectar el repo de GitHub a cada servicio (Root Directory `backend` y `frontend`). El estado se ve con
`railway service list`. Comprueba `https://TU-DOMINIO/api/health` (debe responder `{"status":"ok"}`).

**Lo que falló la primera vez:** el build del backend se rechazó con *"docker VOLUME is not supported, use Railway
Volumes"*. Railway no admite la instrucción `VOLUME` del Dockerfile; ya está quitada de `backend/Dockerfile`.

## 5. Ajustes después del primer despliegue

1. **Supabase → Authentication → URL Configuration:** *Site URL* = el dominio de Railway y agrégalo a *Redirect URLs*.
2. **TikTok orgánico:** la autorización se hace **pegando la URL**. En la app, pulsa autorizar, acepta en TikTok, y TikTok
   te redirige a la URL registrada en el portal (`TIKTOK_ORGANIC_PROD_REDIRECT_URI`). Aunque esa página salga vacía o con
   error, copia la **URL completa** de la barra y pégala en la app. No hace falta cambiar el redirect del portal.
   Confirma que `TIKTOK_ORGANIC_ENV` sea el que quieres (`production` solo si TikTok ya aprobó la app; si no, `sandbox`).
3. **TikTok Shop:** reautoriza desde su pantalla de conexión. Los tokens rotan y no se copian entre entornos.
4. **Serverless:** servicio → Settings → *Serverless*. Apagado = no se duerme. Revísalo en backend **y** frontend.
5. **Probar la persistencia:** `railway service redeploy -s backend -y` y comprueba que TikTok orgánico sigue conectado.

## 6. Qué cambia con el plan de pago (para la propuesta)

| | Prueba / plan gratis | Plan de pago |
|---|---|---|
| Servicios siempre encendidos | Mientras dure el crédito | Sí |
| Sincronización periódica y resumen por correo/Slack | Se detienen si el servicio duerme | Continuos |
| Primer acceso | Posible arranque en frío + 1–2 min | Inmediato, datos al día |
| Dominio propio | No | Sí |
| Recursos por servicio | Límites bajos | Ajustables a la medida |

La prueba mostró **30 días o $4.98** (lo que se acabe primero). Dos servicios encendidos 24/7 pueden agotar el crédito antes;
revisa *Usage*. Precios y topes: https://railway.com/pricing.

## Si algo falla

| Síntoma | Qué revisar |
|---|---|
| El CLI no ve el proyecto o no puede crearlo | Actualizar el CLI (`npm i -g @railway/cli@latest`) |
| `Cannot login in non-interactive mode` | Ejecutar `railway login` en una terminal normal |
| `railway volume add` dice "Mount path must start with /" | Usar `MSYS_NO_PATHCONV=1` en Git Bash |
| `railway volume add` se cae con un `panic` | Enlazar antes el servicio: `railway service link backend` |
| Build del backend: "docker VOLUME is not supported" | Quitar `VOLUME` del Dockerfile |
| El frontend responde 502 en `/api` | `BACKEND_URL` (nombre exacto y puerto 8000) y `NGINX_RESOLVER` |
| TikTok orgánico se desconecta tras un despliegue | Falta `TIKTOK_ORGANIC_TOKENS_FILE=/data/...` |
| TikTok Shop: `98001004 Invalid parameters` | No hay tokens en el volumen: reautorizar |
| Login falla | *Site URL* y *Redirect URLs* de Supabase; `SUPABASE_URL` en el backend |
| Datos viejos tras despertar | Esperar 1–2 min; ver logs del backend y estado de sincronización |
