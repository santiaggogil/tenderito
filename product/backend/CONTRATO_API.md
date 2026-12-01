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
