# Decisiones de arquitectura complementarias (revisión humana)

> Documento del estudiante (rol de arquitecto revisor). Complementa el Architecture Package v1.0 aprobado (art_f8cb0cfa5943), que quedó incompleto en componentes, modelo de datos, decisiones de diseño y trazabilidad. **No cambia el stack ni el estilo aprobados**: monolito modular API-First, FastAPI + SQLAlchemy, PostgreSQL (Neon) en producción y SQLite en desarrollo, React + Vite + TypeScript para la Mini App, python-telegram-bot por webhook, despliegue en Render. La SPEC vigente es **SPEC v1.0** (revisión humana), que prevalece sobre el artefacto de especificación aprobado en la plataforma.

## 1. Respuesta a la pregunta técnica abierta
- **OPEN-Q-001 (credenciales):** el token del bot, el secret del webhook y la URL de Neon son variables de entorno en Render (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `DATABASE_URL`, `MINIAPP_URL`). En local se leen de `.env`, incluido en `.gitignore`. Se entrega `.env.example` sin valores.

## 2. Componentes completos
Los IDs CMP-01, CMP-06, CMP-08 y CMP-11 se conservan del paquete aprobado; se agregan los faltantes. La referencia "CMP-10" de la trazabilidad aprobada para RF-031 se corrige a CMP-09.

| ID | Componente | Carpeta | Responsabilidad | RF |
|---|---|---|---|---|
| CMP-01 | Tiendas | backend/app/modules/tiendas | Registro, horarios, modalidades, pedido mínimo, zonas y tarifas | RF-001, 002, 003, 024 |
| CMP-02 | Usuarios y permisos | backend/app/modules/usuarios | Invitaciones, roles por tienda, permisos, desactivación, verificación de acceso | RF-004, 005 |
| CMP-03 | Catálogo | backend/app/modules/catalogo | Categorías, productos, búsqueda y detalle | RF-006, 007, 008, 014, 015, 016, 017 |
| CMP-04 | Inventario | backend/app/modules/inventario | Modo de inventario, existencias, disponibilidad, umbrales | RF-009, 010, 011 |
| CMP-05 | Promociones | backend/app/modules/promociones | Reglas de descuento y cálculo de la de mayor beneficio | RF-012, 013 |
| CMP-06 | Pedidos | backend/app/modules/pedidos | Carrito, confirmación, máquina de estados, cancelación, asignación de domiciliario, entregas | RF-018 a RF-023, RF-025, RF-026 |
| CMP-07 | Clientes y privacidad | backend/app/modules/clientes | Datos del cliente, autorización Ley 1581, consulta, actualización y anonimización | RF-019 (datos), RF-029 |
| CMP-08 | Notificaciones | backend/app/modules/notificaciones | Envío de mensajes de Telegram ante eventos | RF-011 (alertas), RF-027, RF-028 |
| CMP-09 | Reportes e historial | backend/app/modules/reportes | Historial filtrado, trazabilidad y reportes | RF-030, 031 |
| CMP-10 | Mini App | frontend | Exploración, carrito y confirmación del cliente | RF-014 a RF-019 |
| CMP-11 | Bot | backend/app/bot | Comandos, menús, conversaciones y webhook; invoca los servicios de los módulos | Todos los RF de bot |

Cada módulo contiene sus `routes`, `services`, `repositories`, `models` y `schemas` siguiendo las capas aprobadas. El bot y la API REST **no contienen lógica de negocio**: ambos llaman a la capa de servicios.

## 3. Bot o Mini App
| Funcionalidad | Canal |
|---|---|
| Registro y configuración de tienda, usuarios, permisos, catálogo, inventario, promociones, zonas | Bot (Administrador / Empleado) |
| Recepción, confirmación, rechazo, preparación, cancelación y asignación de pedidos | Bot (Administrador / Empleado) |
| Entregas y novedades | Bot (Domiciliario) |
| Selección de tienda, exploración, búsqueda, detalle, carrito y confirmación del pedido | Mini App (Cliente), abierta desde el botón del bot |
| Mis pedidos, cancelación y datos personales | Bot (Cliente) |
| Notificaciones, alertas, historial y reportes | Bot (mensajes de texto estructurados) |
| Menú persistente /start, /catalogo, /mis_pedidos (PROP-01) | Bot |

## 4. Autenticación y autorización
- **Bot:** el usuario se identifica por `telegram_id` del update. El webhook valida el header `X-Telegram-Bot-Api-Secret-Token`.
- **Mini App:** cada request envía `initData` en el header `Authorization: tma <initData>`; el backend valida la firma HMAC-SHA256 con el token del bot y que `auth_date` no tenga más de 24 horas.
- **Autorización:** un único servicio `verificar_acceso(usuario, tienda, permiso)` se invoca en cada operación de servicio (RNF-002). Un usuario puede tener roles en varias tiendas (BR-027). Los intentos de acceso a otra tienda se registran (AC-015).

## 5. Decisiones de diseño obligatorias
- **DD-01 Máquina de estados:** las transiciones válidas se definen en un único lugar del servicio de pedidos (tabla de la sección 10b de la SPEC v1.0); cualquier otra transición se rechaza (AC-089).
- **DD-02 Consistencia de existencias:** el cambio de estado a Confirmado o Cancelado y el descuento o reintegro de existencias ocurren en la misma transacción de base de datos, con bloqueo de fila del producto (BR-023).
- **DD-03 Trazabilidad:** cada transición inserta un registro en `historial_estado`; la tabla es solo de inserción, sin endpoints de edición ni borrado (RNF-005).
- **DD-04 Fotos y comprobantes:** se guardan como `file_id` de Telegram, sin almacenamiento propio.
- **DD-05 Expiración del carrito:** se evalúa al acceder al carrito (si `actualizado_en` supera 24 horas, se vacía); no hay tareas programadas, porque el servicio gratuito se duerme (BR-029).
- **DD-06 Revalidación al confirmar:** el servicio recalcula precio, promoción vigente, disponibilidad, horario y pedido mínimo antes de registrar (BR-025).
- **DD-07 Promociones:** un único cálculo devuelve la promoción de mayor beneficio aplicable (BR-013).
- **DD-08 Notificaciones:** los servicios emiten eventos y CMP-08 envía los mensajes; un fallo de envío se registra pero no revierte la operación.
- **DD-09 Confirmaciones (BR-026):** el bot muestra resumen con botones Confirmar / Cancelar antes de toda operación importante.
- **DD-10 Montos:** los valores monetarios se manejan en pesos colombianos como enteros.

## 6. Modelo de datos
| Entidad | Atributos principales | Restricciones |
|---|---|---|
| usuario | id, telegram_id, nombre_telegram, creado_en | telegram_id único |
| tienda | id, nombre, direccion, telefono, categoria, pedido_minimo, recogida_habilitada, domicilio_habilitado, asignacion_domiciliario_habilitada, creado_en | único (nombre, direccion) |
| horario | id, tienda_id, dia_semana, hora_apertura, hora_cierre | apertura < cierre |
| rol_tienda | id, usuario_id, tienda_id, rol (ADMIN, EMPLEADO, DOMICILIARIO), perm_disponibilidad, perm_pedidos, perm_catalogo, activo | único (usuario_id, tienda_id, rol) |
| invitacion | id, tienda_id, codigo, rol, permisos, expira_en, usada_por, usada_en | codigo único; un solo uso; vence a las 24 h |
| categoria | id, tienda_id, nombre, orden | único (tienda_id, nombre sin distinguir mayúsculas) |
| producto | id, tienda_id, categoria_id, nombre, descripcion, unidad, precio, foto_file_id, modo_inventario (EXISTENCIAS, SIMPLE), existencias, disponible, umbral_bajo, activo | único (tienda_id, nombre, unidad); precio > 0 |
| promocion | id, tienda_id, tipo (PORCENTAJE, PRECIO_ESPECIAL), valor, producto_id o categoria_id, inicio, fin, cantidad_minima, valor_minimo_pedido, activa | fin ≥ inicio; porcentaje 1–100 |
| zona | id, tienda_id, nombre, tarifa | único (tienda_id, nombre); tarifa ≥ 0 |
| cliente | id, usuario_id, nombre, telefono, direccion, anonimizado | uno por usuario |
| autorizacion_datos | id, cliente_id, version_texto, aceptada_en | — |
| carrito | id, usuario_id, tienda_id, actualizado_en | único (usuario_id, tienda_id) |
| item_carrito | id, carrito_id, producto_id, cantidad | cantidad > 0 |
| pedido | id, tienda_id, cliente_id, estado, modalidad, zona_id, direccion_entrega, medio_pago, comprobante_file_id, observaciones, subtotal, descuento, costo_domicilio, total, domiciliario_id, motivo, creado_en | estado según máquina de estados |
| item_pedido | id, pedido_id, producto_id, nombre, precio_unitario, cantidad, descuento | copia de precio y nombre al registrar |
| historial_estado | id, pedido_id, estado_anterior, estado_nuevo, usuario_id, motivo, fecha | solo inserción |
| novedad_entrega | id, pedido_id, domiciliario_id, descripcion, fecha | — |
| evento_seguridad | id, usuario_id, tienda_id, accion, fecha | registro de accesos denegados |

Todas las entidades de negocio llevan `tienda_id` (el `tenant_id` del paquete aprobado) y todas las consultas filtran por él (RNF-001).

## 7. API REST principal (Mini App)
| Método y ruta | Uso | RF |
|---|---|---|
| GET /api/v1/tiendas?q= | Buscar tiendas por nombre | RF-014 |
| GET /api/v1/tiendas/{id}/categorias | Categorías | RF-015 |
| GET /api/v1/tiendas/{id}/productos?categoria=&q= | Productos y búsqueda | RF-015, RF-016 |
| GET /api/v1/productos/{id} | Detalle con promoción vigente | RF-017 |
| GET/PUT /api/v1/tiendas/{id}/carrito | Ver y modificar carrito | RF-018 |
| POST /api/v1/tiendas/{id}/pedidos/previsualizar | Revalidar y calcular resumen | RF-019 |
| POST /api/v1/tiendas/{id}/pedidos | Registrar pedido | RF-019 |
| GET/PUT /api/v1/cliente | Datos del cliente y autorización | RF-019, RF-029 |
| POST /api/v1/telegram/webhook | Webhook del bot | Todos los de bot |

Errores: `{ "code": "...", "message": "..." }` con 400, 401, 403, 404, 409 (conflictos de estado o duplicados) y 422 (validación).

## 8. Pantallas de la Mini App
| Pantalla | Contenido | RF |
|---|---|---|
| Tiendas | Buscador y lista de tiendas | RF-014 |
| Catálogo | Categorías, buscador y productos con precio, promoción y estado agotado | RF-015, 016 |
| Detalle | Foto, descripción, precio, promoción, disponibilidad, cantidad | RF-017 |
| Carrito | Ítems, cantidades, subtotal | RF-018 |
| Checkout | Modalidad, zona, datos del cliente, medio de pago, comprobante, observaciones, autorización de datos | RF-019 |
| Resumen | Subtotal, descuentos, domicilio, total y botón de confirmación | RF-019 |

## 9. Pruebas
- Backend: pytest (servicios, máquina de estados, permisos y aislamiento por tienda con pruebas de acceso cruzado por rol, RNF-001).
- Frontend: vitest para la lógica de la Mini App.

## 10. Riesgos adicionales
| Riesgo | Mitigación |
|---|---|
| Arranque en frío de Render (~50 s) | Aceptado en RNF-002; despertar el servicio antes de la demostración. |
| Webhook no disponible mientras el servicio duerme | Telegram reintenta la entrega de updates. |
| Límites de Neon gratuito | Volumen de demostración bajo; índices por tienda_id. |
| Límite de mensajes de Telegram | Envío de notificaciones solo a los destinatarios del evento. |
