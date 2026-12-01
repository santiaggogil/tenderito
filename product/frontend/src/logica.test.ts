import { describe, expect, it, vi } from "vitest";
import { ApiError, cuerpoCheckout, esperadoDe, pedir, type Checkout, type Resumen } from "./api";
import { faltanteMinimo, limitarCantidad, maximoPermitido, modalidadInicial, pesos, validarCheckout } from "./logica";

const checkout: Checkout = {
  modalidad: "DOMICILIO", zona_id: 1, direccion: " Calle 1 ", nombre: " Ana ", telefono: "300 123 4567",
  medio_pago: "EFECTIVO", observaciones: "  ",
};
const ambas = { recogida: true, domicilio: true };

describe("formato y cantidades", () => {
  it("formatea pesos colombianos", () => {
    expect(pesos(0)).toBe("$0");
    expect(pesos(4500)).toBe("$4.500");
    expect(pesos(1234567)).toBe("$1.234.567");
  });

  it("limita la cantidad a las existencias (AC-040)", () => {
    expect(maximoPermitido(null)).toBe(99);
    expect(maximoPermitido(10)).toBe(10);
    expect(limitarCantidad(15, 10)).toBe(10);
    expect(limitarCantidad(0, 10)).toBe(1);
    expect(limitarCantidad(3.7, null)).toBe(3);
  });
});

describe("checkout", () => {
  it("elige recogida si la tienda ofrece ambas, si no la única disponible", () => {
    expect(modalidadInicial(ambas)).toBe("RECOGIDA");
    expect(modalidadInicial({ recogida: false, domicilio: true })).toBe("DOMICILIO");
  });

  it("exige datos del cliente y, en domicilio, zona y dirección (AC-078)", () => {
    expect(validarCheckout(checkout, ambas)).toEqual({});
    const errores = validarCheckout({ ...checkout, nombre: "", telefono: "12", zona_id: null, direccion: "" }, ambas);
    expect(Object.keys(errores).sort()).toEqual(["direccion", "nombre", "telefono", "zona_id"]);
    expect(validarCheckout({ ...checkout, modalidad: "RECOGIDA", zona_id: null, direccion: "" }, ambas)).toEqual({});
    expect(validarCheckout(checkout, { recogida: true, domicilio: false }).modalidad).toBeDefined();
  });

  it("informa el faltante del pedido mínimo solo en domicilio (AC-081)", () => {
    expect(faltanteMinimo(10500, 20000, "DOMICILIO")).toBe("El pedido mínimo para domicilio es $20.000. Te faltan $9.500.");
    expect(faltanteMinimo(10500, 20000, "RECOGIDA")).toBeNull();
    expect(faltanteMinimo(25000, 20000, "DOMICILIO")).toBeNull();
  });

  it("envía zona y dirección solo en domicilio, sin espacios sobrantes", () => {
    expect(cuerpoCheckout(checkout)).toMatchObject({ zona_id: 1, direccion: "Calle 1", nombre: "Ana", observaciones: null });
    expect(cuerpoCheckout({ ...checkout, modalidad: "RECOGIDA" })).toMatchObject({ zona_id: null, direccion: null });
  });

  it("arma el resumen esperado que se confirma (AC-082)", () => {
    const resumen: Resumen = {
      items: [{ producto_id: 1, nombre: "Arroz", unidad: "kg", cantidad: 2, precio_unitario: 4500, descuento: 0, promocion: null, subtotal: 9000, problema: null }],
      subtotal: 9000, descuento: 0, costo_domicilio: 5000, total: 14000, modalidad: "DOMICILIO", medio_pago: "EFECTIVO", zona: null,
    };
    expect(esperadoDe(resumen)).toEqual({
      items: [{ producto_id: 1, cantidad: 2, precio_unitario: 4500, descuento: 0 }], costo_domicilio: 5000, total: 14000,
    });
  });
});

/** Espera que la promesa falle y devuelve el ApiError. */
const fallo = (p: Promise<unknown>): Promise<ApiError> =>
  p.then(() => { throw new Error("se esperaba un error"); }, (e) => e as ApiError);

describe("cliente HTTP", () => {
  it("envía Authorization: tma <initData>", async () => {
    (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "query_id=1&hash=abc" } } };
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify([]), { status: 200 }));
    await pedir("/tiendas?q=a", {}, fetcher);
    expect(fetcher).toHaveBeenCalledWith("/api/v1/tiendas?q=a", expect.objectContaining({
      headers: expect.objectContaining({ Authorization: "tma query_id=1&hash=abc" }),
    }));
  });

  it("convierte {code, message} en ApiError mostrando solo el message", async () => {
    const cuerpo = { code: "PEDIDO_CAMBIOS", message: "Algunos datos cambiaron", cambios: [{ tipo: "PRECIO" }] };
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(cuerpo), { status: 409 }));
    const error = await fallo(pedir("/x", {}, fetcher));
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: "PEDIDO_CAMBIOS", message: "Algunos datos cambiaron" });
    expect(error.datos.cambios).toHaveLength(1);
  });

  it("no muestra listas técnicas de validación como mensaje", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: "VALIDATION_ERROR", message: "[{'loc': ...}]" }), { status: 422 }));
    const error = await fallo(pedir("/x", {}, fetcher));
    expect(error.message).toBe("Ocurrió un error, intenta de nuevo");
  });

  it("informa la falta de conexión", async () => {
    const error = await fallo(pedir("/x", {}, vi.fn().mockRejectedValue(new TypeError("failed"))));
    expect(error.code).toBe("SIN_CONEXION");
  });
});

describe("promociones (lote 6)", () => {
  it("muestra el ahorro solo si hay descuento", async () => {
    const { ahorro } = await import("./logica");
    expect(ahorro(4500, 4050)).toBe("Ahorras $450 (10%)");
    expect(ahorro(4500, 4500)).toBeNull();
    expect(ahorro(0, 0)).toBeNull();
  });

  it("lista aparte las promociones condicionadas, sin repetir la aplicada", async () => {
    const { promocionesAdicionales } = await import("./logica");
    expect(promocionesAdicionales("-10%", ["-10%", "-20% (desde 3 unidades)"])).toEqual(["-20% (desde 3 unidades)"]);
    expect(promocionesAdicionales(null, undefined)).toEqual([]);
  });

  it("describe el descuento por línea (AC-032: uno solo, el de mayor beneficio)", async () => {
    const { descuentoLinea } = await import("./logica");
    expect(descuentoLinea(900, "-20%")).toBe("−$900 · -20%");
    expect(descuentoLinea(0, "-20%")).toBeNull();
    expect(descuentoLinea(500, null)).toBe("−$500");
  });
});
