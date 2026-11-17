<!-- spec v1.0 aprobado 2026-11-17T06:16:55+00:00 · artefacto art_9164d8a98fbc · sha 783359a0daf4 -->
# SPEC — Mi Tienda Express

**Versión:** v1.0 (borrador v0.4) · **Estado:** Aprobada y congelada

## 1. Objetivo
Ofrecer a tiendas de barrio y pequeños comercios un canal de consulta de productos y recepción de pedidos mediante Telegram, permitiendo una gestión organizada de inventario, pedidos y entregas.

## 2. Contexto
Proyecto final de Ingeniería de Software III (Universidad de Caldas), desarrollado bajo el marco de Spec-Driven Development (SDD).

## 3. Alcance
- Registro y configuración de tiendas
- Gestión de catálogo, inventario y promociones
- Exploración de productos y gestión de carrito
- Gestión de pedidos y estados (ciclo de vida completo)
- Gestión de domicilios y asignación de domiciliarios
- Notificaciones vía Telegram
- Reportes de operación para administradores

## 4. Actores
| ID | Actor | Descripción | Fuente |
|---|---|---|---|
| ACT-01 | Administrador de tienda | Usuario que registra la tienda y gestiona configuración, catálogo, usuarios, permisos y reportes. | 01-problema-mi-tienda-express.md |
| ACT-02 | Empleado o vendedor | Usuario con permisos delegados para gestionar disponibilidad, pedidos y catálogo según su rol. | 01-problema-mi-tienda-express.md |
| ACT-03 | Cliente | Usuario de Telegram que explora el catálogo y realiza pedidos. | 01-problema-mi-tienda-express.md |
| ACT-04 | Domiciliario | Usuario encargado de la entrega de pedidos y actualización de estados de despacho. | 01-problema-mi-tienda-express.md |

## 5. Hechos confirmados
| ID | Hecho | Fuente |
|---|---|---|
| HEC-01 | La interfaz principal es un bot de Telegram con soporte para Mini Apps. | 02-contexto-y-restricciones.md |
| HEC-02 | La lógica de negocio, autenticación y persistencia residen exclusivamente en el backend. | 02-contexto-y-restricciones.md |

## 6. Necesidades de los usuarios
| ID | Actor | Necesidad | Fuente |
|---|---|---|---|
| NEC-01 | Administrador de tienda | Necesito un sistema para organizar mi catálogo y controlar pedidos de forma consistente. | 01-problema-mi-tienda-express.md |
| NEC-02 | Cliente | Necesito explorar productos y realizar pedidos de manera sencilla sin registro previo obligatorio. | 01-problema-mi-tienda-express.md |

## 7. Requisitos funcionales
### RF-001 — Registrar tienda
El sistema debe permitir a un usuario de Telegram registrar una nueva tienda proporcionando nombre, dirección, teléfono y categoría.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-01
- **Fuente:** HU-01

**Criterios de aceptación**
- **AC-001** — *Dado* que el usuario no tiene una tienda registrada, *cuando* el usuario envía los datos de registro (nombre, dirección, teléfono, categoría), *entonces* el sistema crea la tienda y asigna al usuario el rol de Administrador.
- **AC-002** — *Dado* que ya existe una tienda con el mismo nombre y dirección, *cuando* el usuario intenta registrar una tienda con esos mismos datos, *entonces* el sistema rechaza el registro y notifica el error.

### RF-002 — Configurar horarios de atención
El sistema debe permitir al Administrador definir los días y horas de atención de la tienda.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-02
- **Fuente:** HU-02

**Criterios de aceptación**
- **AC-003** — *Dado* que el Administrador accede a la configuración de horarios, *cuando* define los días y rangos horarios de atención, *entonces* el sistema guarda la configuración y la aplica para la recepción de pedidos.

### RF-003 — Configurar modalidades de entrega
El sistema debe permitir al Administrador habilitar recogida en tienda, domicilio y definir el pedido mínimo.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-03
- **Fuente:** HU-03

**Criterios de aceptación**
- **AC-004** — *Dado* que el Administrador está en el panel de configuración, *cuando* selecciona las modalidades de entrega y establece el monto del pedido mínimo, *entonces* el sistema actualiza las condiciones de venta de la tienda.

### RF-004 — Gestionar usuarios de la tienda
El sistema debe permitir al Administrador invitar y desactivar empleados y domiciliarios.

- **Actor:** Administrador de tienda · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-04
- **Fuente:** HU-04

**Criterios de aceptación**
- **AC-005** — *Dado* que el Administrador requiere personal operativo, *cuando* genera un código o enlace de invitación, *entonces* el sistema permite compartir dicho acceso para nuevos empleados o domiciliarios.
- **AC-006** — *Dado* que un usuario tiene acceso activo, *cuando* el Administrador selecciona la opción de desactivar usuario, *entonces* el sistema revoca los permisos de acceso del usuario.

### RF-005 — Asignar permisos a empleados
El sistema debe permitir al Administrador asignar roles y permisos específicos a un empleado registrado.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-05
- **Fuente:** HU-05

**Criterios de aceptación**
- **AC-007** — *Dado* que el Administrador está en el panel de gestión de empleados, *cuando* selecciona un empleado y asigna un permiso específico, *entonces* el sistema guarda la configuración y restringe las acciones del empleado según el rol asignado.

### RF-006 — Gestionar categorías
El sistema debe permitir al Administrador crear, editar y ordenar categorías de productos.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-06
- **Fuente:** HU-06

**Criterios de aceptación**
- **AC-008** — *Dado* que el Administrador desea crear una categoría, *cuando* ingresa un nombre de categoría que no existe en la tienda, *entonces* el sistema crea la categoría exitosamente.
- **AC-009** — *Dado* que el Administrador intenta crear una categoría, *cuando* ingresa un nombre que ya existe en la misma tienda, *entonces* el sistema muestra un mensaje de error y no permite la duplicidad.

### RF-007 — Registrar producto
El sistema debe permitir al Administrador registrar productos con sus atributos completos.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-07
- **Fuente:** HU-07

**Criterios de aceptación**
- **AC-010** — *Dado* que el Administrador registra un producto, *cuando* proporciona nombre, descripción, categoría, unidad, precio mayor a cero y fotografía, *entonces* el sistema guarda el producto en el catálogo.
- **AC-011** — *Dado* que el Administrador intenta registrar un producto, *cuando* el precio es igual o menor a cero, *entonces* el sistema rechaza el registro con un mensaje de error.
- **AC-012** — *Dado* que el Administrador intenta registrar un producto, *cuando* ya existe un producto con el mismo nombre y unidad en la tienda, *entonces* el sistema rechaza el registro por duplicidad.

### RF-008 — Editar y desactivar producto
El sistema debe permitir al Administrador modificar los datos de un producto o cambiar su estado a desactivado.

- **Actor:** Administrador de tienda · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-08
- **Fuente:** HU-08

**Criterios de aceptación**
- **AC-013** — *Dado* que el producto existe en el catálogo, *cuando* el Administrador edita sus atributos, *entonces* el sistema actualiza la información del producto.
- **AC-014** — *Dado* que el producto está activo, *cuando* el Administrador selecciona la opción de desactivar, *entonces* el producto deja de estar disponible para los clientes.

### RF-009 — Configurar modo de inventario
El sistema debe permitir al Administrador definir si un producto utiliza control de existencias numéricas o disponibilidad simplificada (agotado/disponible).

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-09
- **Fuente:** HU-09

**Criterios de aceptación**
- **AC-015** — *Dado* que el Administrador está en la configuración de un producto, *cuando* selecciona el modo de inventario 'numérico', *entonces* el sistema solicita ingresar la cantidad inicial de existencias.
- **AC-016** — *Dado* que el Administrador está en la configuración de un producto, *cuando* selecciona el modo de inventario 'simplificado', *entonces* el sistema desactiva el campo de cantidad numérica y permite alternar entre 'disponible' y 'agotado'.

### RF-010 — Actualizar estado de inventario
El sistema debe permitir al Empleado actualizar las existencias o el estado de disponibilidad de un producto.

- **Actor:** Empleado o vendedor · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-10
- **Fuente:** HU-10

**Criterios de aceptación**
- **AC-017** — *Dado* que el producto está configurado como 'numérico', *cuando* el Empleado ingresa una nueva cantidad, *entonces* el sistema actualiza el stock y recalca la disponibilidad.
- **AC-018** — *Dado* que el producto está configurado como 'simplificado', *cuando* el Empleado cambia el estado a 'agotado', *entonces* el sistema oculta el producto del catálogo de clientes.

### RF-011 — Notificación de alertas de inventario
El sistema debe enviar una alerta al Administrador cuando un producto alcance el umbral mínimo o se agote.

- **Actor:** Administrador de tienda · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-11
- **Fuente:** HU-11

**Criterios de aceptación**
- **AC-019** — *Dado* que un producto tiene configurado un umbral mínimo, *cuando* las existencias caen por debajo de dicho umbral, *entonces* el sistema envía un mensaje de alerta al Administrador por Telegram.

### RF-012 — Crear promoción
El sistema debe permitir al Administrador crear promociones con vigencia y condiciones opcionales.

- **Actor:** Administrador de tienda · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-12
- **Fuente:** HU-12

**Criterios de aceptación**
- **AC-020** — *Dado* que el Administrador crea una promoción, *cuando* define un porcentaje o precio especial con fecha de inicio y fin, *entonces* el sistema aplica el descuento automáticamente durante el periodo definido.
- **AC-021** — *Dado* que el Administrador configura una promoción, *cuando* establece una cantidad mínima o valor mínimo de pedido, *entonces* el sistema solo aplica el descuento si el pedido cumple la condición.

### RF-013 — Gestión de promociones
El Administrador debe poder consultar, editar y desactivar promociones vigentes.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-13
- **Fuente:** HU-13

**Criterios de aceptación**
- **AC-022** — *Dado* que el Administrador está en el menú de gestión de promociones, *cuando* selecciona consultar promociones, *entonces* el sistema muestra la lista de promociones vigentes.
- **AC-023** — *Dado* que existe una promoción vigente, *cuando* el Administrador edita los detalles de la promoción, *entonces* el sistema guarda los cambios y actualiza la vigencia.
- **AC-024** — *Dado* que existe una promoción vigente, *cuando* el Administrador desactiva la promoción, *entonces* la promoción deja de aplicarse en los pedidos.

### RF-014 — Selección de tienda
El Cliente debe poder buscar y seleccionar una tienda para acceder a su catálogo.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-14
- **Fuente:** HU-14

**Criterios de aceptación**
- **AC-025** — *Dado* que el Cliente inicia el bot, *cuando* busca una tienda por nombre o ubicación, *entonces* el sistema muestra una lista de tiendas coincidentes.
- **AC-026** — *Dado* que el Cliente ve la lista de tiendas, *cuando* selecciona una tienda, *entonces* el sistema carga el catálogo de la tienda seleccionada.

### RF-015 — Exploración por categorías
El Cliente debe poder navegar por las categorías de productos de la tienda seleccionada.

- **Actor:** Cliente · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-15
- **Fuente:** HU-15

**Criterios de aceptación**
- **AC-027** — *Dado* que el Cliente está en el catálogo de la tienda, *cuando* solicita ver categorías, *entonces* el sistema despliega la lista de categorías disponibles.
- **AC-028** — *Dado* que el Cliente selecciona una categoría, *cuando* visualiza la categoría, *entonces* el sistema muestra los productos asociados a dicha categoría.

### RF-016 — Búsqueda de productos
El Cliente debe poder buscar productos por nombre dentro de la tienda.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-16
- **Fuente:** HU-16

**Criterios de aceptación**
- **AC-029** — *Dado* que el Cliente está en el catálogo, *cuando* escribe el nombre de un producto, *entonces* el sistema muestra los productos que coinciden con la búsqueda.
- **AC-030** — *Dado* que el Cliente realiza una búsqueda, *cuando* no existen productos que coincidan, *entonces* el sistema muestra un mensaje claro indicando que no hay resultados.

### RF-017 — Visualizar detalle de producto
El sistema debe permitir al Cliente visualizar la información completa de un producto específico.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-17
- **Fuente:** HU-17

**Criterios de aceptación**
- **AC-031** — *Dado* que el Cliente ha seleccionado un producto del catálogo, *cuando* solicita ver el detalle, *entonces* el sistema muestra foto, descripción, precio, promoción vigente y disponibilidad.

### RF-018 — Gestionar carrito de compras
El sistema debe permitir al Cliente agregar, modificar o eliminar productos de su carrito.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-18
- **Fuente:** HU-18

**Criterios de aceptación**
- **AC-032** — *Dado* que el Cliente está visualizando un producto disponible, *cuando* agrega el producto al carrito, *entonces* el sistema actualiza el carrito con el ítem y cantidad.
- **AC-033** — *Dado* que el Cliente tiene productos en el carrito, *cuando* intenta agregar un producto agotado, *entonces* el sistema muestra un mensaje de error y no permite la acción.
- **AC-034** — *Dado* que el Cliente intenta modificar la cantidad de un producto, *cuando* la cantidad solicitada supera las existencias, *entonces* el sistema rechaza la operación y notifica la disponibilidad máxima.

### RF-019 — Confirmar pedido
El sistema debe permitir al Cliente configurar y confirmar su pedido final.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-19
- **Fuente:** HU-19

**Criterios de aceptación**
- **AC-035** — *Dado* que el Cliente ha finalizado la selección de productos, *cuando* inicia el proceso de confirmación, *entonces* el sistema solicita modalidad de entrega, medio de pago y observaciones.
- **AC-036** — *Dado* que el Cliente es nuevo, *cuando* realiza su primer pedido, *entonces* el sistema solicita la autorización de tratamiento de datos personales.
- **AC-037** — *Dado* que el Cliente ha completado los datos de envío y pago, *cuando* solicita ver el resumen, *entonces* el sistema muestra subtotal, descuentos, costo de domicilio y total a pagar.

### RF-020 — Consultar y cancelar pedidos
El sistema debe permitir al Cliente revisar su historial y cancelar pedidos pendientes.

- **Actor:** Cliente · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-20
- **Fuente:** HU-20

**Criterios de aceptación**
- **AC-038** — *Dado* que el Cliente solicita ver sus pedidos, *cuando* accede a la sección de historial, *entonces* el sistema muestra el estado actual y el histórico de pedidos.
- **AC-039** — *Dado* que el Cliente tiene un pedido en estado no confirmado, *cuando* solicita la cancelación, *entonces* el sistema marca el pedido como cancelado.

### RF-021 — Gestión de recepción de pedidos
El sistema debe permitir al empleado visualizar pedidos nuevos y confirmar o rechazar cada uno indicando el motivo.

- **Actor:** Empleado o vendedor · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-21
- **Fuente:** HU-21

**Criterios de aceptación**
- **AC-040** — *Dado* que existe un pedido en estado 'Recibido', *cuando* el empleado selecciona 'Confirmar', *entonces* el estado del pedido cambia a 'Confirmado' y se notifica al cliente.
- **AC-041** — *Dado* que existe un pedido en estado 'Recibido', *cuando* el empleado selecciona 'Rechazar' e ingresa un motivo, *entonces* el estado del pedido cambia a 'Rechazado', se registra el motivo y se notifica al cliente.

### RF-022 — Actualización de estado de preparación
El sistema debe permitir al empleado actualizar el estado de un pedido a 'En preparación' o 'Listo'.

- **Actor:** Empleado o vendedor · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-22
- **Fuente:** HU-22

**Criterios de aceptación**
- **AC-042** — *Dado* que el pedido está en estado 'Confirmado', *cuando* el empleado marca el pedido como 'En preparación', *entonces* el estado del pedido se actualiza a 'En preparación' y se notifica al cliente.
- **AC-043** — *Dado* que el pedido está en estado 'En preparación', *cuando* el empleado marca el pedido como 'Listo', *entonces* el estado del pedido se actualiza a 'Listo' y se notifica al cliente.

### RF-023 — Cancelación de pedido por la tienda
El sistema debe permitir al administrador o empleado cancelar un pedido antes de ser despachado.

- **Actor:** Administrador de tienda · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-23
- **Fuente:** HU-23

**Criterios de aceptación**
- **AC-044** — *Dado* que el pedido no ha sido despachado, *cuando* el usuario autorizado selecciona 'Cancelar' e ingresa un motivo, *entonces* el estado del pedido cambia a 'Cancelado' y se notifica al cliente con el motivo.

### RF-024 — Configuración de zonas y tarifas
El sistema debe permitir al administrador definir zonas geográficas y sus respectivas tarifas de envío.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-24
- **Fuente:** HU-24

**Criterios de aceptación**
- **AC-045** — *Dado* que el administrador accede a la configuración de zonas, *cuando* registra una nueva zona con su tarifa asociada, *entonces* la zona queda disponible para ser seleccionada en futuros pedidos.

### RF-025 — Asignar domiciliario a pedido
El sistema debe permitir al empleado asignar un domiciliario activo a un pedido en estado Listo.

- **Actor:** Empleado o vendedor · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-25
- **Fuente:** HU-25

**Criterios de aceptación**
- **AC-046** — *Dado* que existe un pedido en estado 'Listo' y el domiciliario está activo, *cuando* el empleado selecciona la opción de asignar domiciliario, *entonces* el sistema vincula al domiciliario con el pedido y actualiza el estado.

### RF-026 — Gestión de entregas por domiciliario
El domiciliario debe poder visualizar sus pedidos asignados y actualizar su estado.

- **Actor:** Domiciliario · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-26
- **Fuente:** HU-26

**Criterios de aceptación**
- **AC-047** — *Dado* que el domiciliario tiene pedidos asignados, *cuando* consulta sus entregas pendientes, *entonces* el sistema muestra dirección y datos de contacto del cliente.
- **AC-048** — *Dado* que el domiciliario está en proceso de entrega, *cuando* marca el pedido como 'Despachado' o 'Entregado', *entonces* el sistema actualiza el estado del pedido en la base de datos.
- **AC-049** — *Dado* que ocurre un inconveniente en la entrega, *cuando* el domiciliario reporta una novedad, *entonces* el sistema registra la novedad asociada al pedido.

### RF-027 — Notificaciones de estado al cliente
El sistema debe enviar notificaciones automáticas al cliente ante cambios de estado del pedido.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-27
- **Fuente:** HU-27

**Criterios de aceptación**
- **AC-050** — *Dado* que el pedido cambia de estado, *cuando* el sistema procesa el cambio, *entonces* el cliente recibe un mensaje en Telegram con el nuevo estado.

### RF-028 — Notificaciones internas de pedidos
El sistema debe notificar a empleados y domiciliarios sobre nuevos pedidos o asignaciones.

- **Actor:** Empleado o vendedor · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-28
- **Fuente:** HU-28

**Criterios de aceptación**
- **AC-051** — *Dado* que se registra un nuevo pedido, *cuando* el pedido es confirmado, *entonces* el empleado recibe un aviso en Telegram.
- **AC-052** — *Dado* que un pedido es asignado a un domiciliario, *cuando* la asignación se completa, *entonces* el domiciliario recibe un aviso en Telegram.

### RF-029 — Gestión de datos personales del cliente
El sistema debe permitir al cliente consultar, actualizar o solicitar la eliminación de sus datos personales registrados en la tienda.

- **Actor:** Cliente · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-29
- **Fuente:** HU-29

**Criterios de aceptación**
- **AC-053** — *Dado* que el cliente ha iniciado sesión en el bot, *cuando* selecciona la opción de consultar datos personales, *entonces* el sistema muestra la información almacenada del cliente.
- **AC-054** — *Dado* que el cliente está visualizando sus datos, *cuando* solicita actualizar un campo específico, *entonces* el sistema solicita el nuevo valor y confirma la actualización.
- **AC-055** — *Dado* que el cliente desea dejar de usar el servicio, *cuando* solicita la eliminación de sus datos, *entonces* el sistema marca los datos para anonimización o borrado según política de privacidad.

### RF-030 — Consulta de historial de pedidos
El administrador debe poder filtrar el historial de pedidos de la tienda por rango de fechas y estado actual.

- **Actor:** Administrador de tienda · **Prioridad:** Alta · **Origen:** documento · **Historias:** HU-30
- **Fuente:** HU-30

**Criterios de aceptación**
- **AC-056** — *Dado* que el administrador accede al panel de gestión, *cuando* aplica filtros por fecha y estado, *entonces* el sistema despliega la lista de pedidos que cumplen con los criterios.
- **AC-057** — *Dado* que el administrador selecciona un pedido específico, *cuando* solicita ver la trazabilidad, *entonces* el sistema muestra el historial completo de cambios de estado y fechas asociadas.

### RF-031 — Generación de reportes de gestión
El administrador debe poder visualizar reportes de ventas, productos más solicitados y disponibilidad por periodos definidos.

- **Actor:** Administrador de tienda · **Prioridad:** Media · **Origen:** documento · **Historias:** HU-31
- **Fuente:** HU-31

**Criterios de aceptación**
- **AC-058** — *Dado* que el administrador solicita un reporte, *cuando* selecciona el tipo de reporte (ventas, productos, disponibilidad) y el periodo, *entonces* el sistema genera y muestra el resumen estadístico solicitado.

## 8. Requisitos no funcionales
| ID | Atributo | Descripción | Métrica | Pendiente | Fuente |
|---|---|---|---|---|---|
| RNF-001 | Aislamiento de datos | Protección de datos entre tiendas; el 100% de las operaciones filtran por tienda. | 0 accesos a datos de otra tienda | False | 05-revision-humana-spec-v0.1.md |
| RNF-002 | Tiempo de respuesta | El bot debe responder a las interacciones del usuario. | Máximo 3 segundos en el 95% de las interacciones | False | 05-revision-humana-spec-v0.1.md |
| RNF-003 | Usabilidad | Eficiencia en el proceso de pedido para el cliente. | Máximo 8 interacciones para completar un pedido | False | 05-revision-humana-spec-v0.1.md |
| RNF-004 | Trazabilidad | Los registros de cambios de estado son inmutables. | Conservación mientras exista el pedido | False | 05-revision-humana-spec-v0.1.md |

## 9. Reglas de negocio
| ID | Regla | Fuente |
|---|---|---|
| BR-001 | El usuario que registra la tienda es automáticamente asignado como Administrador. | HU-01 |
| BR-002 | No se permite la duplicidad de tiendas con el mismo nombre y dirección. | HU-01 |
| BR-003 | Fuera del horario de atención configurado, los clientes pueden explorar el catálogo pero no confirmar pedidos. | HU-02 |
| BR-004 | No se permiten categorías duplicadas dentro de una misma tienda. | HU-06 |
| BR-005 | El precio de un producto debe ser estrictamente mayor a cero. | HU-07 |
| BR-006 | No se permiten productos duplicados si coinciden en nombre y unidad de medida dentro de la misma tienda. | HU-07 |
| BR-007 | Un producto en modo simplificado no permite gestión de cantidades numéricas. | HU-09 |
| BR-008 | Las promociones deben tener una fecha de finalización obligatoria. | HU-12 |
| BR-009 | Las promociones solo se aplican si están vigentes. | HU-13 |
| BR-010 | Las promociones no son acumulables. | HU-13 |
| BR-011 | No se permite agregar al carrito productos con stock cero. | HU-18 |
| BR-012 | La cantidad de un producto en el carrito no puede exceder las existencias actuales. | HU-18 |
| BR-013 | Es obligatorio aceptar la política de tratamiento de datos personales en el primer pedido realizado por un cliente. | HU-19 |
| BR-014 | Un pedido solo puede ser rechazado o cancelado si se proporciona un motivo obligatorio. | HU-21, HU-23 |
| BR-015 | La cancelación de un pedido por parte de la tienda solo es permitida si el pedido no ha sido despachado. | HU-23 |
| BR-016 | Si la tienda no tiene habilitada la asignación de domiciliarios, el empleado debe marcar el pedido directamente como Despachado y Entregado. | HU-25 |
| BR-017 | La eliminación de datos personales debe cumplir con la política de retención de datos de la tienda antes de proceder al borrado definitivo. | HU-29 |
| BR-018 | Los reportes de ventas solo deben incluir pedidos con estado 'Entregado' o 'Completado'. | HU-31 |

## 10. Flujos principales y alternativos
### FL-01 — Registro de tienda (principal)
1. Solicitar datos
2. Validar unicidad
3. Crear registro
4. Asignar rol Administrador
*Requisitos:* RF-001

### FL-02 — Registro de producto (principal)
1. El Administrador solicita registrar producto
2. El sistema solicita los datos (nombre, descripción, categoría, unidad, precio, foto)
3. El Administrador ingresa los datos
4. El sistema valida que el precio > 0 y no exista duplicado
5. El sistema confirma el registro
*Requisitos:* RF-007

### FL-03 — Gestión de alertas de stock (principal)
1. Sistema detecta stock <= umbral
2. Sistema verifica configuración de notificaciones
3. Sistema envía mensaje a Administrador
*Requisitos:* RF-011

### FL-04 — Búsqueda de producto sin resultados (excepcion)
1. Cliente ingresa término de búsqueda
2. Sistema consulta inventario
3. Sistema no encuentra coincidencias
4. Sistema muestra mensaje de 'No se encontraron resultados'
*Requisitos:* RF-016

### FL-05 — Flujo de confirmación de pedido (principal)
1. Selección de modalidad de entrega
2. Selección de medio de pago
3. Ingreso de observaciones opcionales
4. Visualización de resumen de costos
5. Aceptación de términos (si es primer pedido)
6. Confirmación final
*Requisitos:* RF-019

### FL-06 — Gestión de ciclo de vida del pedido (principal)
1. Recibir pedido
2. Confirmar o Rechazar
3. Cambiar a En preparación
4. Cambiar a Listo
*Requisitos:* RF-021, RF-022

### FL-07 — Flujo de asignación y entrega (principal)
1. Empleado asigna domiciliario
2. Domiciliario recibe notificación
3. Domiciliario consulta detalles
4. Domiciliario actualiza estado a Despachado/Entregado
5. Cliente recibe notificación de cambio de estado
*Requisitos:* RF-025, RF-026, RF-027, RF-028

### FL-08 — Consulta y actualización de datos personales (principal)
1. Cliente solicita ver perfil
2. Sistema muestra datos
3. Cliente elige editar campo
4. Sistema valida nuevo dato
5. Sistema guarda y confirma
*Requisitos:* RF-029

## 11. Casos límite
| ID | Caso | Requisitos | Tratamiento |
|---|---|---|---|
| CL-01 | Intento de registro con datos duplicados | RF-001 | Bloqueo de registro y mensaje de error al usuario |
| CL-02 | Intento de confirmación de pedido fuera de horario | RF-002 | El sistema deshabilita la acción de confirmar pedido |
| CL-03 | Intento de registro de producto con precio cero o negativo. | RF-007 | Validación de entrada con mensaje de error al usuario. |
| CL-04 | Intento de creación de categoría existente. | RF-006 | Bloqueo de la operación y notificación de duplicidad. |
| CL-05 | Intento de actualizar stock en producto con modo simplificado. | RF-010 | El sistema debe rechazar la operación y notificar que el producto no admite gestión numérica. |
| CL-06 | Intento de aplicar múltiples promociones a un mismo pedido. | RF-013 | El sistema debe rechazar la acumulación y aplicar solo la promoción vigente de mayor beneficio o la primera seleccionada según política de negocio. |
| CL-07 | Intento de compra de producto que se agota mientras el cliente arma el carrito. | RF-018 | El sistema debe validar el stock en tiempo real al momento de la confirmación y notificar al usuario si el producto ya no está disponible. |
| CL-08 | Intento de cancelar un pedido que ya ha sido despachado. | RF-023 | El sistema debe impedir la acción y mostrar un mensaje de error indicando que el pedido ya está en tránsito. |
| CL-09 | Tienda sin módulo de domiciliarios activo | RF-025 | El sistema debe omitir la opción de asignación y permitir el paso directo a estados finales por el empleado. |
| CL-10 | Consulta de historial en un periodo sin pedidos registrados. | RF-030 | El sistema debe informar que no existen pedidos para los criterios seleccionados. |

## 12. Restricciones
| ID | Restricción | Confirmada | Fuente |
|---|---|---|---|
| RES-01 | Telegram como interfaz principal. | Sí | 02-contexto-y-restricciones.md |
| RES-02 | Todos los servicios utilizados deben ser gratuitos. | Sí | 02-contexto-y-restricciones.md |

## 13. Dependencias
| ID | Dependencia | Fuente |
|---|---|---|
| DEP-01 | La integración con Domiciliarios Eje es complementaria y no obligatoria. | 01-problema-mi-tienda-express.md |

## 14. Fuera de alcance
- Pagos en línea y facturación electrónica
- Cálculo de tarifas por distancia o geolocalización
- Integración obligatoria con Domiciliarios Eje
- Calificaciones y reseñas
- Exportación de reportes a archivos externos

## 15. Supuestos
| ID | Supuesto | Motivo |
|---|---|---|
| SUP-01 | El backend será capaz de gestionar la concurrencia de múltiples tiendas de forma aislada. | Necesidad de escalabilidad lógica por tienda. |

## 16. Preguntas abiertas y decisiones pendientes
_Sin elementos._

## 17. Propuestas del agente (no aprobadas)
| ID | Propuesta | Motivo |
|---|---|---|
| PROP-01 | Implementar menú persistente con comandos /start, /catalogo, /mis_pedidos. | Facilitar la navegación del usuario en Telegram. |

## 18. Trazabilidad con las historias de usuario
| Historia | Requisitos | Criterios |
|---|---|---|
| HU-01 | RF-001 | 2 |
| HU-02 | RF-002 | 1 |
| HU-03 | RF-003 | 1 |
| HU-04 | RF-004 | 2 |
| HU-05 | RF-005 | 1 |
| HU-06 | RF-006 | 2 |
| HU-07 | RF-007 | 3 |
| HU-08 | RF-008 | 2 |
| HU-09 | RF-009 | 2 |
| HU-10 | RF-010 | 2 |
| HU-11 | RF-011 | 1 |
| HU-12 | RF-012 | 2 |
| HU-13 | RF-013 | 3 |
| HU-14 | RF-014 | 2 |
| HU-15 | RF-015 | 2 |
| HU-16 | RF-016 | 2 |
| HU-17 | RF-017 | 1 |
| HU-18 | RF-018 | 3 |
| HU-19 | RF-019 | 3 |
| HU-20 | RF-020 | 2 |
| HU-21 | RF-021 | 2 |
| HU-22 | RF-022 | 2 |
| HU-23 | RF-023 | 1 |
| HU-24 | RF-024 | 1 |
| HU-25 | RF-025 | 1 |
| HU-26 | RF-026 | 3 |
| HU-27 | RF-027 | 1 |
| HU-28 | RF-028 | 2 |
| HU-29 | RF-029 | 3 |
| HU-30 | RF-030 | 2 |
| HU-31 | RF-031 | 1 |

## 18b. Trazabilidad de requisitos
| Requisito | Historias | Origen | Fuente | Criterios | Flujos |
|---|---|---|---|---|---|
| RF-001 | HU-01 | documento | HU-01 | AC-001, AC-002 | FL-01 |
| RF-002 | HU-02 | documento | HU-02 | AC-003 | — |
| RF-003 | HU-03 | documento | HU-03 | AC-004 | — |
| RF-004 | HU-04 | documento | HU-04 | AC-005, AC-006 | — |
| RF-005 | HU-05 | documento | HU-05 | AC-007 | — |
| RF-006 | HU-06 | documento | HU-06 | AC-008, AC-009 | — |
| RF-007 | HU-07 | documento | HU-07 | AC-010, AC-011, AC-012 | FL-02 |
| RF-008 | HU-08 | documento | HU-08 | AC-013, AC-014 | — |
| RF-009 | HU-09 | documento | HU-09 | AC-015, AC-016 | — |
| RF-010 | HU-10 | documento | HU-10 | AC-017, AC-018 | — |
| RF-011 | HU-11 | documento | HU-11 | AC-019 | FL-03 |
| RF-012 | HU-12 | documento | HU-12 | AC-020, AC-021 | — |
| RF-013 | HU-13 | documento | HU-13 | AC-022, AC-023, AC-024 | — |
| RF-014 | HU-14 | documento | HU-14 | AC-025, AC-026 | — |
| RF-015 | HU-15 | documento | HU-15 | AC-027, AC-028 | — |
| RF-016 | HU-16 | documento | HU-16 | AC-029, AC-030 | FL-04 |
| RF-017 | HU-17 | documento | HU-17 | AC-031 | — |
| RF-018 | HU-18 | documento | HU-18 | AC-032, AC-033, AC-034 | — |
| RF-019 | HU-19 | documento | HU-19 | AC-035, AC-036, AC-037 | FL-05 |
| RF-020 | HU-20 | documento | HU-20 | AC-038, AC-039 | — |
| RF-021 | HU-21 | documento | HU-21 | AC-040, AC-041 | FL-06 |
| RF-022 | HU-22 | documento | HU-22 | AC-042, AC-043 | FL-06 |
| RF-023 | HU-23 | documento | HU-23 | AC-044 | — |
| RF-024 | HU-24 | documento | HU-24 | AC-045 | — |
| RF-025 | HU-25 | documento | HU-25 | AC-046 | FL-07 |
| RF-026 | HU-26 | documento | HU-26 | AC-047, AC-048, AC-049 | FL-07 |
| RF-027 | HU-27 | documento | HU-27 | AC-050 | FL-07 |
| RF-028 | HU-28 | documento | HU-28 | AC-051, AC-052 | FL-07 |
| RF-029 | HU-29 | documento | HU-29 | AC-053, AC-054, AC-055 | FL-08 |
| RF-030 | HU-30 | documento | HU-30 | AC-056, AC-057 | — |
| RF-031 | HU-31 | documento | HU-31 | AC-058 | — |

## 19. Historial de cambios
- v0.4: SPEC generada por lotes: marco + 8 lotes de historias de usuario.
