# SPEC v1.3 — Asistente del carrito (HU-46)

> Extiende la SPEC v1.2 (HU-32 a HU-45) sin cambiar ninguna regla de negocio existente. Mismas reglas
> transversales: autenticación con `initData` en la Mini App, errores `{code, message}`, datos aislados por
> tienda (RNF-001). Numeración nueva: RF-046, AC-144 a AC-148.

## HU-46 · Asistente del carrito (RF-046)

**Como** Cliente, **quiero** recibir sugerencias al revisar mi carrito (productos que suelen comprarse
juntos, ofertas vigentes y mis productos habituales) **para** completar mi pedido sin buscar.

### Cómo se calculan (híbrido: datos + IA)

1. **Candidatos con datos reales de la tienda** (siempre, sin IA):
   - **Comprados juntos:** para los productos del carrito, cuántos pedidos de *esa* tienda los traen
     junto con otro producto. Cuentan los pedidos Confirmados en adelante (Confirmado, En preparación,
     Listo, Despachado, Entregado); no cuentan Registrados, Cancelados ni Rechazados. Orden: frecuencia.
   - **En oferta:** productos de la tienda con promoción vigente que mejora su precio (mismo cálculo
     que el catálogo, `promociones_service`), primero los de las categorías presentes en el carrito.
   - **Habituales:** productos de los pedidos anteriores de *ese* cliente en *esa* tienda.
   - Se filtran (activos, disponibles, de la tienda, fuera del carrito), se quitan duplicados (gana el
     primer motivo: comprados juntos > oferta > habitual) y quedan **máximo 8 candidatos**.
2. **Redacción con IA (opcional):** si hay clave de Gemini, se le envían solo los candidatos (id, nombre,
   precio, motivo) y el contenido del carrito; devuelve hasta 3 `{producto_id, mensaje}` (mensaje ≤ 90
   caracteres, tono cercano de tienda de barrio). Los ids que no estén entre los candidatos se descartan.
3. **Contingencia:** sin IA (o si falla) se usan los 3 primeros candidatos con plantilla:
   "Suele llevarse con {X}", "Hoy en oferta", "Sueles llevarlo".

### Criterios de aceptación

- **AC-144 — Solo productos válidos.**
  *Dado* un carrito con productos, *cuando* el cliente pide las sugerencias, *entonces* solo aparecen
  productos activos, disponibles (con existencias o marcados disponibles) y de la misma tienda, y nunca
  un producto que ya está en el carrito.
- **AC-145 — Máximo 3, con motivo, precio y botón.**
  *Dado* que hay candidatos, *cuando* se muestran, *entonces* son máximo 3 y cada uno trae su motivo
  (comprado junto con X / en oferta / sueles llevarlo), su mensaje, su precio (con el precio anterior
  tachado si tiene promoción) y el botón "+ Agregar".
- **AC-146 — Funciona aunque la IA falle.**
  *Dado* que la IA no responde, tarda más de 15 s o no está configurada, *cuando* se piden sugerencias,
  *entonces* se muestran los mismos candidatos con texto de plantilla (`fuente: "plantilla"`), y el
  carrito nunca falla por esta función (en el peor caso no se muestra la tarjeta).
- **AC-147 — Sin tarjeta cuando no aplica.**
  *Dado* un carrito vacío o sin candidatos, *cuando* se abre el carrito, *entonces* la tarjeta no se
  muestra.
- **AC-148 — Privacidad.**
  *Dado* que el cálculo usa pedidos de otros clientes, *cuando* se responde, *entonces* solo se usan
  conteos agregados de los pedidos de esa tienda; la respuesta nunca incluye datos de otros clientes
  (nombres, pedidos, cantidades individuales) ni pedidos de otras tiendas. "Habituales" usa solo los
  pedidos del cliente autenticado.

### Relación con reglas existentes

| Regla | Cómo se cumple |
|---|---|
| BR-034 | La IA solo redacta sobre candidatos calculados por el backend; cualquier id fuera de ellos se descarta. Agregar al carrito usa el mismo flujo de siempre (con sus validaciones de existencias). |
| BR-035 | Sin clave, con error, timeout o JSON inválido: plantillas. La tarjeta es opcional y nunca bloquea el checkout. |
| RNF-006 | La clave de Gemini solo en variables de entorno; llamadas con tiempo límite de 15 s (`ia_service`). |
| RNF-007 | Máximo una consulta de IA por apertura del carrito y por usuario: la Mini App pide las sugerencias al abrir el carrito y tras agregar una sugerencia (no en cada cambio de cantidad), y el backend respeta la espera entre consultas de `ia_service.permitir`; si se pide antes, responde con plantilla sin llamar a la IA. |

### Contrato

`GET /api/v1/miniapp/tiendas/{tienda_id}/carrito/sugerencias` (Authorization: `tma <initData>`)

```json
{
  "sugerencias": [
    {"producto_id": 2, "nombre": "Pan", "foto": "/api/v1/productos/2/foto", "precio": 450, "precio_anterior": 500,
     "motivo": "comprado_junto", "motivo_texto": "Comprado junto con Arroz",
     "mensaje": "Suele llevarse con Arroz", "fuente": "plantilla"}
  ]
}
```

- `motivo`: `comprado_junto` | `oferta` | `habitual`. `precio_anterior`: `null` si no hay promoción.
- `fuente`: `ia` si el mensaje lo redactó Gemini, `plantilla` si no.
- Lista vacía si el carrito está vacío o no hay candidatos.
