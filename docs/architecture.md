<!-- architecture v1.0 aprobado 2026-11-17T06:30:55+00:00 · artefacto art_f8cb0cfa5943 · sha 198f5ffe8a9c -->
# Architecture Package — Mi Tienda Express

## 1. Architecture Drivers
| Driver | Prioridad | Evidencia en la SPEC |
| :--- | :--- | :--- |
| Telegram como interfaz principal | Alta | RES-01 |
| Aislamiento de datos por tienda | Alta | RNF-001 |
| Independencia de servicios gratuitos | Alta | RES-02 |
| Trazabilidad inmutable | Alta | RNF-004 |

## 2. Restricciones
- Uso de servicios con capa gratuita (Render, Neon).
- Integración obligatoria con Telegram Bot API.
- Aislamiento de datos multi-tenant (por tienda).
- Validación de seguridad basada en Telegram Mini Apps (HMAC).

## 3. Atributos de Calidad Relevantes
- **Disponibilidad:** Mitigación de arranque en frío en servicios gratuitos.
- **Seguridad:** Validación estricta de origen de datos (initData).
- **Escalabilidad:** Aislamiento de datos para permitir crecimiento por tienda.
- **Trazabilidad:** Registro inmutable de estados de pedidos.

## 4. Alternativas Consideradas
### Monolito Modular (Seleccionada)
Estructura lógica separada por dominios (tiendas, pedidos, catálogo) dentro de un mismo despliegue. Facilita el despliegue en servicios gratuitos manteniendo el orden.
### Microservicios
Despliegue independiente por cada componente. Descartado por complejidad operativa y costos de infraestructura en planes gratuitos.
### Arquitectura Hexagonal (Pura)
Separación estricta de puertos y adaptadores. Se adoptará parcialmente en la organización de capas (servicios/repositorios) sin llegar a la sobreingeniería de micro-módulos innecesarios.

## 5. Matriz de Decisión
| Criterio | Monolito Modular | Microservicios | Hexagonal |
| :--- | :--- | :--- | :--- |
| Costo (Gratuito) | Alto (Favorable) | Bajo | Medio |
| Mantenibilidad | Alta | Media | Alta |
| Complejidad Despliegue | Baja | Muy Alta | Media |

## 6. Arquitectura Seleccionada
Monolito Modular con enfoque API-First. El backend gestiona la lógica de negocio y expone endpoints REST, mientras que el frontend (Mini App) consume estos servicios.

## 7. Diagrama Conceptual
```mermaid
flowchart TD
    User((Usuario)) -->|Telegram| Bot[Telegram Bot API]
    Bot -->|Webhook| Backend[Backend Monolito]
    Frontend[React Mini App] -->|API REST| Backend
    Backend -->|Persistencia| DB[(PostgreSQL - Neon)]
    subgraph Backend
        CMP01[Gestión Tiendas]
        CMP06[Pedidos]
        CMP11[Bot Handler]
    end
```

## 8. Componentes y Responsabilidades
- **CMP-01 Gestión de Tiendas:** Registro y configuración.
- **CMP-06 Pedidos:** Ciclo de vida y trazabilidad.
- **CMP-11 Bot:** Manejadores conversacionales y webhooks.
- **CMP-08 Notificaciones:** Envío vía Telegram.

## 9. Integraciones
- **INT-01 Telegram Bot API:** Tipo externo, requiere credenciales, estado pendiente.

## 10. Architecture Decision Record (ADR)
### ADR-002: Persistencia en Producción
- **Estado:** Propuesta
- **Contexto:** Render borra el disco local al reiniciar.
- **Problema:** ¿Cómo persistir datos?
- **Alternativas:** SQLite, PostgreSQL, MongoDB.
- **Decisión:** Usar PostgreSQL en Neon para producción y SQLite para desarrollo.
- **Justificación:** Neon es gratuito y PostgreSQL es robusto.
- **Consecuencias positivas:** Persistencia real, SQLAlchemy compatible.
- **Consecuencias negativas:** Configuración de entorno.
- **Supuestos:** Neon tiene plan gratuito.
- **Evidencia:** RES-02.

### ADR-003: Hosting
- **Estado:** Propuesta
- **Contexto:** Necesidad de un servicio web gratuito.
- **Problema:** ¿Dónde desplegar?
- **Alternativas:** Railway, Heroku, Render.
- **Decisión:** Render Web Service.
- **Justificación:** Plan gratuito suficiente para el bot.
- **Consecuencias positivas:** Costo cero.
- **Consecuencias negativas:** Arranque en frío.
- **Supuestos:** Render soporta FastAPI.
- **Evidencia:** RES-02.

### ADR-004: Autenticación
- **Estado:** Propuesta
- **Contexto:** Telegram Mini Apps.
- **Problema:** ¿Cómo validar al usuario?
- **Alternativas:** JWT, Session Cookies, HMAC.
- **Decisión:** Validación de initData mediante HMAC.
- **Justificación:** Seguridad nativa de Telegram.
- **Consecuencias positivas:** Sin estado en frontend.
- **Consecuencias negativas:** Complejidad de validación.
- **Supuestos:** Token del bot disponible.
- **Evidencia:** RES-04.

### ADR-005: Framework Frontend
- **Estado:** Propuesta
- **Contexto:** Mini Apps.
- **Problema:** ¿Qué framework usar?
- **Alternativas:** Vue, Angular, React.
- **Decisión:** React + Vite.
- **Justificación:** Ecosistema amplio para Telegram.
- **Consecuencias positivas:** Reutilización.
- **Consecuencias negativas:** Bundle size.
- **Supuestos:** Soporte de Vite.
- **Evidencia:** RES-02.

## 11. Decisiones de Diseño
- Uso de Pydantic para validación de esquemas en backend.
- Uso de Zod para validación en frontend.
- Filtro `tenant_id` obligatorio en todas las consultas a base de datos.

## 12. Patrones de Diseño Potenciales
- **Repository Pattern:** Para abstraer el acceso a datos.
- **Service Layer:** Para centralizar la lógica de negocio.

## 13. Riesgos Técnicos
- Arranque en frío de Render (mitigación: ping externo).
- Límites de Neon gratuito (mitigación: optimización de queries).
- Límite de mensajes Telegram (mitigación: batching).

## 14. Supuestos
- El plan gratuito de Render es suficiente para el bot.

## 15. Preguntas Técnicas Abiertas
- **OPEN-Q-001:** ¿Cómo se gestionarán las credenciales del bot de Telegram de forma segura en el entorno de producción de Render? (Bloqueante).

## 16. Trazabilidad
- **RF-001:** CMP-01, ADR-002.
- **RF-031:** CMP-10, ADR-002.

## 17. Resumen para el Equipo
Se propone una arquitectura de monolito modular para optimizar costos y mantenibilidad. Se requiere validación del equipo sobre la estrategia de despliegue en Render y la gestión de secretos. ¿Se aprueban los ADRs propuestos?

---

# Anexo — Contrato técnico para implementación

_Generado a partir de la salida estructurada del agente. Planning, Coding y QA usan este contrato._

**Estilo seleccionado:** Monolito Modular con API-First

**Perfil de ejecución:** `python-fastapi-react-vite` — Stack completo para backend y Mini Apps.

| Capa | Tecnología propuesta |
|---|---|
| Backend | FastAPI, SQLAlchemy, PostgreSQL |
| Frontend | React, Vite, TypeScript |
| Persistencia | PostgreSQL |
| Pruebas | pytest |
| Otros | python-telegram-bot |

## Estructura del producto
| Raíz | Ruta |
|---|---|
| backend | backend |
| frontend | frontend |
| pruebas | backend/tests |

| Ruta | Propósito | Componente |
|---|---|---|
| backend/app/modules/tiendas | Gestión de tiendas | CMP-01 |
| backend/app/modules/pedidos | Ciclo de vida | CMP-06 |

## Contrato de API
_Sin elementos._

## Modelo de datos
## Integraciones
| ID | Nombre | Tipo | Componente | Estado | Descripción |
|---|---|---|---|---|---|
| INT-01 | Telegram Bot API | externo | CMP-11 | requiere_credenciales | Webhook |

## Seguridad
- Validación HMAC en cada request
- Filtro tenant_id en cada query

## Convenciones
- Rutas: /api/v1/<recurso>
- Errores: 400/422 con JSON {code, message}
- Auth: Header Authorization con initData
- Validación: Pydantic en backend, Zod en frontend
- Arquitectura base: los endpoints, pantallas, campos y validaciones de cada HU los define Coding al implementar la HU, siguiendo estas convenciones, y los registra en el contrato vivo.

## Despliegue
Render Web Service + Neon DB

## Capas del backend
| Capa | Carpeta | Responsabilidad |
|---|---|---|
| rutas | backend/app/api | Endpoints |
| servicios | backend/app/services | Lógica |
| repositorios | backend/app/db | Acceso datos |
| modelos | backend/app/models | Entidades |
| esquemas | backend/app/schemas | DTOs |

## Frontend
**Framework:** React + Vite — Estándar para Mini Apps

| Carpeta | Propósito |
|---|---|
| frontend/src/pages | Vistas |
| frontend/src/components | UI |
| frontend/src/services | API |

### Pantallas
_Sin elementos._

### Componentes
_Sin elementos._

### Validaciones de formularios
_Sin elementos._

### Estilos (tokens de diseño)
| Token | Valor | Uso |
|---|---|---|
| primary | #0088cc | Botones |

**Estado compartido:** Context API

**Sesión:** initData validado por backend
