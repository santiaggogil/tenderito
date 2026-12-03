// HU-46: asistente del carrito en la Mini App (docs/SPEC-v1.3-asistente-carrito.md).
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { diagnostico, type SugerenciaCarrito } from "./api";
import { agregarSugerencia, obtenerSugerencias, SugerenciasCarrito, TarjetaSugerencias } from "./components/SugerenciasCarrito";

const sug = (p: Partial<SugerenciaCarrito>): SugerenciaCarrito => ({
  producto_id: 6, nombre: "Huevos", foto: "/api/v1/productos/6/foto", precio: 12000, precio_anterior: null,
  motivo: "comprado_junto", motivo_texto: "Comprado junto con Arroz", mensaje: "Suele llevarse con Arroz", fuente: "plantilla",
  ...p,
});
const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const nada = () => undefined;

describe("TarjetaSugerencias (AC-145, AC-147)", () => {
  it("con sugerencias: título, mensaje, precio tachado si hay promoción y botón Agregar", () => {
    const h = html(<TarjetaSugerencias agregando={null} onAgregar={nada} sugerencias={[
      sug({}), sug({ producto_id: 7, nombre: "Mantequilla", precio: 5400, precio_anterior: 6000, motivo: "oferta", mensaje: "Hoy en oferta" }),
    ]} />);
    expect(h).toContain("💡 Para completar tu pedido");
    expect(h).toContain("Suele llevarse con Arroz");
    expect(h).toContain("<s class=\"pista\">$6.000</s> $5.400");   // precio anterior tachado
    expect(h).toContain("$12.000");
    expect(h.match(/\+ Agregar/g)).toHaveLength(2);
  });

  it("máximo 3 tarjetas", () => {
    const muchas = [1, 2, 3, 4].map((i) => sug({ producto_id: i, nombre: `P${i}` }));
    expect(html(<TarjetaSugerencias sugerencias={muchas} agregando={null} onAgregar={nada} />).match(/\+ Agregar/g)).toHaveLength(3);
  });

  it("vacío: no se muestra nada", () => {
    expect(html(<TarjetaSugerencias sugerencias={[]} agregando={null} onAgregar={nada} />)).toBe("");
  });

  it("estado de carga discreto al abrir el carrito", () => {
    expect(html(<SugerenciasCarrito tiendaId={7} onCarrito={nada} />)).toContain("Buscando ideas para tu pedido");
  });
});

describe("carga y agregar (AC-146)", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "q=1" } } };
    vi.spyOn(diagnostico, "reportar").mockImplementation(() => undefined);
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("pide las sugerencias al endpoint de la Mini App con initData", async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ sugerencias: [sug({})] }), { status: 200 }));
    expect(await obtenerSugerencias(7)).toHaveLength(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/miniapp/tiendas/7/carrito/sugerencias");
    expect(init.headers.Authorization).toBe("tma q=1");
  });

  it("error silencioso: si falla, no hay sugerencias y no lanza", async () => {
    fetchMock.mockResolvedValue(new Response("<html>Bad Gateway</html>", { status: 502 }));
    await expect(obtenerSugerencias(7)).resolves.toEqual([]);
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(obtenerSugerencias(7)).resolves.toEqual([]);
  });

  it("Agregar usa la misma llamada de agregar al carrito y refresca las sugerencias", async () => {
    const carrito = { tienda_id: 7, items: [], cantidad_items: 2, subtotal: 0, descuento: 0, total: 0, expirado: false,
                      mensaje_expirado: null, puede_continuar: true };
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify(carrito), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ sugerencias: [sug({ producto_id: 2, nombre: "Pan" })] }), { status: 200 }));
    const r = await agregarSugerencia(7, 6);
    expect(r.carrito.cantidad_items).toBe(2);
    expect(r.sugerencias.map((s) => s.nombre)).toEqual(["Pan"]);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/tiendas/7/carrito/items");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ producto_id: 6, cantidad: 1 });
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/miniapp/tiendas/7/carrito/sugerencias");
  });
});
