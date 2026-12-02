// Bloque 4 (SPEC v1.2): panel de la tienda (HU-41) y gráfica de ventas (HU-42); cancelar como cliente (AC-085).
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, diagnostico, type IndicadoresPanel, type VentasPanel } from "./api";
import { GraficaVentas, HojaConfirmacion, Indicadores, TarjetaTablero, TopProductos } from "./components/Panel";
import { escalaBarras, esperaLarga, etiquetaDia, panelDelEnlace, pesosCortos, tiempoTranscurrido } from "./logica";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);

describe("AC-131: modo tienda desde el botón 📊 Panel", () => {
  it("lee ?panel=<tienda_id> o el parámetro de inicio panel_<id>", () => {
    expect(panelDelEnlace("?panel=7")).toBe(7);
    expect(panelDelEnlace("", "panel_12")).toBe(12);
    expect(panelDelEnlace("?tienda=7")).toBeNull();
    expect(panelDelEnlace("?panel=0")).toBeNull();
    expect(panelDelEnlace("?panel=7x")).toBeNull();
  });
});

describe("AC-132: indicadores del día", () => {
  const datos: IndicadoresPanel = {
    pedidos_hoy: 6, ventas_hoy: 84500, entregados_hoy: 3, pendientes: 2, agotados: 1, bajos: 0,
    agotados_lista: ["Leche (litro)"], bajos_lista: [],
  };

  it("muestra pedidos, ventas entregadas, pendientes, agotados y existencias bajas", () => {
    const h = html(<Indicadores datos={datos} />);
    for (const texto of ["Pedidos hoy", "$84.500", "Ventas entregadas (3)", "Por atender", "Agotados", "Existencias bajas"]) {
      expect(h).toContain(texto);
    }
    expect(h).toContain("ind-alerta");     // hay pendientes
    expect(h).toContain("ind-peligro");    // hay agotados
    expect(h).not.toContain("ind-aviso");  // sin existencias bajas
  });
});

describe("AC-133: tarjetas del tablero", () => {
  const tarjeta = { id: 15, cliente: "Ana Pérez", total: 26000, modalidad: "DOMICILIO" as const, modalidad_nombre: "Domicilio",
                    medio_pago: "TRANSFERENCIA" as const, minutos: 22, espera_comprobante: true };

  it("número, cliente, total, modalidad y tiempo transcurrido", () => {
    const h = html(<TarjetaTablero pedido={tarjeta} estado="CONFIRMADO" onAbrir={() => undefined} />);
    for (const texto of ["#15", "Ana Pérez", "$26.000", "Domicilio", "hace 22 min", "Esperando comprobante"]) expect(h).toContain(texto);
    expect(h).not.toContain("tarjeta-urgente");
  });

  it("resalta los Registrados que esperan 15 min o más", () => {
    expect(html(<TarjetaTablero pedido={tarjeta} estado="REGISTRADO" onAbrir={() => undefined} />)).toContain("tarjeta-urgente");
    expect(esperaLarga("REGISTRADO", 14)).toBe(false);
    expect(esperaLarga("LISTO", 90)).toBe(false);
  });

  it("tiempo transcurrido legible", () => {
    expect(tiempoTranscurrido(0)).toBe("ahora");
    expect(tiempoTranscurrido(59)).toBe("hace 59 min");
    expect(tiempoTranscurrido(60)).toBe("hace 1 h");
    expect(tiempoTranscurrido(125)).toBe("hace 2 h 5 min");
    expect(tiempoTranscurrido(3 * 24 * 60 + 5)).toBe("hace 3 d");
  });

  it("la confirmación con motivo no deja continuar sin escribirlo", () => {
    const h = html(<HojaConfirmacion titulo="⛔ Rechazar" texto="¿Rechazar el pedido #15?" etiqueta="Sí, continuar"
                                     pideMotivo onConfirmar={() => undefined} onCerrar={() => undefined} />);
    expect(h).toContain('role="dialog"');
    expect(h).toContain("Motivo (lo verá el cliente)");
    expect(h).toMatch(/<button class="boton" disabled="">Sí, continuar<\/button>/);
    const sin = html(<HojaConfirmacion titulo="✅ Confirmar" texto="x" etiqueta="Sí" onConfirmar={() => undefined} onCerrar={() => undefined} />);
    expect(sin).not.toContain("textarea");
    expect(sin).toMatch(/<button class="boton">Sí<\/button>/);
  });
});

const semana = (ventas: number[]): VentasPanel => ({
  etiqueta: "últimos 7 días", hay_datos: ventas.some((v) => v > 0), ventas: ventas.reduce((a, b) => a + b, 0),
  por_dia: ventas.map((v, i) => ({ fecha: `2026-11-${String(24 + i).padStart(2, "0")}`, ventas: v, pedidos: v ? 1 : 0 })),
  mas_pedidos: [{ producto: "Arroz (kg)", unidades: 12 }, { producto: "Pan (unidad)", unidades: 6 }],
});

describe("AC-136 / AC-137: gráfica de ventas de 7 días", () => {
  it("dibuja 7 barras con día, fecha y valor", () => {
    const h = html(<GraficaVentas datos={semana([0, 45000, 120000, 0, 0, 250000, 80500])} />);
    expect(h.match(/<rect/g)).toHaveLength(7);
    expect(h.match(/grafica-barra"/g)).toHaveLength(4);
    expect(h).toContain("$250k");
    expect(h).toContain("lun");
    expect(h).toContain("30/11");
    expect(h).toContain("total $495.500");
  });

  it("sin datos muestra un mensaje en lugar de la gráfica", () => {
    const h = html(<GraficaVentas datos={{ ...semana([0, 0, 0, 0, 0, 0, 0]), hay_datos: false }} />);
    expect(h).not.toContain("<svg");
    expect(h).toContain("Sin pedidos en los últimos 7 días");
  });

  it("top de productos con barras proporcionales", () => {
    const h = html(<TopProductos productos={semana([1]).mas_pedidos} />);
    expect(h).toContain("Arroz (kg)");
    expect(h).toContain("width:100%");
    expect(h).toContain("width:50%");
    expect(html(<TopProductos productos={[]} />)).toContain("Aún no hay productos");
  });

  it("utilidades de la gráfica", () => {
    expect(escalaBarras([0, 50, 100])).toEqual([0, 0.5, 1]);
    expect(escalaBarras([0, 0])).toEqual([0, 0]);
    expect(pesosCortos(1_250_000)).toBe("$1,3M");
    expect(pesosCortos(2_000_000)).toBe("$2M");
    expect(pesosCortos(45_000)).toBe("$45k");
    expect(pesosCortos(800)).toBe("$800");
    expect(etiquetaDia("2026-11-30")).toEqual({ dia: "lun", fecha: "30/11" });
  });
});

describe("cliente API del panel (initData en cada llamada)", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "q=1&hash=h" } } };
    vi.spyOn(diagnostico, "reportar").mockImplementation(() => undefined);
    fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response("{}", { status: 200 })));
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("usa /api/v1/panel/tiendas/<id>/… y envía el motivo", async () => {
    await api.panel(7);
    await api.panelVentas(7);
    await api.panelPedido(7, 15);
    await api.panelCambiarEstado(7, 15, "RECHAZADO", "  Sin domiciliario  ");
    await api.panelAsignar(7, 15, 60);
    await api.cancelarPedido(15);
    const llamadas = fetchMock.mock.calls.map(([url, init]) => [url, init.method ?? "GET", init.headers.Authorization]);
    expect(llamadas).toEqual([
      ["/api/v1/panel/tiendas/7", "GET", "tma q=1&hash=h"],
      ["/api/v1/panel/tiendas/7/ventas", "GET", "tma q=1&hash=h"],
      ["/api/v1/panel/tiendas/7/pedidos/15", "GET", "tma q=1&hash=h"],
      ["/api/v1/panel/tiendas/7/pedidos/15/estado", "POST", "tma q=1&hash=h"],
      ["/api/v1/panel/tiendas/7/pedidos/15/domiciliario", "POST", "tma q=1&hash=h"],
      ["/api/v1/pedidos/15/cancelar", "POST", "tma q=1&hash=h"],
    ]);
    expect(JSON.parse(fetchMock.mock.calls[3][1].body)).toEqual({ destino: "RECHAZADO", motivo: "Sin domiciliario" });
    expect(JSON.parse(fetchMock.mock.calls[4][1].body)).toEqual({ domiciliario_id: 60 });
  });

  it("un 403 del panel muestra el message del backend", async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ code: "ACCESS_DENIED", message: "No tiene permisos" }), { status: 403 }));
    await expect(api.panel(8)).rejects.toMatchObject({ status: 403, message: "No tiene permisos" });
  });

  it("el comprobante se descarga con initData y queda como URL local", async () => {
    const crear = vi.fn(() => "blob:comprobante");
    vi.stubGlobal("URL", { createObjectURL: crear, revokeObjectURL: vi.fn() });
    fetchMock.mockResolvedValue(new Response(new Blob(["img"]), { status: 200 }));
    expect(await api.panelComprobante(7, 15)).toBe("blob:comprobante");
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("tma q=1&hash=h");
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ code: "SIN_COMPROBANTE", message: "Aún no tiene comprobante." }), { status: 404 }));
    await expect(api.panelComprobante(7, 15)).rejects.toMatchObject({ code: "SIN_COMPROBANTE" });
  });
});
