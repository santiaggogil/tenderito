// Lógica pura de la Mini App (probada con vitest).
import type { Checkout, Tienda, TiendaInfo } from "./api";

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
