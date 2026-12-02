// Lógica pura de la Mini App (probada con vitest).
import type { Checkout, EstadoPedido, Omitido, Tienda, TiendaInfo } from "./api";

/** HU-37: pedido pedido por el botón "Ver seguimiento" (``?pedido=<id>`` o inicio ``pedido_<id>``). */
export function pedidoDelEnlace(search: string, startParam?: string | null): number | null {
  const porUrl = new URLSearchParams(search).get("pedido");
  const porInicio = /^pedido_(\d{1,9})$/i.exec((startParam ?? "").trim())?.[1] ?? null;
  const valor = (porUrl ?? porInicio ?? "").trim();
  if (!/^\d{1,9}$/.test(valor)) return null;
  const id = Number(valor);
  return id > 0 ? id : null;
}

export type TonoTienda = "abierta" | "cerrada" | "temporal";

/** AC-123: Abierta, Cerrada (con próximo horario) o Cerrada temporalmente (con motivo). */
export function estadoTienda(
  t: Pick<Tienda, "abierta" | "mensaje_horario" | "cerrada_temporalmente" | "motivo_cierre" | "reapertura" | "proximo_horario">,
): { tono: TonoTienda; etiqueta: string; detalle: string } {
  if (t.cerrada_temporalmente) {
    const partes = [t.motivo_cierre || "Cierre temporal"];
    partes.push(t.reapertura ? `vuelve el ${t.reapertura}` : "reabre pronto");
    return { tono: "temporal", etiqueta: "Cerrada temporalmente", detalle: partes.join(" · ") };
  }
  if (t.abierta) return { tono: "abierta", etiqueta: "Abierta", detalle: t.mensaje_horario };
  return {
    tono: "cerrada",
    etiqueta: "Cerrada",
    detalle: t.proximo_horario ? `Abre ${t.proximo_horario}` : t.mensaje_horario,
  };
}

/** AC-121: paso del checkout (Carrito → Datos → Resumen). */
export const PASOS_COMPRA = ["Carrito", "Datos", "Resumen"] as const;

/** Icono por estado del pedido (consistente en lista, detalle y línea de tiempo). */
export const ICONO_ESTADO: Record<EstadoPedido, string> = {
  REGISTRADO: "🧾", CONFIRMADO: "👍", EN_PREPARACION: "🧺", LISTO: "📦",
  DESPACHADO: "🛵", ENTREGADO: "✅", CANCELADO: "✖️", RECHAZADO: "⛔",
};

export type TonoPedido = "curso" | "ok" | "fallido";

export function tonoPedido(estado: EstadoPedido): TonoPedido {
  if (estado === "ENTREGADO") return "ok";
  if (estado === "CANCELADO" || estado === "RECHAZADO") return "fallido";
  return "curso";
}

/** AC-130: "Leche (Agotado), Queso (Ya no está en el catálogo)". */
export function textoOmitidos(omitidos: Omitido[]): string | null {
  if (omitidos.length === 0) return null;
  return omitidos.map((o) => `${o.nombre} (${o.motivo})`).join(", ");
}

/** AC-122: "9+" cuando hay muchos productos. */
export function textoContador(cantidad: number): string {
  return cantidad > 9 ? "9+" : String(Math.max(0, cantidad));
}

/**
 * HU-38 / AC-116: tienda pedida por el enlace del QR. El bot abre la Mini App con ``?tienda=<id>``;
 * también se acepta el parámetro de inicio ``tienda_<id>`` (enlace ``startapp``).
 */
export function tiendaDelEnlace(search: string, startParam?: string | null): number | null {
  const porUrl = new URLSearchParams(search).get("tienda");
  const porInicio = /^tienda_(\d{1,9})$/i.exec((startParam ?? "").trim())?.[1] ?? null;
  const valor = (porUrl ?? porInicio ?? "").trim();
  if (!/^\d{1,9}$/.test(valor)) return null;
  const id = Number(valor);
  return id > 0 ? id : null;
}

/** Etiqueta del estado de la tienda en la lista (AC-119). */
export function etiquetaEstado(t: Pick<Tienda, "abierta" | "cerrada_temporalmente">): string {
  if (t.cerrada_temporalmente) return "Cerrada temporalmente";
  return t.abierta ? "Abierta" : "Cerrada";
}

/** Aviso de cierre temporal: "🔒 Cerrada temporalmente · Vacaciones · Vuelve a abrir el lunes 15/12/2026". */
export function avisoCierre(t: Pick<Tienda, "cerrada_temporalmente" | "motivo_cierre" | "reapertura">): string | null {
  if (!t.cerrada_temporalmente) return null;
  const partes = ["🔒 Cerrada temporalmente"];
  if (t.motivo_cierre) partes.push(t.motivo_cierre);
  partes.push(t.reapertura ? `Vuelve a abrir el ${t.reapertura}` : "Reabrirá pronto");
  return partes.join(" · ");
}

/** "Ahorras $X (Y%)" cuando hay precio con descuento; null si no hay ahorro. */
export function ahorro(precio: number, final: number): string | null {
  if (final >= precio || precio <= 0) return null;
  const pct = Math.round(((precio - final) * 100) / precio);
  return `Ahorras ${pesos(precio - final)} (${pct}%)`;
}

/** Promociones a mostrar aparte de la ya aplicada al precio (p. ej. las que piden cantidad mínima). */
export function promocionesAdicionales(aplicada: string | null, todas: string[] | undefined): string[] {
  return (todas ?? []).filter((p) => p !== aplicada);
}

/** Texto del descuento de una línea del carrito o del resumen. */
export function descuentoLinea(descuento: number, promocion: string | null): string | null {
  if (descuento <= 0) return null;
  return `−${pesos(descuento)}${promocion ? ` · ${promocion}` : ""}`;
}

export function pesos(valor: number): string {
  return "$" + Math.round(valor).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

/** Cantidad máxima que el cliente puede elegir en el detalle o el carrito. */
export function maximoPermitido(maxCantidad: number | null, tope = 99): number {
  return maxCantidad == null ? tope : Math.max(0, Math.min(maxCantidad, tope));
}

export function limitarCantidad(valor: number, maxCantidad: number | null): number {
  const max = maximoPermitido(maxCantidad);
  if (!Number.isFinite(valor)) return 1;
  return Math.min(Math.max(1, Math.trunc(valor)), Math.max(1, max));
}

/** Modalidad inicial: la única ofrecida, o recogida si hay ambas. */
export function modalidadInicial(t: Pick<TiendaInfo, "recogida" | "domicilio">): Checkout["modalidad"] {
  if (t.recogida) return "RECOGIDA";
  return "DOMICILIO";
}

/**
 * Validación previa del formulario (el backend vuelve a validar todo).
 * Devuelve un mensaje por campo con error.
 */
export function validarCheckout(c: Checkout, t: Pick<TiendaInfo, "recogida" | "domicilio">): Record<string, string> {
  const errores: Record<string, string> = {};
  if (c.modalidad === "RECOGIDA" && !t.recogida) errores.modalidad = "La tienda no ofrece recogida";
  if (c.modalidad === "DOMICILIO" && !t.domicilio) errores.modalidad = "La tienda no ofrece domicilio";
  if (!c.nombre.trim()) errores.nombre = "Escribe tu nombre";
  const digitos = c.telefono.replace(/\D/g, "");
  if (digitos.length < 7 || digitos.length > 15) errores.telefono = "Escribe un teléfono válido";
  if (c.modalidad === "DOMICILIO") {
    if (c.zona_id == null) errores.zona_id = "Elige la zona de entrega";
    if (!c.direccion.trim()) errores.direccion = "Escribe la dirección de entrega";
  }
  return errores;
}

/** Texto del faltante para el pedido mínimo en domicilio (D-15), o null si se cumple. */
export function faltanteMinimo(subtotal: number, minimo: number, modalidad: Checkout["modalidad"]): string | null {
  if (modalidad !== "DOMICILIO" || minimo <= 0 || subtotal >= minimo) return null;
  return `El pedido mínimo para domicilio es ${pesos(minimo)}. Te faltan ${pesos(minimo - subtotal)}.`;
}

// ------------------------------------------------------------------ panel de la tienda (HU-41, HU-42)

/** HU-41: el bot abre la Mini App en modo tienda con ``?panel=<tienda_id>`` (o inicio ``panel_<id>``). */
export function panelDelEnlace(search: string, startParam?: string | null): number | null {
  const porUrl = new URLSearchParams(search).get("panel");
  const porInicio = /^panel_(\d{1,9})$/i.exec((startParam ?? "").trim())?.[1] ?? null;
  const valor = (porUrl ?? porInicio ?? "").trim();
  if (!/^\d{1,9}$/.test(valor)) return null;
  const id = Number(valor);
  return id > 0 ? id : null;
}

/** "ahora", "hace 12 min", "hace 2 h 5 min", "hace 3 d". */
export function tiempoTranscurrido(minutos: number): string {
  const m = Math.max(0, Math.floor(minutos));
  if (m < 1) return "ahora";
  if (m < 60) return `hace ${m} min`;
  if (m < 24 * 60) {
    const h = Math.floor(m / 60);
    const resto = m % 60;
    return resto ? `hace ${h} h ${resto} min` : `hace ${h} h`;
  }
  return `hace ${Math.floor(m / (24 * 60))} d`;
}

/** Un pedido Registrado que espera más de 15 minutos se resalta. */
export function esperaLarga(estado: EstadoPedido, minutos: number): boolean {
  return estado === "REGISTRADO" && minutos >= 15;
}

/** $1.250.000 → "$1,3M", $45.000 → "$45k", $800 → "$800" (etiquetas de la gráfica). */
export function pesosCortos(valor: number): string {
  if (valor >= 1_000_000) return `$${(valor / 1_000_000).toFixed(1).replace(/\.0$/, "").replace(".", ",")}M`;
  if (valor >= 1_000) return `$${Math.round(valor / 1000)}k`;
  return `$${Math.round(valor)}`;
}

const DIAS_CORTOS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];

/** "2026-11-30" → { dia: "lun", fecha: "30/11" } (sin zona horaria: la fecha ya es de Colombia). */
export function etiquetaDia(iso: string): { dia: string; fecha: string } {
  const [a, m, d] = iso.split("-").map(Number);
  const fecha = new Date(Date.UTC(a, m - 1, d));
  return { dia: DIAS_CORTOS[fecha.getUTCDay()], fecha: `${String(d).padStart(2, "0")}/${String(m).padStart(2, "0")}` };
}

/** Alturas proporcionales (0..1) de las barras; con todo en cero, todas en 0. */
export function escalaBarras(valores: number[]): number[] {
  const max = Math.max(0, ...valores);
  return valores.map((v) => (max > 0 ? Math.max(0, v) / max : 0));
}

// ------------------------------------------------------------------ asistente de compra (HU-44)

/** RNF-007: pausa entre consultas del mismo usuario (el backend permite una cada 5 s). */
export const ESPERA_ASISTENTE_MS = 5000;

/** Entre 3 y 200 caracteres, con al menos una letra o número. */
export function consultaAsistenteValida(texto: string): boolean {
  const t = texto.trim();
  return t.length >= 3 && t.length <= 200 && /[\p{L}\p{N}]/u.test(t);
}
