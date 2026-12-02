# Guía para correr CHK Profit en tu computadora

CHK Profit une las ventas de TikTok Shop, Walmart (y, cuando haya acceso, Amazon y Shopify) para responder
cuánto ganas por canal y por producto. Esta guía te lleva de cero a tener la aplicación corriendo en local.

## 1. Cómo está armado

```
SellerBoard-TikTok-CHK/
├─ backend/    API en Python (FastAPI + SQLAlchemy + Polars). Calcula la utilidad y habla con las plataformas.
├─ frontend/   Interfaz en React (Vite + Tailwind + shadcn/ui + Recharts).
├─ supabase/   Migraciones SQL (esquema de la base de datos en Supabase/Postgres).
├─ docs/       Esta guía.
└─ doc-xlsx-y-csv/   Excel de costos (landed cost) que se cargan desde la aplicación.
```

Los datos se organizan por capas: lo que llega de las plataformas se guarda en tablas **plata**
(`sales`, `catalog`, `finance`, `ops`) y de ahí se calcula la capa **oro** (`gold.daily_profit`) con la
utilidad diaria por canal y producto. La mayoría de las pantallas leen la capa oro o la plata directamente.

```
Plataformas (solo lectura) ──► conectores ──► capa plata ──► capa oro ──► API /api/* ──► pantallas
 TikTok · Walmart · Redo        backend/app/connectors        sales.*       gold.daily_profit
```

Utilidad por línea: `ventas − promociones − comisiones − envío − reembolsos − publicidad − costo del producto`.

## 2. Qué necesitas instalado

| Herramienta | Para qué | Cómo verificar |
|---|---|---|
| **Python 3.12 o más nuevo** y **uv** | Backend y pruebas | `uv --version` (instala uv desde https://docs.astral.sh/uv/) |
| **Node.js 20 o más nuevo** y npm | Frontend | `node --version` |
| **Git** | Código | `git --version` |
| Cuenta de **Supabase** (opcional) | Inicio de sesión y base de datos real | https://supabase.com |

uv descarga la versión correcta de Python por ti; no hace falta instalarla aparte.

## 3. Primer arranque

### 3.0 Forma recomendada en Windows: un solo comando que limpia solo

Después de instalar las dependencias (3.1 y 3.2, solo la primera vez), desde la raíz del proyecto:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1            # o: .\scripts\dev.ps1 -NoSync
```

(Si prefieres escribir solo `.\scripts\dev.ps1`, ejecuta una vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.)

El script arranca la API (puerto 8000) y la interfaz (puerto 5173) y, **al salir con Ctrl+C o al cerrar la ventana,
cierra los dos con todos sus procesos hijos y libera los puertos**. Además:

- Si al arrancar encuentra una copia anterior **de este mismo proyecto** que quedó abierta, la cierra.
- Si el puerto lo usa **otro programa** (otro proyecto, o uno que Windows reserva), no lo toca: usa el siguiente puerto
  libre y le avisa a la interfaz cuál es. Así dos proyectos a la vez no chocan.
- `.\scripts\stop.ps1` cierra a mano cualquier proceso de este proyecto que haya quedado (por ejemplo si cerraste la
  terminal a la fuerza). Nunca toca procesos de otros proyectos.
- `-NoSync` desactiva la sincronización automática con las plataformas mientras desarrollas.

Si prefieres arrancar cada parte por separado, sigue con 3.1 y 3.2.

### Arranque manual

Abre **dos terminales** (PowerShell o Git Bash), una para el backend y otra para el frontend.

### 3.1 Backend (terminal 1)

```bash
cd backend
uv sync                      # instala las dependencias (la primera vez tarda un poco)
uv run uvicorn app.main:app --reload
```

- **Primera vez:** crea tus archivos de variables con `.\scripts\setup-env.ps1` (desde la raíz del proyecto). Crea
  `backend/.env` y `frontend/.env.local` desde sus plantillas **solo si no existen**, nunca sobrescribe uno que ya
  tenga tus credenciales, y guarda un respaldo `.env.bak` / `.env.local.bak` (ignorados por git). `dev.ps1` lo corre
  solo en cada arranque.
  **No uses `cp .env.example .env` a ciegas: copiar la plantilla encima de un `.env` existente lo sobrescribe y pierdes
  las credenciales.** Si pasa, recupéralo con `.\scripts\setup-env.ps1 -Restore`.

- La API queda en http://127.0.0.1:8000 y su documentación interactiva en http://127.0.0.1:8000/docs.
- Sin configurar nada usa **SQLite** (`backend/chk_local.db`) y crea las tablas solo: sirve para probar.
- Para usar tu base real de Supabase, descomenta `CHK_DATABASE_URL` en `.env` con la cadena del
  *Session pooler* (puerto 5432). Las tablas las crean las migraciones de `supabase/migrations/` (ver sección 7).

### 3.2 Frontend (terminal 2)

```bash
cd frontend
npm install
powershell -File ..\scripts\setup-env.ps1   # crea .env.local solo si no existe; luego escribe tus valores (ver abajo)
npm run dev
```

Abre http://localhost:5173. El servidor de desarrollo reenvía todo lo que empieza con `/api` al backend en el
puerto 8000, así que **el backend debe estar corriendo**.

`frontend/.env.local` necesita dos valores del panel de Supabase (Project Settings → API):

```
VITE_SUPABASE_URL=https://TU-PROYECTO.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=la clave "publishable" (anon)
```

Y en el backend, `SUPABASE_URL` con la misma URL para que valide la sesión.

### 3.3 Primer usuario

1. En Supabase → Authentication → URL Configuration, pon **Site URL** = `http://localhost:5173`.
2. En la pantalla de inicio de sesión crea tu cuenta. **El primer usuario registrado queda como Dueño** (acceso
   total); los siguientes quedan pendientes de aprobación hasta que el Dueño les asigne un rol.
3. Cuando ya hayas creado tu cuenta, desactiva los registros nuevos en Supabase (Authentication → Sign In / Up).

> La interfaz siempre pide una sesión de Supabase. Si solo quieres probar la API sin cuenta, pon
> `CHK_AUTH_REQUIRED=false` en `backend/.env`, reinicia el backend y usa http://127.0.0.1:8000/docs. **Solo en tu
> computadora: apagado el login cualquiera tiene acceso total.**

## 4. Cargar datos

**Datos de demostración (SQLite, sin plataformas):**

```bash
cd backend
uv run python -m app.seed    # datos SINTÉTICOS; se niega a correr si ya hay órdenes
```

**Datos reales:** descomenta en `backend/.env` las credenciales de cada plataforma (nombres en el archivo de
ejemplo; nunca pegues los valores en un chat ni los subas a git) y reinicia el backend. Después, en la
aplicación:

1. **Importar → Sincronizar** TikTok Shop, Walmart y Redo (todas son de **solo lectura**: la aplicación nunca
   escribe en ninguna plataforma).
2. **Aranceles → Cargar landed cost** con los Excel de `doc-xlsx-y-csv/` (reporte por contenedor y lista plana).
   Esto llena el costo (COGS) de cada producto; sin costo, la utilidad aparece inflada.
3. Opcional: **Importar** también acepta CSV de órdenes, publicidad, costos y etiquetas.

**Sincronización automática:** a los ~90 segundos de arrancar, el backend sincroniza de inmediato todas las
plataformas que tengan credenciales y luego repite cada 6 horas. Si estuvo apagado más tiempo que la ventana
normal (14 días), relee todo el hueco desde la última corrida exitosa (hasta 365 días en TikTok Shop, 180 en
TikTok Ads y Walmart), así no se pierden datos. Si la última corrida es de hace menos de 10 minutos (por ejemplo,
una recarga de `uvicorn --reload`), no se repite. Para cargar el historial completo desde la primera venta:
`uv run python -m app.tiktok_backfill` (desde `backend/`). El estado de cada ejecución está en **Alertas → Sincronización automática**. Se apaga con
`CHK_AUTO_SYNC=false` y se ajusta con `CHK_AUTO_SYNC_INTERVAL_MINUTES` y `CHK_AUTO_SYNC_DAYS`.

## 5. Variables de entorno

Todas viven en `backend/.env` (plantilla: `backend/.env.example`, todo comentado). Las únicas del frontend son las
dos `VITE_` de arriba.

| Variable | Qué hace | Por defecto |
|---|---|---|
| `CHK_DATABASE_URL` | Base de datos. Vacía = SQLite local | SQLite |
| `SUPABASE_URL` | Valida los tokens de sesión | — |
| `CHK_AUTH_REQUIRED` | `false` = sin login (solo local) | `true` |
| `CHK_REPORT_TIMEZONE` | Zona horaria de Horas pico | `America/New_York` |
| `CHK_AUTO_SYNC`, `CHK_AUTO_SYNC_INTERVAL_MINUTES`, `CHK_AUTO_SYNC_DAYS` | Sincronización automática | activa, 360, 14 |
| `TTS_*` | TikTok Shop (clave, secreto, tokens) | — |
| `WMT_CLIENT_ID`, `WMT_CLIENT_SECRET` | Walmart Marketplace | — |
| `REDO_STORE_ID`, `REDO_API_KEY` | Redo (costo real de etiquetas) | — |
| `CHK_DIGEST_ENABLED`, `CHK_DIGEST_DAILY_HOUR`, `CHK_DIGEST_WEEKLY_WEEKDAY` | Resumen diario/semanal | apagado, 8, 0 (lunes) |
| `CHK_SMTP_*`, `CHK_SLACK_WEBHOOK_URL`, `CHK_DIGEST_WEBHOOK_URL` | Canales del resumen | — |
| `ANTHROPIC_API_KEY` o `CHK_AI_API_KEY`, `CHK_AI_MODEL`, `CHK_AI_MAX_TOKENS` | Asistente con IA | apagado, `claude-sonnet-5-5`, 1500 |

## 6. Qué hay en la aplicación

| Sección | Para qué sirve |
|---|---|
| **Resumen** | Resumen ejecutivo, Alertas, **Asistente** (explica por qué cambió la utilidad; preguntas con IA opcional), Pronóstico y metas, Estado de resultados (con gastos indirectos) |
| **Rentabilidad** | Pareto ABC, Versus (canal, tienda, producto), Precios (piso rentable y paridad), Aranceles, Promociones |
| **Operación** | Inventario, Reposición, Logística, Devoluciones (con costo real), Horas pico |
| **Dinero** | Flujo de caja (con proyección), Conciliación y fugas |
| **Creadores y tráfico** | Muestras (con decisiones por creador), Creativos, Embudo, LIVE |
| **Catálogo y datos** | Productos, **Gestor de SKU** (fusiona variantes duplicadas), **Calidad de datos** (puntuación y qué corregir), **Notificaciones** (resumen diario/semanal), Costos (COGS), Importar; además **Exportar** (CSV y PDF para el contador) y **Usuarios** si tu rol lo permite |

La barra **Vista** de arriba filtra todas las pantallas por canal y por tienda.

### Funciones que envían datos fuera de la aplicación (apagadas por defecto)

| Función | Qué sale y a dónde | Cómo se activa |
|---|---|---|
| **Resumen diario/semanal** | Ventas, utilidad y productos principales, por correo (SMTP), Slack o un webhook (p. ej. WhatsApp vía Twilio/Make/Zapier) | `CHK_DIGEST_ENABLED=true` y un canal configurado; ver `backend/.env.example` |
| **Asistente con IA** | Las cifras de cada pregunta (ventas, costos, SKU; nunca datos de clientes) a la API de Anthropic | `ANTHROPIC_API_KEY` (o `CHK_AI_API_KEY`) |

Sin esas variables no se envía nada. La explicación “¿por qué cambió la utilidad?” del Asistente funciona siempre,
sin IA y sin salir de tu equipo. En **Notificaciones** puedes previsualizar el resumen y enviar una prueba (pide una
confirmación explícita).

### Gestor de SKU
Si una plataforma manda el mismo producto con SKU distintos (`XMAS8027` y `XMAS-8027`, `-1PK`, variante `E`), el
gestor sugiere las fusiones, mueve ventas, costos y listados al producto maestro y deja un **alias**: las
importaciones y sincronizaciones siguientes con el SKU viejo ya no crean productos duplicados. La fusión es
irreversible (haz una copia antes: ver `docs/DESPLIEGUE.md`).

## 7. Base de datos en Supabase

Las migraciones están en `supabase/migrations/` y se aplican **en orden de nombre** (la 0001 a la 0016). Opciones:

- Con la CLI de Supabase: `supabase link` y `supabase db push`.
- A mano: pega cada archivo, en orden, en el *SQL Editor* de Supabase.

SQLite (desarrollo y pruebas) no usa las migraciones: el backend crea las tablas desde `app/models.py`.

## 8. Pruebas y calidad

```bash
cd backend
uv run pytest                 # unas 250 pruebas, usan SQLite en memoria (no tocan tu base ni envían nada afuera)
uv run ruff check .           # estilo y errores comunes
uv run python -m app.backup create --out backups --keep 14   # copia de seguridad (ver docs/DESPLIEGUE.md)

cd ../frontend
npm run lint                  # oxlint
npm run build                 # revisa tipos (tsc) y compila
```

## 9. Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| La interfaz dice **“Falta configurar VITE_SUPABASE_URL…”** | Crea `frontend/.env.local` con las dos variables y reinicia `npm run dev` |
| Todo responde **401** | La sesión venció o `SUPABASE_URL` del backend no coincide con la del frontend |
| La interfaz carga pero no hay datos / errores de red | ¿Está corriendo el backend en el puerto 8000? Mira la terminal 1 |
| **`WinError 10013`** o **Port 8000 already in use** | Otro programa (o una copia vieja de este proyecto) tiene el puerto. Usa `.\scripts\dev.ps1`, que cierra la copia vieja o elige otro puerto, o corre `.\scripts\stop.ps1` |
| `Set-ExecutionPolicy` / "la ejecución de scripts está deshabilitada" | Usa `powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1` o `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `TikTok Shop 98001021 … downstream server error` | Falla temporal del servidor de TikTok: reintenta en unos minutos (queda registrada en Alertas) |
| Una plataforma aparece **“Sin credenciales”** | Descomenta sus variables en `backend/.env` y reinicia el backend |
| La utilidad parece demasiado alta | Faltan costos: revisa la alerta “productos vendidos sin costo” y carga el landed cost |
| Quiero empezar de cero con SQLite | Borra `backend/chk_local.db` y vuelve a arrancar |

## 10. Más guías

- **[Despliegue, copias de seguridad y CI](DESPLIEGUE.md):** Docker (`docker compose up -d --build`), respaldos
  programados, qué revisa GitHub Actions y la lista antes de publicar en internet.

## 11. Seguridad

- Las plataformas se consultan en **solo lectura**; los conectores nunca crean, cambian ni borran nada allá.
- `.env`, `*.db` y `tts_tokens*.json` están en `.gitignore`: **nunca** los subas a git ni pegues su contenido en chats.
- Si una credencial se expuso, rótala en la plataforma y actualiza `backend/.env`.
- Antes de publicar la aplicación en internet: quita `CHK_AUTH_REQUIRED=false`, desactiva los registros abiertos en
  Supabase y usa un usuario de base de datos con los permisos mínimos.
