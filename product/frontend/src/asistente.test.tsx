// Bloque 5 (SPEC v1.2): asistente de compra con IA en la Mini App (HU-44).
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, diagnostico, type Producto } from "./api";
import { SugerenciasAsistente } from "./components/Asistente";
import { consultaAsistenteValida } from "./logica";

const producto = (id: number, nombre: string): Producto => ({
  id, tienda_id: 7, categoria_id: 1, nombre, descripcion: "", unidad: "unidad", precio: 500, precio_final: 500,
  promocion: null, promociones: [], modo_inventario: "SIMPLE", existencias: null, disponible: true, agregable: true,
  max_cantidad: null, foto_url: `/api/v1/productos/${id}/foto`,
} as unknown as Producto);

describe("AC-141 / AC-142: sugerencias con botón para agregar", () => {
  it("muestra la explicación y una tarjeta por producto con '+ Agregar'", () => {
    const h = renderToStaticMarkup(
      <SugerenciasAsistente respuesta={{ explicacion: "Pan y arroz para tu desayuno.", sin_coincidencias: false,
                                         productos: [producto(2, "Pan"), producto(1, "Arroz")] }}
                            agregando={null} onAgregar={() => undefined} onVer={() => undefined} />,
    );
    expect(h).toContain("✨ Pan y arroz para tu desayuno.");
    expect(h.match(/\+ Agregar/g)).toHaveLength(2);
    expect(h).toContain("Agregar Pan al carrito");
  });

  it("AC-143: sin coincidencias solo muestra el mensaje", () => {
    const h = renderToStaticMarkup(
      <SugerenciasAsistente respuesta={{ explicacion: "No encontré productos para eso.", sin_coincidencias: true, productos: [] }}
                            agregando={null} onAgregar={() => undefined} onVer={() => undefined} />,
    );
    expect(h).toContain("No encontré productos para eso.");
    expect(h).not.toContain("Agregar");
  });
});

describe("consulta al asistente", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("valida el texto antes de gastar una consulta (RNF-007)", () => {
    expect(consultaAsistenteValida("desayuno")).toBe(true);
    expect(consultaAsistenteValida("  a ")).toBe(false);
    expect(consultaAsistenteValida("!!!")).toBe(false);
    expect(consultaAsistenteValida("x".repeat(201))).toBe(false);
  });

  it("POST con initData; un 503 de la IA llega con su mensaje (BR-035)", async () => {
    (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "q=1" } } };
    vi.spyOn(diagnostico, "reportar").mockImplementation(() => undefined);
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      code: "IA_TIEMPO_AGOTADO", message: "La IA tardó demasiado en responder. Busca en el catálogo como siempre.",
    }), { status: 503 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(api.asistente(7, "desayuno")).rejects.toMatchObject({ status: 503, code: "IA_TIEMPO_AGOTADO" });
    const [url, init] = fetchMock.mock.calls[0];
    expect([url, init.method, JSON.parse(init.body)]).toEqual(["/api/v1/tiendas/7/asistente", "POST", { consulta: "desayuno" }]);
    expect(fetchMock).toHaveBeenCalledTimes(1);   // no se reintenta: cada intento gasta cuota
  });
});
