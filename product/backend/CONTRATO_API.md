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
