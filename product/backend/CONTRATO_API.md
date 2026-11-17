# Contrato de API

## Tiendas

### POST /api/v1/tiendas
- **HU**: HU-01
- **Descripción**: Registra una nueva tienda.
- **Auth**: Header Authorization (tma <init_data>)
- **Entrada**: { "nombre": str, "direccion": str, "telefono": str, "categoria": str }
- **Salida**: { "id": int, "nombre": str }
- **Errores**: 400 (Duplicidad), 422 (Validación), 401 (Auth)