# Despliegue: Render (plan gratuito) + PostgreSQL en Neon

Un solo **Web Service** de Render ejecuta el backend FastAPI, el bot de Telegram (por webhook) y sirve
la Mini App compilada en `/app/`. La base de datos es PostgreSQL en **Neon** (plan gratuito).

```
Telegram ──webhook──► https://<servicio>.onrender.com/api/v1/telegram/webhook
Mini App ───────────► https://<servicio>.onrender.com/app/         (frontend/dist servido por FastAPI)
API ────────────────► https://<servicio>.onrender.com/api/v1/...
FastAPI ──SQLAlchemy + psycopg──► Neon (PostgreSQL, SSL)
```

Archivos involucrados:

| Archivo | Para qué |
|---|---|
| `render.yaml` (raíz) | Blueprint: servicio, rootDir, build, start, health check y variables |
| `product/render-build.sh` | Build: instala el backend y compila la Mini App (`frontend/dist`) |
| `product/backend/.env.example` | Variables de entorno documentadas |
| `product/backend/app/core/config.py` | Convierte la URL de Neon al driver psycopg y deriva las URLs públicas |
| `product/backend/app/db/migraciones.py` | Agrega columnas nuevas en bases existentes al arrancar (idempotente) |
| `product/backend/app/api/demo.py` / `scripts/cargar_demo.py` | Carga única de datos de demostración |

---

## 1. Neon (base de datos)

1. Entra a <https://neon.tech> y crea una cuenta (plan **Free**).
2. **Create project**:
   - Nombre: `mi-tienda-express`.
   - PostgreSQL: la versión por defecto.
   - Región: la más cercana a la de Render que elegirás. Recomendado: **AWS US East 2 (Ohio)** con Render
     **Ohio**, o **AWS US West 2 (Oregon)** con Render **Oregon**.
3. En el panel del proyecto abre **Connect** (o *Connection details*):
   - Base de datos: `neondb` · Rol: el que crea Neon.
   - Desactiva **Connection pooling** para copiar la conexión **directa** (el host *no* termina en `-pooler`).
     El backend ya usa su propio pool de conexiones (SQLAlchemy) y así se evitan problemas de
     *prepared statements* con PgBouncer.
   - Copia la cadena completa. Se ve así:

     ```
     postgresql://neondb_owner:XXXX@ep-algo-123456.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require
     ```

   Esa es tu `DATABASE_URL`. **Pégala tal cual**: el backend la convierte sola a `postgresql+psycopg://`
   y conserva `sslmode=require`.
4. No crees tablas: el backend las crea al arrancar (`create_all`) y agrega las columnas nuevas si la
   base ya existía (`asegurar_columnas`).

> Neon suspende el cómputo gratuito tras unos minutos sin uso; la primera consulta después tarda ~1 s.
> El backend usa `pool_pre_ping` y `pool_recycle` para no fallar con conexiones cerradas por Neon.

---

## 2. Preparar los secretos

| Variable | Valor |
|---|---|
| `BOT_TOKEN` | El token de @BotFather (`123456789:AA...`). |
| `TELEGRAM_WEBHOOK_SECRET` | Texto aleatorio con **solo** letras, números, `_` y `-` (regla de Telegram). Genéralo con: `python -c "import secrets;print(secrets.token_urlsafe(32))"` |
| `DATABASE_URL` | La cadena de Neon del paso 1. |
| `GEMINI_API_KEY` | *(Opcional, bloque 5)* Clave gratuita de Google AI Studio: <https://aistudio.google.com/apikey> → **Create API key**. Activa la ficha del producto desde la foto (bot) y el asistente de compra (Mini App). Si no la pones, esas funciones se ocultan y todo sigue funcionando a mano (BR-035). |

Nunca los subas al repositorio: `.gitignore` excluye todos los `.env`.

---

## 3. Render (servicio web)

1. Sube el repositorio a GitHub (puede ser privado). Comprueba que `render.yaml` esté en la raíz.
2. En <https://dashboard.render.com>: **New + → Blueprint** → conecta GitHub → elige el repositorio.
3. Render lee `render.yaml` y propone el servicio **mi-tienda-express** (plan *Free*). Te pedirá las
   variables marcadas `sync: false`:

   | Variable | Qué poner |
   |---|---|
   | `BOT_TOKEN` | token del bot |
   | `DATABASE_URL` | cadena de Neon |
   | `TELEGRAM_WEBHOOK_SECRET` | el secreto generado |
   | `MINIAPP_URL` | `https://<servicio>.onrender.com/app/` — o **déjala vacía** y se deriva de `RENDER_EXTERNAL_URL` |
   | `WEBHOOK_URL` | `https://<servicio>.onrender.com/api/v1/telegram/webhook` — o **vacía** (se deriva) |
   | `GEMINI_API_KEY` | clave de Gemini (opcional; vacía = sin funciones de IA) |
   | `GEMINI_MODEL` | opcional; por defecto `gemini-3.8-flash` (cámbiala si Google retira ese modelo) |

   `DEMO_SEED_TOKEN` la genera Render sola. `PYTHON_VERSION` (3.13.7), `NODE_VERSION` (22.16.0) y
   `ENVIRONMENT=production` ya vienen en el blueprint.

   > `<servicio>` es el subdominio que Render asigna (normalmente `mi-tienda-express`, o con un sufijo si
   > ese nombre está ocupado). Si prefieres escribir las URLs a mano, copia la URL exacta del panel del
   > servicio después del primer despliegue y vuelve a desplegar. Dejarlas vacías evita ese paso.

4. **Apply**. El primer build tarda unos minutos. Lo que hace (según `render.yaml`):

   - `rootDir: product`
   - `buildCommand: bash render-build.sh`
     1. `pip install -r backend/requirements.txt`
     2. Si el entorno no trae `npm`, descarga un Node 22 portable desde nodejs.org solo para el build
        (ver la nota más abajo).
     3. `cd frontend && npm ci && npm run build` → genera `product/frontend/dist`.
   - `startCommand: cd backend && uvicorn main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips "*"`
     (`--proxy-headers` hace que las redirecciones como `/app` → `/app/` usen `https`).
   - `healthCheckPath: /health`

5. Al arrancar, el backend:
   - crea las tablas / agrega columnas faltantes en Neon;
   - registra el **webhook** en `WEBHOOK_URL` con el secreto;
   - configura los comandos (`/start`, `/catalogo`, `/mis_pedidos`) y el **botón de menú "Catálogo"**
     que abre la Mini App.

### Nota: ¿Node en el runtime de Python?

El servicio usa el runtime **Python** de Render. Si su imagen de build trae `npm`, el script lo usa
directamente (con la versión de `NODE_VERSION`). Si no lo trae, `render-build.sh` descarga el binario
oficial de Node (`node-v22.16.0-linux-x64.tar.xz`) a `/tmp/node` y lo pone en el `PATH` solo durante el
build. Es la alternativa más simple: no requiere Docker, un segundo servicio ni versionar `dist/`.
En los logs del build verás `==> Node v22.x / npm 10.x`.

---

## 4. Verificar

1. `https://<servicio>.onrender.com/health` → `{"status":"ok"}`.
2. `https://<servicio>.onrender.com/app/` → página de la Mini App (en un navegador normal dice
   "Abre esta aplicación desde el bot"; es lo esperado, porque necesita la sesión de Telegram).
3. Webhook: abre en el navegador (sin compartir el enlace, lleva el token)
   `https://api.telegram.org/bot<BOT_TOKEN>/getWebhookInfo` y comprueba que `url` sea
   `https://<servicio>.onrender.com/api/v1/telegram/webhook` y que `last_error_message` esté vacío.
4. En Telegram envía `/start` al bot.

---

## 5. Datos de demostración (una sola vez)

Crean la **Tienda Demo Mi Tienda Express**: abierta todos los días (00:00–23:59), recogida y
domicilio, pedido mínimo $15.000, 3 zonas, 4 categorías, 10 productos y una promoción del 10 % en
Lácteos vigente 30 días. Si se intenta cargar de nuevo responde `409 DEMO_YA_CARGADA` y no duplica nada.

1. Averigua tu id numérico de Telegram (por ejemplo con @userinfobot) para quedar como administrador de
   la tienda demo.
2. Copia `DEMO_SEED_TOKEN` del panel de Render (Environment).
3. Ejecuta **una vez**:

   PowerShell:
   ```powershell
   Invoke-RestMethod -Method Post -Uri "https://<servicio>.onrender.com/api/v1/demo/cargar" `
     -Headers @{ "X-Demo-Token" = "<DEMO_SEED_TOKEN>" } `
     -ContentType "application/json" -Body '{"admin_telegram_id": "<tu id de Telegram>"}'
   ```

   bash / curl:
   ```bash
   curl -X POST "https://<servicio>.onrender.com/api/v1/demo/cargar" \
     -H "X-Demo-Token: <DEMO_SEED_TOKEN>" -H "Content-Type: application/json" \
     -d '{"admin_telegram_id": "<tu id de Telegram>"}'
   ```

   Alternativa sin endpoint (desde tu PC, apuntando a Neon):
   ```powershell
   cd product\backend
   $env:DATABASE_URL = "<cadena de Neon>"; $env:ENVIRONMENT = "test"
   ..\..\.venv\Scripts\python -m scripts.cargar_demo <tu id de Telegram>
   ```
4. Opcional: después de cargarla, borra `DEMO_SEED_TOKEN` en Render para deshabilitar el endpoint (404).
5. Los productos demo no tienen foto (la Mini App muestra un ícono). Puedes ponerles una desde el bot:
   Mis tiendas → tienda → 🛒 Productos → producto → 📷 Foto.

---

## 6. Limitaciones del plan gratuito

- **Render Free duerme el servicio tras ~15 min sin tráfico.** El primer mensaje después tarda ~50 s:
  Telegram reintenta el webhook, así que no se pierde. Antes de una demostración abre `/health` para
  despertarlo.
- Cada despliegue/reinicio vuelve a registrar el webhook y el botón de menú (es idempotente).
- No hay disco persistente: no se necesita (datos en Neon, fotos en Telegram como `file_id`).

## 7. Problemas comunes

| Síntoma | Causa / solución |
|---|---|
| Build falla en `npm ci` | Revisa que `product/frontend/package-lock.json` esté en el repositorio. |
| `getWebhookInfo` muestra `403 Forbidden` | `TELEGRAM_WEBHOOK_SECRET` no coincide o tiene caracteres no permitidos; genera uno con `token_urlsafe`, guarda y redepliega. |
| El bot no responde y `getWebhookInfo.url` está vacío | `WEBHOOK_URL` vacía y sin `RENDER_EXTERNAL_URL`: define `WEBHOOK_URL` y redepliega. |
| Error de conexión a la base | Revisa `DATABASE_URL` (incluye `?sslmode=require`) y que el proyecto de Neon esté activo. |
| La Mini App muestra una versión vieja | Cierra y vuelve a abrir la Mini App (Telegram cachea; `index.html` se sirve con `no-cache`). |

## 8. Desarrollo local (sin cambios)

Sigue funcionando igual: `product/backend/.env` con SQLite y un túnel (`cloudflared tunnel --url
http://localhost:8000`) para `MINIAPP_URL` y `WEBHOOK_URL`.
