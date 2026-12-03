// Cliente de la API REST /api/v1. Cada petición envía `Authorization: tma <initData>`;
// el backend valida la firma HMAC de Telegram (sección 4 del documento 06).
import { initData } from "./telegram";

export interface Tienda {
  id: number;
  nombre: string;
  direccion: string;
  categoria: string;
  abierta: boolean;
  mensaje_horario: string;
  /** HU-40 / AC-119: cierre temporal con motivo y fecha de reapertura (BR-033). */
  cerrada_temporalmente?: boolean;
  motivo_cierre?: string | null;
  reapertura?: string | null;
  /** AC-123: "hoy de 08:00 a 18:00" cuando está cerrada por horario. */
  proximo_horario?: string | null;
}

export interface Zona {
  id: number;
  nombre: string;
  tarifa: number;
}

export interface TiendaInfo extends Tienda {
  telefono: string;
  recogida: boolean;
  domicilio: boolean;
  pedido_minimo: number;
  zonas: Zona[];
  proximo_horario: string | null;
  horarios: string[];
  /** AC-114 / AC-117: false si la tienda aún no tiene horario y productos activos. */
  publicada?: boolean;
  /** HU-44: la tienda tiene el asistente de compra con IA activo (sin clave se oculta, BR-035). */
  asistente?: boolean;
}

/** HU-46: sugerencia del asistente del carrito (docs/SPEC-v1.3-asistente-carrito.md). */
export interface SugerenciaCarrito {
  producto_id: number;
  nombre: string;
  foto: string;
  precio: number;
  precio_anterior: number | null;
  motivo: "comprado_junto" | "oferta" | "habitual";
  motivo_texto: string;
  mensaje: string;
  fuente: "ia" | "plantilla";
}

export interface RespuestaAsistente {
  explicacion: string;
  productos: Producto[];
  sin_coincidencias: boolean;
}

export interface Categoria {
  id: number;
  nombre: string;
  orden: number;
  tiene_productos: boolean;
}

export interface Producto {
  id: number;
  tienda_id: number;
  categoria_id: number;
  nombre: string;
  descripcion: string;
  unidad: string;
  precio: number;
  precio_final: number;
  promocion: string | null;
  /** Promociones vigentes del producto, incluidas las que tienen condiciones (lote 6). */
  promociones?: string[];
  disponible: boolean;
  agregable: boolean;
  max_cantidad: number | null;
  existencias: number | null;
  foto_url: string;
  categoria?: string | null;
  mensaje_disponibilidad?: string | null;
}

export interface ItemCarrito {
  producto_id: number;
  nombre: string;
  unidad: string;
  foto_url: string;
  precio_unitario: number;
  precio_referencia: number;
  cantidad: number;
  subtotal: number;
  descuento: number;
  promocion: string | null;
  max_cantidad: number | null;
  problema: string | null;
}

export interface Carrito {
  tienda_id: number;
  items: ItemCarrito[];
  cantidad_items: number;
  subtotal: number;
  descuento: number;
  total: number;
  expirado: boolean;
  puede_continuar: boolean;
  mensaje_expirado: string | null;
}

export type Modalidad = "RECOGIDA" | "DOMICILIO";
export type MedioPago = "EFECTIVO" | "TRANSFERENCIA";

export interface Checkout {
  modalidad: Modalidad;
  zona_id: number | null;
  direccion: string;
  nombre: string;
  telefono: string;
  medio_pago: MedioPago;
  observaciones: string;
}

export interface LineaResumen {
  producto_id: number;
  nombre: string;
  unidad: string;
  cantidad: number;
  precio_unitario: number;
  descuento: number;
  promocion: string | null;
  subtotal: number;
  problema: string | null;
}

export interface Resumen {
  items: LineaResumen[];
  subtotal: number;
  descuento: number;
  costo_domicilio: number;
  total: number;
  modalidad: string;
  medio_pago: string;
  zona: Zona | null;
}

export interface Aviso {
  code: string;
  message: string;
}

export interface Cambio {
  producto_id: number | null;
  tipo: "PRECIO" | "PROMOCION" | "DISPONIBILIDAD" | "CARRITO" | "DOMICILIO" | "TOTAL";
  antes: number | null;
  despues: number | null;
  mensaje: string;
}

export interface Previsualizacion {
  resumen: Resumen;
  problemas: Aviso[];
  cambios: Cambio[];
  puede_confirmar: boolean;
  carrito_expirado: boolean;
  requiere_autorizacion: boolean;
  texto_autorizacion: string | null;
  version_autorizacion: string;
  requiere_comprobante: boolean;
  datos_cliente: { nombre: string | null; telefono: string | null; direccion: string | null };
}

export interface DatosCliente {
  nombre: string | null;
  telefono: string | null;
  direccion: string | null;
  zona_id: number | null;
  autorizacion_vigente: boolean;
  texto_autorizacion: string;
  version_autorizacion: string;
}

export interface PedidoRegistrado {
  pedido_id: number;
  estado: string;
  tienda_id: number;
  tienda: string;
  creado_en: string;
  modalidad: Modalidad;
  medio_pago: MedioPago;
  subtotal: number;
  descuento: number;
  costo_domicilio: number;
  total: number;
  requiere_comprobante: boolean;
}

// ------------------------------------------------------------------ seguimiento (HU-37) y volver a pedir (HU-39)

export type EstadoPedido =
  | "REGISTRADO" | "CONFIRMADO" | "EN_PREPARACION" | "LISTO" | "DESPACHADO" | "ENTREGADO" | "CANCELADO" | "RECHAZADO";

export interface PedidoResumen {
  id: number;
  tienda_id: number;
  tienda: string;
  estado: EstadoPedido;
  estado_nombre: string;
  descripcion: string;
  modalidad: Modalidad;
  total: number;
  creado_en: string;
  cantidad_items: number;
}

export interface PasoLinea {
  estado: EstadoPedido;
  nombre: string;
  descripcion: string;
  fecha: string | null;
  motivo: string | null;
  situacion: "hecho" | "actual" | "pendiente" | "fallido";
}

export interface PedidoDetalle {
  id: number;
  tienda_id: number;
  tienda: string;
  estado: EstadoPedido;
  estado_nombre: string;
  modalidad: Modalidad;
  modalidad_nombre: string;
  medio_pago: string;
  direccion: string | null;
  subtotal: number;
  descuento: number;
  costo_domicilio: number;
  total: number;
  creado_en: string;
  motivo: string | null;
  items: { producto_id: number; nombre: string; unidad: string; cantidad: number; precio_unitario: number; subtotal: number }[];
  linea_tiempo: PasoLinea[];
  puede_cancelar: boolean;
  puede_volver_a_pedir: boolean;
}

export interface Omitido {
  nombre: string;
  motivo: string;
}

export interface VolverAPedir {
  tienda_id: number;
  agregados: { producto_id: number; nombre: string; cantidad: number; pedida: number; precio_unitario: number }[];
  omitidos: Omitido[];
  mensaje: string;
  carrito: Carrito;
}

// ------------------------------------------------------------------ panel de la tienda (HU-41, HU-42)

export interface IndicadoresPanel {
  pedidos_hoy: number;
  ventas_hoy: number;
  entregados_hoy: number;
  pendientes: number;
  agotados: number;
  bajos: number;
  agotados_lista: string[];
  bajos_lista: string[];
}

export interface TarjetaPedido {
  id: number;
  cliente: string;
  total: number;
  modalidad: Modalidad;
  modalidad_nombre: string;
  medio_pago: MedioPago;
  minutos: number;
  espera_comprobante: boolean;
}

export interface ColumnaTablero {
  estado: EstadoPedido;
  nombre: string;
  cantidad: number;
  pedidos: TarjetaPedido[];
}

export interface ResumenPanel {
  tienda: Pick<Tienda, "id" | "nombre" | "abierta" | "mensaje_horario" | "proximo_horario" | "cerrada_temporalmente" |
    "motivo_cierre" | "reapertura">;
  rol: string | null;
  es_admin: boolean;
  indicadores: IndicadoresPanel;
  tablero: ColumnaTablero[];
}

export interface AccionPedido {
  destino: EstadoPedido;
  etiqueta: string;
  requiere_motivo: boolean;
  confirmacion: string;
}

export interface PedidoPanel {
  id: number;
  estado: EstadoPedido;
  estado_nombre: string;
  modalidad: Modalidad;
  modalidad_nombre: string;
  medio_pago: MedioPago;
  medio_pago_nombre: string;
  subtotal: number;
  descuento: number;
  costo_domicilio: number;
  total: number;
  creado_en: string;
  minutos: number;
  direccion: string | null;
  zona: string | null;
  observaciones: string | null;
  motivo: string | null;
  cliente: { nombre: string; telefono: string };
  domiciliario: string | null;
  items: { nombre: string; unidad: string; cantidad: number; precio_unitario: number; subtotal: number }[];
  historial: { estado: string; fecha: string; motivo: string | null; responsable: string }[];
  transferencia: boolean;
  tiene_comprobante: boolean;
  espera_comprobante: boolean;
  acciones: AccionPedido[];
  puede_asignar: boolean;
  domiciliarios: { usuario_id: number; nombre: string }[];
  entrega_domiciliario: boolean;
}

export interface VentasPanel {
  etiqueta: string;
  hay_datos: boolean;
  ventas: number;
  por_dia: { fecha: string; ventas: number; pedidos: number }[];
  mas_pedidos: { producto: string; unidades: number }[];
}

/**
 * Error de una llamada a la API. ``code``:
 * - el ``code`` del backend ({"code", "message"}) cuando respondió con error HTTP;
 * - ``SIN_CONEXION``: la petición no llegó o se cortó (fetch falló);
 * - ``TIEMPO_AGOTADO``: no hubo respuesta a tiempo;
 * - ``HTTP_<estado>``: error HTTP sin cuerpo JSON (p. ej. 502 del proxy);
 * - ``RESPUESTA_INVALIDA``: respuesta 2xx que no es JSON o no tiene la forma esperada.
 */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public datos: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

const BASE = "/api/v1";
export const TIEMPO_MAX_MS = 30_000;

export interface FalloCliente {
  tipo: string;
  metodo: string;
  ruta: string;
  estado: number | null;
  detalle: string;
}

/** Deja el fallo en la consola y lo envía al backend (queda en los logs del servidor). */
export const diagnostico = {
  reportar(fallo: FalloCliente): void {
    console.error("[api]", fallo.tipo, fallo.metodo, fallo.ruta, fallo.estado ?? "", fallo.detalle);
    if (fallo.ruta.startsWith("/diagnostico")) return;
    try {
      void fetch(BASE + "/diagnostico/cliente", {
        method: "POST",
        keepalive: true,
        headers: { "Content-Type": "application/json", Authorization: `tma ${initData()}` },
        body: JSON.stringify({ ...fallo, detalle: fallo.detalle.slice(0, 1000), agente: navigator.userAgent.slice(0, 300) }),
      }).catch(() => undefined);
    } catch {
      /* sin red ni para reportar: ya quedó en la consola */
    }
  },
};

function describir(e: unknown): string {
  if (e instanceof Error) return `${e.name}: ${e.message}`;
  return String(e);
}

/** Peticiones que se pueden repetir sin efectos: GET y la previsualización del pedido. */
function esReintentable(metodo: string, ruta: string): boolean {
  return metodo === "GET" || ruta.endsWith("/pedidos/previsualizar");
}

const fetchGlobal: typeof fetch = (entrada, opciones) => fetch(entrada, opciones);

export async function pedir<T>(ruta: string, opciones: RequestInit = {}, fetcher: typeof fetch = fetchGlobal): Promise<T> {
  const metodo = (opciones.method ?? "GET").toUpperCase();
  const intentos = esReintentable(metodo, ruta) ? 2 : 1;
  for (let intento = 1; ; intento++) {
    const control = new AbortController();
    const temporizador = setTimeout(() => control.abort(), TIEMPO_MAX_MS);
    let respuesta: Response;
    let texto: string;
    try {
      respuesta = await fetcher(BASE + ruta, {
        ...opciones,
        signal: control.signal,
        headers: {
          "Content-Type": "application/json",
          Authorization: `tma ${initData()}`,
          ...(opciones.headers ?? {}),
        },
      });
      texto = await respuesta.text();
    } catch (e) {
      // Solo aquí es un problema de red: la petición no llegó, se cortó o no respondió a tiempo.
      const agotado = control.signal.aborted;
      const tipo = agotado ? "TIEMPO_AGOTADO" : "SIN_CONEXION";
      diagnostico.reportar({ tipo, metodo, ruta, estado: null, detalle: `${describir(e)} (intento ${intento}/${intentos})` });
      if (intento < intentos) continue;
      throw agotado
        ? new ApiError(0, tipo, "La tienda tardó demasiado en responder. Intenta de nuevo en unos segundos.")
        : new ApiError(0, tipo, "No hay conexión con la tienda. Revisa tu internet e intenta de nuevo.");
    } finally {
      clearTimeout(temporizador);
    }

    let cuerpo: unknown = undefined;
    let jsonValido = true;
    if (texto) {
      try {
        cuerpo = JSON.parse(texto);
      } catch {
        jsonValido = false;
      }
    }
    const datos = (cuerpo && typeof cuerpo === "object" ? cuerpo : {}) as Record<string, unknown>;

    if (!respuesta.ok) {
      const message = typeof datos.message === "string" && datos.message.trim() ? datos.message : null;
      const code = typeof datos.code === "string" ? datos.code : `HTTP_${respuesta.status}`;
      diagnostico.reportar({ tipo: "HTTP", metodo, ruta, estado: respuesta.status, detalle: message ?? texto.slice(0, 300) });
      throw new ApiError(
        respuesta.status, code,
        message ?? `La tienda respondió con un error (HTTP ${respuesta.status}). Intenta de nuevo en unos segundos.`,
        datos,
      );
    }
    if (!jsonValido) {
      diagnostico.reportar({ tipo: "RESPUESTA_INVALIDA", metodo, ruta, estado: respuesta.status, detalle: texto.slice(0, 300) });
      throw new ApiError(respuesta.status, "RESPUESTA_INVALIDA", "La tienda envió una respuesta inesperada. Intenta de nuevo.");
    }
    return cuerpo as T;
  }
}

/** Verifica la forma de la previsualización antes de usarla (contrato con el backend). */
export function validarPrevisualizacion(v: unknown): Previsualizacion {
  const p = v as Previsualizacion;
  const r = p?.resumen as Resumen | undefined;
  const esNumero = (x: unknown) => typeof x === "number" && Number.isFinite(x);
  const valido =
    !!p && typeof p === "object" && !!r && Array.isArray(r.items) &&
    ["subtotal", "descuento", "costo_domicilio", "total"].every((k) => esNumero((r as unknown as Record<string, unknown>)[k])) &&
    (r.zona === null || (typeof r.zona === "object" && esNumero(r.zona.tarifa))) &&
    r.items.every((i) => esNumero(i.cantidad) && esNumero(i.precio_unitario) && esNumero(i.descuento) && esNumero(i.subtotal)) &&
    Array.isArray(p.problemas) && Array.isArray(p.cambios) &&
    typeof p.puede_confirmar === "boolean" && typeof p.requiere_autorizacion === "boolean";
  if (!valido) {
    diagnostico.reportar({ tipo: "RESPUESTA_INVALIDA", metodo: "POST", ruta: "/pedidos/previsualizar", estado: 200,
                           detalle: JSON.stringify(v).slice(0, 300) });
    throw new ApiError(200, "RESPUESTA_INVALIDA", "No pudimos leer el resumen del pedido. Intenta de nuevo.");
  }
  return p;
}

const json = (cuerpo: unknown): RequestInit => ({ body: JSON.stringify(cuerpo) });

export const api = {
  buscarTiendas: (q: string) => pedir<Tienda[]>(`/tiendas?q=${encodeURIComponent(q)}`),
  tienda: (id: number) => pedir<TiendaInfo>(`/tiendas/${id}`),
  categorias: (tiendaId: number) => pedir<Categoria[]>(`/tiendas/${tiendaId}/categorias`),
  productos: (tiendaId: number, filtro: { categoria?: number | null; q?: string }) => {
    const params = new URLSearchParams();
    if (filtro.categoria != null) params.set("categoria", String(filtro.categoria));
    if (filtro.q) params.set("q", filtro.q);
    const qs = params.toString();
    return pedir<Producto[]>(`/tiendas/${tiendaId}/productos${qs ? `?${qs}` : ""}`);
  },
  producto: (id: number) => pedir<Producto>(`/productos/${id}`),
  carrito: (tiendaId: number) => pedir<Carrito>(`/tiendas/${tiendaId}/carrito`),
  agregar: (tiendaId: number, productoId: number, cantidad: number) =>
    pedir<Carrito>(`/tiendas/${tiendaId}/carrito/items`, { method: "POST", ...json({ producto_id: productoId, cantidad }) }),
  cambiarCantidad: (tiendaId: number, productoId: number, cantidad: number) =>
    pedir<Carrito>(`/tiendas/${tiendaId}/carrito/items/${productoId}`, { method: "PUT", ...json({ cantidad }) }),
  quitar: (tiendaId: number, productoId: number) =>
    pedir<Carrito>(`/tiendas/${tiendaId}/carrito/items/${productoId}`, { method: "DELETE" }),
  cliente: () => pedir<DatosCliente>("/cliente"),
  misPedidos: () => pedir<PedidoResumen[]>("/pedidos"),
  pedido: (id: number) => pedir<PedidoDetalle>(`/pedidos/${id}`),
  volverAPedir: (id: number) => pedir<VolverAPedir>(`/pedidos/${id}/volver-a-pedir`, { method: "POST" }),
  cancelarPedido: (id: number) => pedir<PedidoDetalle>(`/pedidos/${id}/cancelar`, { method: "POST" }),
  sugerenciasCarrito: (tiendaId: number) =>
    pedir<{ sugerencias: SugerenciaCarrito[] }>(`/miniapp/tiendas/${tiendaId}/carrito/sugerencias`),
  asistente: (tiendaId: number, consulta: string) =>
    pedir<RespuestaAsistente>(`/tiendas/${tiendaId}/asistente`, { method: "POST", ...json({ consulta }) }),
  panel: (tiendaId: number) => pedir<ResumenPanel>(`/panel/tiendas/${tiendaId}`),
  panelVentas: (tiendaId: number) => pedir<VentasPanel>(`/panel/tiendas/${tiendaId}/ventas`),
  panelPedido: (tiendaId: number, pedidoId: number) => pedir<PedidoPanel>(`/panel/tiendas/${tiendaId}/pedidos/${pedidoId}`),
  panelCambiarEstado: (tiendaId: number, pedidoId: number, destino: EstadoPedido, motivo?: string) =>
    pedir<PedidoPanel>(`/panel/tiendas/${tiendaId}/pedidos/${pedidoId}/estado`, {
      method: "POST", ...json({ destino, motivo: motivo?.trim() || null }),
    }),
  panelAsignar: (tiendaId: number, pedidoId: number, domiciliarioId: number) =>
    pedir<PedidoPanel>(`/panel/tiendas/${tiendaId}/pedidos/${pedidoId}/domiciliario`, {
      method: "POST", ...json({ domiciliario_id: domiciliarioId }),
    }),
  /** El comprobante exige initData: se descarga con el header y se muestra como URL local (blob). */
  panelComprobante: async (tiendaId: number, pedidoId: number): Promise<string> => {
    const r = await fetch(`${BASE}/panel/tiendas/${tiendaId}/pedidos/${pedidoId}/comprobante`, {
      headers: { Authorization: `tma ${initData()}` },
    });
    if (!r.ok) {
      const datos = await r.json().catch(() => ({} as Record<string, unknown>));
      throw new ApiError(r.status, String(datos.code ?? `HTTP_${r.status}`),
                         String(datos.message ?? "No pudimos cargar el comprobante. Intenta de nuevo."));
    }
    return URL.createObjectURL(await r.blob());
  },
  previsualizar: async (tiendaId: number, checkout: Checkout) =>
    validarPrevisualizacion(
      await pedir<unknown>(`/tiendas/${tiendaId}/pedidos/previsualizar`, { method: "POST", ...json(cuerpoCheckout(checkout)) }),
    ),
  registrar: (tiendaId: number, checkout: Checkout, resumen: Resumen, aceptaAutorizacion: boolean) =>
    pedir<PedidoRegistrado>(`/tiendas/${tiendaId}/pedidos`, {
      method: "POST",
      ...json({ ...cuerpoCheckout(checkout), acepta_autorizacion: aceptaAutorizacion, esperado: esperadoDe(resumen) }),
    }),
};

/** Lo que se envía al backend: la zona y la dirección solo aplican a domicilio. */
export function cuerpoCheckout(c: Checkout) {
  const domicilio = c.modalidad === "DOMICILIO";
  return {
    modalidad: c.modalidad,
    medio_pago: c.medio_pago,
    nombre: c.nombre.trim(),
    telefono: c.telefono.trim(),
    zona_id: domicilio ? c.zona_id : null,
    direccion: domicilio ? c.direccion.trim() : null,
    observaciones: c.observaciones.trim() || null,
  };
}

/** Resumen que el cliente vio y confirma: si al registrar algo cambió, el backend lo informa (D-20). */
export function esperadoDe(r: Resumen) {
  return {
    items: r.items.map((i) => ({
      producto_id: i.producto_id,
      cantidad: i.cantidad,
      precio_unitario: i.precio_unitario,
      descuento: i.descuento,
    })),
    costo_domicilio: r.costo_domicilio,
    total: r.total,
  };
}
