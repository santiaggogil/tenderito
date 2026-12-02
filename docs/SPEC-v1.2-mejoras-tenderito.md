# SPEC v1.2 — Mejoras de Tenderito (HU-32 a HU-45)

> Extiende la SPEC v1.1 (31 HU, sin cambios). Mismas reglas transversales: verificar_acceso en toda operación de tienda, errores {code, message}, confirmación con resumen en operaciones importantes (BR-026), datos aislados por tienda (RNF-001). Numeración nueva: RF-032 a RF-045, AC-100 en adelante, BR-031 en adelante.

## Reglas de negocio nuevas
| ID | Regla |
|---|---|
| BR-031 | Todo menú y todo aviso indica el rol y la tienda del contexto activo. |
| BR-032 | El contexto de rol elegido se guarda por usuario; si el rol se desactiva, vuelve al rol por defecto. |
| BR-033 | Una tienda en cierre temporal se comporta como fuera de horario: se puede explorar pero no pedir, y muestra el motivo y la fecha de reapertura. |
| BR-034 | Las sugerencias de IA nunca se guardan sin confirmación del usuario y nunca inventan productos que no existan en el catálogo de la tienda. |
| BR-035 | Si el servicio de IA falla o no está configurado, la función se oculta o informa y el flujo manual sigue funcionando. |

## Bloque 1 — Roles y orientación (implementado)
### HU-32 · Bienvenida por perfil (RF-032)
- AC-100: Dado un usuario nuevo, cuando envía /start, entonces ve la bienvenida y tres opciones: comprar, tengo una tienda, trabajo en una tienda.
- AC-101: Dado que elige una opción, entonces ve un tutorial de 3 pasos y un botón que lo lleva a ese flujo.
- AC-102: Dado un usuario existente, cuando envía /start, entonces va directo al menú de su rol activo.
### HU-33 · Indicador y cambio de rol (RF-033)
- AC-103: Todo menú inicia con el rol y la tienda activos.
- AC-104: Dado un usuario con más de un rol, cuando usa "Cambiar de rol" o /rol, entonces elige entre sus roles activos y el menú muestra solo las opciones de ese rol.
- AC-105: El rol elegido persiste entre sesiones; si se desactiva, se usa el rol por defecto (BR-032).
- AC-106: Los avisos indican a qué rol y tienda van dirigidos.
### HU-35 · Ayuda contextual (RF-035)
- AC-107: /ayuda y el botón ❓ explican la pantalla actual según el rol activo, sin interrumpir un flujo en curso.
- AC-108: Los comandos del bot aparecen con descripción en el menú de Telegram.
### HU-45 · Identidad Tenderito (RF-045)
- AC-109: Todo mensaje de error indica qué hacer a continuación.
- AC-110: Los mensajes al cliente incluyen el nombre de la tienda.

## Bloque 2 — Tienda
### HU-34 · Checklist de configuración (RF-034)
Como Administrador, quiero ver qué me falta para abrir mi tienda, para dejarla lista sin perderme.
- AC-111: Dado que el Administrador abre su tienda, entonces ve el porcentaje de avance y la lista: datos básicos, horarios, modalidades, zonas (si hay domicilio), al menos una categoría, al menos un producto activo.
- AC-112: Cada ítem pendiente tiene un botón que abre su configuración; al completarlo, el porcentaje se actualiza.
- AC-113: Al llegar al 100 % se muestra "Tu tienda está lista" con el QR (HU-38).
- AC-114: Mientras la tienda no tenga horario ni productos activos, no aparece en la búsqueda de clientes.
### HU-38 · QR de la tienda (RF-038)
Como Administrador, quiero un QR para mi vitrina, para que los vecinos entren directo a mi catálogo.
- AC-115: El Administrador obtiene una imagen PNG con el QR, el nombre de la tienda y "Escanéame para pedir", lista para imprimir.
- AC-116: El QR abre el bot con un deep link que lleva a la Mini App directamente en el catálogo de esa tienda.
- AC-117: Un enlace de tienda inexistente o inactiva muestra un mensaje claro y la búsqueda de tiendas.
### HU-40 · Cierre temporal (RF-040)
Como Administrador, quiero cerrar mi tienda temporalmente, para no recibir pedidos en vacaciones o imprevistos.
- AC-118: El Administrador activa el cierre con motivo y fecha opcional de reapertura, con confirmación.
- AC-119: Con cierre activo se aplica BR-033 y la Mini App muestra "Cerrada temporalmente" con el motivo.
- AC-120: Al reabrir manualmente o al llegar la fecha de reapertura, la tienda vuelve a recibir pedidos.

## Bloque 3 — Mini App del cliente
### HU-36 · Mini App guiada (RF-036)
- AC-121: El checkout muestra una barra de progreso Carrito → Datos → Resumen.
- AC-122: El acceso al carrito muestra la cantidad de productos en todo momento.
- AC-123: Cada tienda muestra Abierta, Cerrada (con próximo horario) o Cerrada temporalmente.
- AC-124: Las pantallas sin datos (sin resultados, carrito vacío, sin pedidos) explican qué hacer y ofrecen una acción.
### HU-37 · Seguimiento visual del pedido (RF-037)
- AC-125: El cliente ve "Mis pedidos" en la Mini App con el estado actual de cada uno.
- AC-126: El detalle muestra una línea de tiempo con los estados recorridos (fecha y hora) y los pendientes, según la modalidad.
- AC-127: Si el pedido fue rechazado o cancelado, la línea de tiempo lo muestra con el motivo.
- AC-128: La línea de tiempo se actualiza al volver a abrir o al refrescar.
### HU-39 · Volver a pedir (RF-039)
- AC-129: Desde un pedido Entregado, "Volver a pedir" carga sus productos en el carrito de esa tienda.
- AC-130: Los productos inactivos o agotados no se agregan y se informa cuáles; los precios son los vigentes.

## Bloque 4 — Panel de la tienda
### HU-41 · Panel de la tienda en la Mini App (RF-041)
Como Administrador o Empleado con perm_pedidos, quiero un panel visual, para gestionar mi tienda más rápido que por chat.
- AC-131: Acceso desde el bot ("📊 Panel") solo para Administrador o Empleado con perm_pedidos de esa tienda; validación con initData y verificar_acceso.
- AC-132: Indicadores del día: pedidos, ventas entregadas, pedidos pendientes de atender, productos agotados o con existencias bajas.
- AC-133: Tablero de pedidos por estado (Registrado, Confirmado, En preparación, Listo, En camino); cada pedido permite la siguiente acción válida de la máquina de estados, con confirmación y motivo cuando aplique.
- AC-134: Las acciones del panel usan los mismos servicios que el bot (mismas reglas, historial y notificaciones).
### HU-42 · Reporte con gráfica (RF-042)
- AC-135: El reporte del bot incluye una imagen con la gráfica de ventas por día del periodo y los productos más solicitados.
- AC-136: El panel muestra la gráfica de ventas de los últimos 7 días.
- AC-137: Sin datos, se muestra un mensaje en lugar de una gráfica vacía.

## Bloque 5 — Inteligencia artificial (Gemini, plan gratuito)
### HU-43 · Ficha del producto desde la foto (RF-043)
Como Administrador, quiero que al subir la foto se proponga la ficha del producto, para registrar el catálogo más rápido.
- AC-138: Al registrar un producto, después de la foto, el bot ofrece "✨ Sugerir con IA", que propone nombre, descripción, unidad y categoría (de las existentes en la tienda).
- AC-139: El Administrador acepta, edita cada campo o descarta; nada se guarda sin su confirmación (BR-034). El precio siempre lo ingresa el Administrador.
- AC-140: Si la IA falla o no está configurada, se informa y continúa el registro manual (BR-035).
### HU-44 · Asistente de compra (RF-044)
Como Cliente, quiero describir lo que necesito, para que me sugieran productos de la tienda.
- AC-141: En el catálogo de la Mini App, el cliente escribe una necesidad (por ejemplo, "algo para un desayuno") y recibe sugerencias solo de productos activos y disponibles de esa tienda (BR-034).
- AC-142: Cada sugerencia permite agregarla al carrito con un toque.
- AC-143: Si no hay productos relacionados, lo dice; si la IA falla, se informa y el catálogo sigue funcionando (BR-035).

## Requisitos no funcionales nuevos
| ID | Requisito |
|---|---|
| RNF-006 | La clave de IA (GEMINI_API_KEY) solo en variables de entorno; las llamadas tienen tiempo límite de 15 s y no bloquean el bot. |
| RNF-007 | Las funciones de IA respetan los límites del plan gratuito: máximo una sugerencia por acción del usuario. |
