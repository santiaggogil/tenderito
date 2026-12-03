# Contrato de API

## Tiendas

### POST /api/v1/tiendas
- **HU**: HU-01
- **Descripción**: Registra una nueva tienda.
- **Auth**: Header Authorization (tma <init_data>)
- **Entrada**: { "nombre": str, "direccion": str, "telefono": str, "categoria": str }
- **Salida**: { "id": int, "nombre": str }
- **Errores**: 400 (Duplicidad), 422 (Validación), 401 (Auth)

### POST /api/v1/tiendas/{tienda_id}/horarios
- **HU**: HU-02
- **Descripción**: Configura los horarios de atención de una tienda.
- **Auth**: Header Authorization (tma <init_data>)
- **Entrada**: { "horarios": [{"dia_semana": int, "apertura": str, "cierre": str}] }
- **Salida**: { "message": str }
- **Errores**: 400 (Horario inválido), 403 (Acceso denegado), 422 (Validación), 401 (Auth)

### POST /api/v1/tiendas/{tienda_id}/modalidades
- **HU**: HU-03
- **Descripción**: Configura las modalidades de entrega y pedido mínimo.
- **Auth**: Header Authorization (tma <init_data>)
- **Entrada**: { "recogida_tienda": bool, "domicilio": bool, "pedido_minimo": float }
- **Salida**: { "message": str }
- **Errores**: 403 (Acceso denegado), 422 (Validación), 401 (Auth)

### POST /api/v1/tiendas/{tienda_id}/zonas
- **HU**: HU-24
- **Descripción**: Registra una nueva zona de envío con su tarifa.
- **Auth**: Header Authorization (tma <init_data>)
- **Entrada**: { "nombre": str, "tarifa": float }
- **Salida**: { "message": str }
- **Errores**: 403 (Acceso denegado), 422 (Validación), 401 (Auth)

### POST /api/v1/tiendas/{tienda_id}/categorias
- **HU**: HU-06
- **Descripción**: Registra una nueva categoría de productos en la tienda.
- **Auth**: Header Authorization (tma <init_data>)
- **Entrada**: { "nombre": str, "orden": int }
- **Salida**: { "message": str }
- **Errores**: 400/409 (Categoría duplicada), 403 (Acceso denegado), 422 (Validación), 401 (Auth)

## Catálogo e inventario (lote 2)

Editar o desactivar productos y configurar el modo de inventario se hace desde el bot, que muestra un resumen y pide confirmación (AC-068).

### GET /api/v1/tiendas/{tienda_id}/categorias
- **HU**: HU-06 (AC-018)
- **Descripción**: Categorías en orden de despliegue (`orden`, luego nombre).
- **Salida**: [{ "id": int, "nombre": str, "orden": int }]

### PUT /api/v1/tiendas/{tienda_id}/categorias/{categoria_id}
- **HU**: HU-06 (AC-017, AC-018)
- **Entrada**: { "nombre"?: str, "orden"?: int ≥ 0 }
- **Salida**: { "id": int, "nombre": str, "orden": int }
- **Errores**: 409 CATEGORIA_DUPLICADA (sin distinguir mayúsculas), 404 CATEGORIA_NO_ENCONTRADA, 403 ACCESS_DENIED

### GET /api/v1/tiendas/{tienda_id}/productos?categoria=
- **HU**: HU-07, HU-10 (catálogo para clientes; solo productos activos)
- **Salida**: [{ "id", "nombre", "descripcion", "categoria_id", "unidad", "precio": int, "foto_file_id", "modo_inventario": "EXISTENCIAS"|"SIMPLE", "existencias": int|null, "disponible": bool }]

### POST /api/v1/tiendas/{tienda_id}/productos
- **HU**: HU-07 (AC-019 a AC-021)
- **Entrada**: { "nombre": str, "descripcion": str, "categoria_id": int, "unidad": str, "precio": int > 0, "foto_file_id": str }
- **Salida**: producto (formato del catálogo), 201
- **Errores**: 422 PRECIO_INVALIDO, 422 FOTO_REQUERIDA, 409 PRODUCTO_DUPLICADO (nombre + unidad), 404 CATEGORIA_NO_ENCONTRADA, 403 ACCESS_DENIED

### PUT /api/v1/tiendas/{tienda_id}/productos/{producto_id}/existencias
- **HU**: HU-10 (AC-026, AC-069, AC-070)
- **Entrada**: { "existencias": int ≥ 0 }
- **Errores**: 403 SIN_PERMISO_DISPONIBILIDAD, 409 PRODUCTO_SIN_CONTROL_EXISTENCIAS (modo SIMPLE), 409 PRODUCTO_INACTIVO, 422 CANTIDAD_INVALIDA

### PUT /api/v1/tiendas/{tienda_id}/productos/{producto_id}/disponibilidad
- **HU**: HU-10 (AC-027, AC-070)
- **Entrada**: { "disponible": bool }
- **Errores**: 403 SIN_PERMISO_DISPONIBILIDAD, 409 PRODUCTO_CONTROLA_EXISTENCIAS (modo EXISTENCIAS), 409 PRODUCTO_INACTIVO

## Flujo del cliente – Mini App (lote 3)

Todas exigen `Authorization: tma <initData>` (firma HMAC de Telegram, máx. 24 h), salvo la foto del producto.
Errores: `{ "code", "message" }`; algunos agregan datos (`problemas`, `cambios`, `resumen`).

### GET /api/v1/tiendas?q=
- **HU**: HU-14 (AC-033, AC-074). Búsqueda por nombre sin distinguir mayúsculas ni tildes.
- **Salida**: [{ "id", "nombre", "direccion", "categoria", "abierta": bool, "mensaje_horario", "cerrada_temporalmente": bool, "motivo_cierre": str|null, "reapertura": str|null }] (lista vacía si no hay coincidencias). AC-114: solo tiendas con horario y al menos un producto activo.
- **Errores**: 422 BUSQUEDA_INVALIDA (término vacío o solo símbolos, CL-07)

### GET /api/v1/tiendas/{tienda_id}
- **HU**: HU-14 (AC-034). Datos para catálogo y checkout.
- **Salida**: { "id", "nombre", "direccion", "telefono", "categoria", "recogida", "domicilio", "pedido_minimo": int, "zonas": [{ "id", "nombre", "tarifa" }], "abierta", "mensaje_horario", "cerrada_temporalmente", "motivo_cierre", "reapertura", "proximo_horario", "horarios": [str], "publicada": bool }. HU-40 / BR-033: con cierre temporal vigente "abierta" es false y "mensaje_horario" trae el motivo y la reapertura. AC-117: "publicada" es false si la tienda aún no aparece en la búsqueda.

### GET /api/v1/tiendas/{tienda_id}/categorias
- **HU**: HU-15 (AC-035, AC-075). En orden de despliegue.
- **Salida**: [{ "id", "nombre", "orden", "tiene_productos": bool }]

### GET /api/v1/tiendas/{tienda_id}/productos?categoria=&q=
- **HU**: HU-15, HU-16 (AC-035, AC-036, AC-037). Solo productos activos; los agotados aparecen con `disponible: false`.
- **Salida**: [{ "id", "tienda_id", "categoria_id", "nombre", "descripcion", "unidad", "precio", "precio_final", "promocion", "modo_inventario", "existencias", "disponible", "agregable", "max_cantidad", "foto_url" }]
- **Errores**: 404 CATEGORIA_NO_ENCONTRADA (categoría de otra tienda), 422 BUSQUEDA_INVALIDA

### GET /api/v1/productos/{producto_id}
- **HU**: HU-17 (AC-038, AC-076). Igual que arriba + "categoria", "mensaje_disponibilidad".
- **Errores**: 404 PRODUCTO_NO_ENCONTRADO (inexistente o inactivo)

### GET /api/v1/productos/{producto_id}/foto  (pública)
- Descarga la foto de Telegram por su file_id (DD-04) y la devuelve como imagen, con caché. Solo productos activos.
- **Errores**: 404 / 503 FOTO_NO_DISPONIBLE

### Carrito (HU-18: AC-039, AC-040, AC-077)
- `GET /api/v1/tiendas/{tienda_id}/carrito`
- `POST /api/v1/tiendas/{tienda_id}/carrito/items` { "producto_id", "cantidad" } — suma a lo que ya había
- `PUT /api/v1/tiendas/{tienda_id}/carrito/items/{producto_id}` { "cantidad" } — 0 quita
- `DELETE /api/v1/tiendas/{tienda_id}/carrito/items/{producto_id}`
- **Salida**: { "tienda_id", "items": [{ "producto_id", "nombre", "unidad", "foto_url", "precio_unitario", "precio_referencia", "cantidad", "subtotal", "descuento", "promocion", "max_cantidad", "problema" }], "cantidad_items", "subtotal", "descuento", "total", "expirado", "mensaje_expirado", "puede_continuar" }
- Un carrito por usuario y tienda; no reserva existencias; se vacía tras 24 h sin modificaciones (evaluado al acceder; `expirado: true` una vez).
- **Errores**: 409 PRODUCTO_AGOTADO, 409 EXISTENCIAS_INSUFICIENTES, 404 PRODUCTO_NO_ENCONTRADO (incluye productos de otra tienda), 404 ITEM_NO_ENCONTRADO, 422 CANTIDAD_INVALIDA, 404 TIENDA_NO_ENCONTRADA

### Asistente del carrito (HU-46, docs/SPEC-v1.3-asistente-carrito.md)
- `GET /api/v1/miniapp/tiendas/{tienda_id}/carrito/sugerencias` (initData)
- **Salida**: { "sugerencias": [{ "producto_id", "nombre", "foto", "precio", "precio_anterior": int|null, "motivo": "comprado_junto"|"oferta"|"habitual", "motivo_texto", "mensaje", "fuente": "ia"|"plantilla" }] } — máximo 3; lista vacía con el carrito vacío o sin candidatos.
- Solo productos activos, disponibles, de la tienda y fuera del carrito (AC-144). Sin IA, con error o timeout: mismos candidatos con plantilla (AC-146). Usa conteos agregados de pedidos de la tienda; nunca datos de otros clientes (AC-148).

### POST /api/v1/tiendas/{tienda_id}/pedidos/previsualizar
- **HU**: HU-19 (AC-041, AC-042, AC-078, AC-080, AC-081, AC-082)
- **Entrada (checkout)**: { "modalidad": "RECOGIDA"|"DOMICILIO", "zona_id"?, "direccion"?, "nombre"?, "telefono"?, "medio_pago": "EFECTIVO"|"TRANSFERENCIA", "observaciones"? } — los datos omitidos se toman de los guardados.
- **Salida**: { "resumen": { "items", "subtotal", "descuento", "costo_domicilio", "total", "modalidad", "medio_pago", "zona" }, "problemas": [{ "code", "message" }], "cambios": [{ "producto_id", "tipo", "antes", "despues", "mensaje" }], "puede_confirmar", "carrito_expirado", "requiere_autorizacion", "texto_autorizacion", "version_autorizacion", "requiere_comprobante", "datos_cliente" }
- Problemas posibles: CARRITO_VACIO, PRODUCTO_NO_DISPONIBLE, MODALIDAD_INVALIDA, MODALIDAD_NO_DISPONIBLE, ZONA_REQUERIDA, ZONA_NO_ENCONTRADA, MEDIO_PAGO_INVALIDO, DATOS_REQUERIDOS, TELEFONO_INVALIDO, TIENDA_CERRADA (con próximo horario), PEDIDO_MINIMO (con valor faltante).

### POST /api/v1/tiendas/{tienda_id}/pedidos
- **HU**: HU-19 (AC-079, AC-083, AC-084)
- **Entrada**: checkout + { "acepta_autorizacion": bool, "esperado": { "items": [{ "producto_id", "cantidad", "precio_unitario", "descuento" }], "costo_domicilio", "total" } } (el resumen que el cliente confirmó)
- **Salida (201)**: { "pedido_id", "estado": "REGISTRADO", "tienda_id", "tienda", "creado_en", "modalidad", "medio_pago", "subtotal", "descuento", "costo_domicilio", "total", "requiere_comprobante", "items", "direccion_entrega", "zona", "observaciones" }
- Revalida todo (DD-06). Crea items con copia de nombre y precio, `historial_estado` (null → REGISTRADO, responsable = cliente) y vacía el carrito. Notifica por el bot al cliente y al administrador/empleados con perm_pedidos (D-24); un fallo de envío no revierte el pedido (DD-08). Con transferencia, el bot pide la foto del comprobante en el chat y guarda su file_id.
- **Errores**: 409 PEDIDO_CAMBIOS (+ "cambios" y "resumen" nuevos: confirmar de nuevo), 409 CARRITO_EXPIRADO, 422 AUTORIZACION_REQUERIDA (no registra y conserva el carrito), 422 RESUMEN_REQUERIDO, y cualquiera de los problemas de previsualizar (409 TIENDA_CERRADA, 422 PEDIDO_MINIMO, …) con la lista completa en "problemas".

### GET / PUT /api/v1/cliente
- **HU**: HU-19 (AC-078, D-13). Datos guardados para precargar y editar.
- **PUT entrada**: { "nombre"?, "telefono"?, "direccion"?, "zona_id"? }
- **Salida**: { "nombre", "telefono", "direccion", "zona_id", "autorizacion_vigente", "version_autorizacion", "texto_autorizacion" }
