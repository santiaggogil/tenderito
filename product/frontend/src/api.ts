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

/** Error de negocio del backend: {"code", "message"} (+ datos extra como `cambios`). */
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

export async function pedir<T>(ruta: string, opciones: RequestInit = {}, fetcher: typeof fetch = fetch): Promise<T> {
  let respuesta: Response;
  try {
    respuesta = await fetcher(BASE + ruta, {
      ...opciones,
      headers: {
        "Content-Type": "application/json",
        Authorization: `tma ${initData()}`,
        ...(opciones.headers ?? {}),
      },
    });
  } catch {
    throw new ApiError(0, "SIN_CONEXION", "No hay conexión con la tienda. Revisa tu internet e intenta de nuevo.");
  }
  const cuerpo = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    const code = typeof cuerpo.code === "string" ? cuerpo.code : "ERROR";
    const message =
      typeof cuerpo.message === "string" && !cuerpo.message.startsWith("[")
        ? cuerpo.message
        : "Ocurrió un error, intenta de nuevo";
    throw new ApiError(respuesta.status, code, message, cuerpo);
  }
  return cuerpo as T;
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
  previsualizar: (tiendaId: number, checkout: Checkout) =>
    pedir<Previsualizacion>(`/tiendas/${tiendaId}/pedidos/previsualizar`, { method: "POST", ...json(cuerpoCheckout(checkout)) }),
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
