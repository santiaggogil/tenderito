// Bloque 2 (SPEC v1.2): enlace del QR a la tienda (HU-38) y cierre temporal (HU-40).
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";
import { avisoCierre, etiquetaEstado, tiendaDelEnlace } from "./logica";

describe("AC-116: tienda del enlace del QR", () => {
  it("lee ?tienda=<id> de la URL de la Mini App", () => {
    expect(tiendaDelEnlace("?tienda=7")).toBe(7);
    expect(tiendaDelEnlace("?tgWebAppStartParam=x&tienda=12")).toBe(12);
  });

  it("acepta el parámetro de inicio tienda_<id> (enlace startapp)", () => {
    expect(tiendaDelEnlace("", "tienda_9")).toBe(9);
    expect(tiendaDelEnlace("", "TIENDA_15")).toBe(15);
  });

  it("la URL tiene prioridad sobre el parámetro de inicio", () => {
    expect(tiendaDelEnlace("?tienda=3", "tienda_9")).toBe(3);
  });

  it("ignora valores inválidos (AC-117: se queda en la búsqueda)", () => {
    for (const s of ["", "?tienda=", "?tienda=abc", "?tienda=0", "?tienda=-4", "?tienda=1e3", "?tienda=1234567890"]) {
      expect(tiendaDelEnlace(s), s).toBeNull();
    }
    expect(tiendaDelEnlace("", "inv_ABC")).toBeNull();
    expect(tiendaDelEnlace("", null)).toBeNull();
  });
});

describe("AC-119: cierre temporal en la Mini App", () => {
  it("la lista muestra 'Cerrada temporalmente' antes que abierta/cerrada", () => {
    expect(etiquetaEstado({ abierta: false, cerrada_temporalmente: true })).toBe("Cerrada temporalmente");
    expect(etiquetaEstado({ abierta: true })).toBe("Abierta");
    expect(etiquetaEstado({ abierta: false, cerrada_temporalmente: false })).toBe("Cerrada");
  });

  it("el aviso incluye el motivo y la reapertura", () => {
    expect(avisoCierre({ cerrada_temporalmente: true, motivo_cierre: "Vacaciones", reapertura: "lunes 15/12/2026" }))
      .toBe("🔒 Cerrada temporalmente · Vacaciones · Vuelve a abrir el lunes 15/12/2026");
    expect(avisoCierre({ cerrada_temporalmente: true, motivo_cierre: "Inventario", reapertura: null }))
      .toBe("🔒 Cerrada temporalmente · Inventario · Reabrirá pronto");
    expect(avisoCierre({ cerrada_temporalmente: false, motivo_cierre: null, reapertura: null })).toBeNull();
  });
});

describe("contrato de /tiendas/{id} con los campos nuevos", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("api.tienda entrega publicada y el cierre temporal tal como los envía el backend", async () => {
    (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "q=1" } } };
    const cuerpo = {
      id: 7, nombre: "Doña Rosa", direccion: "D", categoria: "C", telefono: "1", abierta: false,
      mensaje_horario: "Cerrada temporalmente: Vacaciones.", cerrada_temporalmente: true, motivo_cierre: "Vacaciones",
      reapertura: null, recogida: true, domicilio: false, pedido_minimo: 0, zonas: [], proximo_horario: null,
      horarios: [], publicada: true,
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(cuerpo), { status: 200 })));
    const t = await api.tienda(7);
    expect(t.publicada).toBe(true);
    expect(etiquetaEstado(t)).toBe("Cerrada temporalmente");
    expect(avisoCierre(t)).toContain("Vacaciones");
  });
});
