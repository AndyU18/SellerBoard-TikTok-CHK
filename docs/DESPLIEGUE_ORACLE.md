# Despliegue completo en Oracle Cloud (Always Free) con HTTPS

Deja CHK Profit (backend + frontend) corriendo 24/7 en una VM gratuita de Oracle, con certificado HTTPS automático.
Complementa [DESPLIEGUE.md](DESPLIEGUE.md) (Docker local, copias de seguridad). Tiempo estimado: 1 a 2 horas la primera vez.

> La consola de Oracle cambia de nombres y de lugar con frecuencia. Si un botón no está donde dice la guía, busca el
> nombre equivalente. Los límites del plan gratuito conviene confirmarlos en https://www.oracle.com/cloud/free/

**Qué se instala en la VM** (todo con `docker-compose.prod.yml`): el backend (FastAPI), el frontend (nginx) y **Caddy**,
que es la única puerta de entrada pública y saca el certificado HTTPS solo. La base de datos y el inicio de sesión
siguen en **Supabase**; no se instala Postgres en la VM.

## Parte 1. Lo que haces tú en el navegador

### 1. Cuenta de Oracle Cloud
1. Entra a https://www.oracle.com/cloud/free/ y pulsa **Start for free**.
2. Regístrate con tu correo. Pide una tarjeta para verificar identidad; en una cuenta Always Free no debería cobrar si
   te quedas dentro de los recursos gratuitos.
3. **Home region (región base):** no se puede cambiar después. Elige una cercana a ti en Estados Unidos
   (por ejemplo Ashburn o Phoenix). Si luego no hay capacidad gratis de VM en esa región, toca reintentar más tarde.

### 2. Crear la VM
1. Menú ☰ → **Compute → Instances → Create instance**.
2. **Name:** `chk-profit`.
3. **Image:** *Change image* → **Canonical Ubuntu 24.04** (o 22.04).
4. **Shape:** *Change shape* → **Ampere** → **VM.Standard.A1.Flex** con **2 OCPU y 12 GB de memoria** (dentro del
   gratuito). Si no aparece o dice *Out of capacity*, prueba otra vez más tarde o con otro dominio de disponibilidad
   (*Availability domain*). Plan B: **VM.Standard.E2.1.Micro** (1 GB de RAM; funciona, pero la compilación va lenta y el
   script crea swap para ayudar).
5. **Networking:** deja la red por defecto y marca **Assign a public IPv4 address**.
6. **Add SSH keys:** elige **Generate a key pair for me** y descarga la **llave privada** (`.key`). Guárdala en un lugar
   seguro, por ejemplo `C:\Users\usuario\.ssh\oracle-chk.key`. Sin ella no puedes entrar. **No la subas al repo ni la
   compartas.**
7. **Boot volume:** 50 GB está bien (el gratuito incluye hasta 200 GB en total).
8. Pulsa **Create**. Cuando el estado sea **Running**, copia la **Public IP address**.

### 3. Abrir los puertos 80 y 443 en la red de Oracle
1. En la página de la instancia: **Networking → Subnet** (enlace) → **Security Lists** → la lista *Default*.
2. **Add Ingress Rules** (dos reglas):
   - Source CIDR `0.0.0.0/0`, IP Protocol **TCP**, Destination Port Range **80**.
   - Source CIDR `0.0.0.0/0`, IP Protocol **TCP**, Destination Port Range **443**.
3. El puerto 22 (SSH) ya viene abierto.

### 4. Un nombre gratis para tener HTTPS (DuckDNS)
Sin un nombre de dominio, solo funciona `http://IP`. Los redireccionamientos de TikTok casi siempre exigen HTTPS, así que
conviene un nombre.
1. Entra a https://www.duckdns.org e inicia sesión.
2. Crea un subdominio, por ejemplo `chk-profit` → quedará `chk-profit.duckdns.org`.
3. En el campo **current ip** pon la IP pública de la VM y pulsa **update ip**.

## Parte 2. Lo que haces tú en tu PC

### 5. Preparar la llave SSH (Windows)
La llave debe ser legible solo por ti, o `ssh` la rechaza. En PowerShell:
```powershell
$key = "C:\Users\usuario\.ssh\oracle-chk.key"
icacls $key /inheritance:r
icacls $key /grant:r "$($env:USERNAME):(R)"
```
Prueba la conexión (acepta la huella con `yes`; sal con `exit`):
```powershell
ssh -i $key ubuntu@IP-DE-LA-VM
```

### 6. Llenar los archivos de variables (sin compartirlos con nadie)
En la raíz del proyecto:
1. `backend\.env`: el que ya usas, con tus credenciales. Plantilla: `backend\.env.example`. Para producción necesitas al
   menos `CHK_DATABASE_URL` (Supabase, *Session pooler* puerto 5432) y `SUPABASE_URL`. **No definas
   `CHK_AUTH_REQUIRED`** (por defecto exige sesión).
2. `.env` (raíz): copia `.env.example` a `.env` y completa:
   ```
   VITE_SUPABASE_URL=https://TU-PROYECTO.supabase.co
   VITE_SUPABASE_PUBLISHABLE_KEY=la-clave-publishable
   SITE_ADDRESS=chk-profit.duckdns.org
   ```
   Usa solo la clave **publishable**; nunca la secreta (va dentro del JavaScript del navegador).
3. Si aún no tienes el nombre de DuckDNS, deja `SITE_ADDRESS=:80` y entra por `http://IP`. Después lo cambias y vuelves
   a desplegar.

> Estos `.env` están en `.gitignore`. Nunca los subas a Git. El script los copia a la VM con permisos 600 y no
> imprime su contenido.

### 7. Desplegar
Desde la raíz del proyecto, **la primera vez** (instala Docker, abre el firewall de la VM y crea swap):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\deploy-oracle.ps1 -HostName IP-DE-LA-VM -KeyPath C:\Users\usuario\.ssh\oracle-chk.key -Setup
```
Tarda varios minutos (compila las imágenes). Al final debe decir `OK: la API responde (200)`.

**Para actualizar después** (cambios de código o de `.env`), el mismo comando **sin** `-Setup`.

Abre `https://chk-profit.duckdns.org`. La primera vez Caddy tarda unos segundos en obtener el certificado.

## Parte 3. Ajustes en otros servicios (después del primer despliegue)

1. **Supabase → Authentication → URL Configuration:** *Site URL* = `https://chk-profit.duckdns.org`, y agrega esa URL a
   *Redirect URLs*. Desactiva los registros nuevos cuando ya tengas tu cuenta.
2. **TikTok (portal de desarrolladores):** en tus apps, registra la URL de redirección nueva y pon la misma en
   `TIKTOK_ORGANIC_REDIRECT_URI` y `TIKTOK_ORGANIC_PROD_REDIRECT_URI` de `backend\.env`. Después vuelve a desplegar.
3. **Tokens de TikTok:** los tokens renovados viven en el volumen `chk_data` de la VM. Si ya tenías tokens en tu PC, tendrás
   que autorizar de nuevo desde la app desplegada (los refresh tokens rotan; no copies archivos entre entornos).

## Operación del día a día

Entra con `ssh -i LLAVE ubuntu@IP` y, dentro, `cd ~/chk`:

| Tarea | Comando |
|---|---|
| Ver estado | `sudo docker compose -f docker-compose.prod.yml ps` |
| Logs del backend | `sudo docker compose -f docker-compose.prod.yml logs -f --tail 100 backend` |
| Reiniciar todo | `sudo docker compose -f docker-compose.prod.yml restart` |
| Apagar | `sudo docker compose -f docker-compose.prod.yml down` (los volúmenes se conservan) |

- **Copias de seguridad:** ver [DESPLIEGUE.md](DESPLIEGUE.md) §2. El volumen `chk_data` guarda los tokens y las copias; los
  datos de negocio están en Supabase.
- **Actualizaciones del sistema:** de vez en cuando `sudo apt update && sudo apt upgrade -y` y reiniciar la VM.
- **Cuenta gratuita:** Oracle puede recuperar VMs gratuitas que estén inactivas durante mucho tiempo. Mantén la app en uso
  y revisa los correos de Oracle.

## Si algo falla

| Síntoma | Qué revisar |
|---|---|
| `Out of capacity` al crear la VM | Reintentar más tarde, otro *availability domain*, o la forma E2.1.Micro |
| `ssh` dice *UNPROTECTED PRIVATE KEY* | Repite el paso 5 (permisos de la llave) |
| `http://IP` no abre | Puertos 80/443 en la *Security List* (paso 3); el script ya abre el firewall interno |
| HTTPS no emite certificado | El nombre de DuckDNS debe apuntar a la IP de la VM; revisa `logs caddy` |
| La API responde 502/503 | Mira `logs backend`: casi siempre falta una variable en `backend\.env` |
| La compilación se queda sin memoria | Usa la forma A1.Flex (12 GB) o espera: el script ya crea 2 GB de swap |

## Lista de verificación antes de abrir al equipo
- [ ] `CHK_AUTH_REQUIRED` **sin** definir y registros abiertos desactivados en Supabase.
- [ ] La *Site URL* de Supabase y las redirecciones de TikTok apuntan al dominio nuevo.
- [ ] `https://tu-dominio/api/health` responde.
- [ ] Probaste iniciar sesión y una sincronización.
