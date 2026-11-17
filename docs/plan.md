<!-- plan v1.0 aprobado 2026-11-17T06:42:18+00:00 · artefacto art_e50abd2d5089 · sha f641e068f5f6 -->
# Plan de implementación

Plan de implementación del esqueleto ejecutable para Mi Tienda Express, configurando la infraestructura base de backend (FastAPI) y frontend (React/Vite) con persistencia, seguridad HMAC, integración con Telegram WebApp y estructura modular.

## Secuencia de implementación
1. **TASK-BE-001** — Configuración del proyecto base FastAPI (backend)
2. **TASK-BE-002** — Configuración de persistencia y seguridad base (backend)
3. **TASK-BE-003** — Manejo de errores y validación común (backend)
4. **TASK-BE-004** — Integración Webhook Telegram (backend)
5. **TASK-BE-005** — Modelos de datos y servicio de acceso (backend)
6. **TASK-FE-001** — Configuración del proyecto React + Vite (frontend)
7. **TASK-FE-002** — Layout y cliente HTTP con SDK Telegram (frontend)
8. **TASK-FE-003** — Componentes UI base y estilos (frontend)

## Tareas
### TASK-BE-001 — Configuración del proyecto base FastAPI
**Área:** backend · **Componente:** CMP-11 · **Prioridad:** 1 · **Estimación:** S

Inicialización del proyecto FastAPI, estructura de carpetas, configuración de entorno (.env) y punto de entrada. Endpoint de salud /health. Endpoints técnicos: GET /health.

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** —
- **Archivos sugeridos:** backend/main.py, backend/pyproject.toml, backend/app/core/config.py

**Definición de terminado**
- Servidor inicia sin errores
- Estructura de carpetas según contrato
- Servidor arranca correctamente
- Endpoint /health responde 200

### TASK-BE-002 — Configuración de persistencia y seguridad base
**Área:** backend · **Componente:** CMP-01 · **Prioridad:** 1 · **Estimación:** M

Configuración de SQLAlchemy con PostgreSQL (Neon) y SQLite (dev), middleware de validación HMAC para Telegram.

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** TASK-BE-001
- **Archivos sugeridos:** backend/app/db/session.py, backend/app/core/security.py

**Definición de terminado**
- Conexión a DB verificada
- Middleware de seguridad activo
- Conexión a DB establecida
- Middleware de autenticación HMAC implementado

### TASK-BE-003 — Manejo de errores y validación común
**Área:** backend · **Componente:** CMP-01 · **Prioridad:** 1 · **Estimación:** S

Configuración de manejadores de excepciones globales y esquemas base de respuesta (Pydantic).

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** TASK-BE-001
- **Archivos sugeridos:** backend/app/core/exceptions.py, backend/app/schemas/base.py

**Definición de terminado**
- Manejo de errores consistente
- Validación Pydantic funcional
- Errores 400/422 devuelven JSON estandarizado

### TASK-BE-004 — Integración Webhook Telegram
**Área:** backend · **Componente:** CMP-11 · **Prioridad:** 1 · **Estimación:** M

Integración de python-telegram-bot con FastAPI vía POST /api/v1/telegram/webhook, validando secret y comando /start. Endpoints técnicos: POST /api/v1/telegram/webhook.

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** TASK-BE-001
- **Archivos sugeridos:** backend/app/api/telegram.py, backend/app/services/bot_service.py

**Definición de terminado**
- Webhook validado
- Comando /start funcional
- Webhook recibe mensajes
- Comando /start responde con menú persistente

### TASK-BE-005 — Modelos de datos y servicio de acceso
**Área:** backend · **Componente:** CMP-01 · **Prioridad:** 1 · **Estimación:** M

Modelos SQLAlchemy para tiendas y usuarios, servicio verificar_acceso(usuario, tienda, permiso).

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001, RF-005
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** TASK-BE-002
- **Archivos sugeridos:** backend/app/models/tienda.py, backend/app/services/auth_service.py

**Definición de terminado**
- Modelos migrados
- Pruebas unitarias de acceso pasan
- Tablas creadas
- Verificación de acceso funcional

### TASK-FE-001 — Configuración del proyecto React + Vite
**Área:** frontend · **Componente:** CMP-10 · **Prioridad:** 1 · **Estimación:** S

Inicialización del proyecto frontend, TypeScript, ESLint y estructura de carpetas.

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** —
- **Archivos sugeridos:** frontend/package.json, frontend/vite.config.ts

**Definición de terminado**
- App desplegada localmente
- Proyecto compila
- Estructura según contrato

### TASK-FE-002 — Layout y cliente HTTP con SDK Telegram
**Área:** frontend · **Componente:** CMP-10 · **Prioridad:** 1 · **Estimación:** M

Configuración de layout, navegación, cliente Axios con header Authorization: tma <initData> e integración SDK Telegram WebApp.

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** TASK-FE-001
- **Archivos sugeridos:** frontend/src/services/api.ts, frontend/src/components/Layout.tsx

**Definición de terminado**
- Cliente HTTP configurado
- Layout base funcional
- Cliente HTTP envía initData
- SDK Telegram inicializado

### TASK-FE-003 — Componentes UI base y estilos
**Área:** frontend · **Componente:** CMP-10 · **Prioridad:** 1 · **Estimación:** M

Implementación de componentes base (botones, inputs) con tokens de estilo y estados de carga/error.

- **Historias de usuario:** HU-01
- **Pantallas:** —
- **Requisitos:** RF-001
- **Criterios de aceptación:** —
- **Endpoints:** —
- **Depende de:** TASK-FE-001
- **Archivos sugeridos:** frontend/src/components/ui/Button.tsx, frontend/src/components/ui/Loading.tsx

**Definición de terminado**
- Componentes base disponibles
- Tokens de estilo aplicados
- Componentes de estado funcionales

## Historias de usuario (del equipo, vía SPEC)
| ID | Como | Quiero | Para | Requisitos | Tareas |
|---|---|---|---|---|---|
| HU-01 | Administrador de tienda | registrar una nueva tienda | comenzar a gestionar mi catálogo y pedidos | RF-001 | TASK-BE-001, TASK-BE-002, TASK-BE-003, TASK-BE-004, TASK-BE-005, TASK-FE-001, TASK-FE-002, TASK-FE-003 |

## Hitos
| Hito | Objetivo | Tareas |
|---|---|---|
| Infraestructura Base | Tener el esqueleto ejecutable de backend y frontend listo. | TASK-BE-001, TASK-BE-002, TASK-BE-003, TASK-BE-004, TASK-BE-005, TASK-FE-001, TASK-FE-002, TASK-FE-003 |

## Riesgos y bloqueos
| Riesgo | Mitigación | Tareas |
|---|---|---|
| Arranque en frío de Render | Uso de ping externo | TASK-BE-001 |

**Bloqueos:**
_Ninguno._

## Fuera del plan
- Las HU se implementan una por una con Implementar HU

## Trazabilidad historia → tarea
| Historia | Tareas |
|---|---|
| HU-01 | TASK-BE-001, TASK-BE-002, TASK-BE-003, TASK-BE-004, TASK-BE-005, TASK-FE-001, TASK-FE-002, TASK-FE-003 |

## Trazabilidad requisito → tarea
| Requisito | Tareas |
|---|---|
| RF-001 | TASK-BE-001, TASK-BE-002, TASK-BE-003, TASK-BE-004, TASK-BE-005, TASK-FE-001, TASK-FE-002, TASK-FE-003 |
| RF-005 | TASK-BE-005 |
