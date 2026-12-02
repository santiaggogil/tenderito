// Bloque 3 (SPEC v1.2): Mini App guiada (HU-36), seguimiento (HU-37) y volver a pedir (HU-39).
// Los componentes se prueban con renderToStaticMarkup (sin navegador).
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, diagnostico, type PasoLinea } from "./api";
import { BotonCarrito, ChipEstadoPedido, EstadoTienda, EstadoVacio, LineaTiempo, PasosCompra } from "./components/Guia";
import { estadoTienda, pedidoDelEnlace, textoContador, textoOmitidos, tonoPedido } from "./logica";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);

describe("AC-121: barra de progreso Carrito → Datos → Resumen", () => {
  it("marca los pasos hechos, el actual y los siguientes", () => {
    const h = html(<PasosCompra actual={1} />);
    expect(h).toMatch(/Carrito.*Datos.*Resumen/s);
    expect(h).toContain('aria-label="Paso 2 de 3: Datos"');
    expect(h.match(/paso-hecho/g)).toHaveLength(1);
    expect(h).toMatch(/class="paso paso-actual" aria-current="step"><span class="paso-punto">2/);
    expect(h).toContain("✓");
  });

  it("en el resumen los dos primeros quedan hechos", () => {
    expect(html(<PasosCompra actual={2} />).match(/paso-hecho/g)).toHaveLength(2);
  });
});

describe("AC-122: acceso al carrito con contador", () => {
  it("muestra la cantidad y se resalta cuando hay productos", () => {
    const lleno = html(<BotonCarrito cantidad={3} onClick={() => undefined} />);
    expect(lleno).toContain("Carrito: 3 productos");
    expect(lleno).toContain('class="contador contador-lleno">3<');
    const vacio = html(<BotonCarrito cantidad={0} onClick={() => undefined} />);
    expect(vacio).toContain('class="contador">0<');
  });

  it("limita el número visible", () => {
    expect(textoContador(12)).toBe("9+");
    expect(textoContador(-1)).toBe("0");
  });
});

describe("AC-123: estado de cada tienda", () => {
  const base = { abierta: true, mensaje_horario: "Abierta hasta las 18:00" };

  it("Abierta", () => {
    expect(estadoTienda(base)).toEqual({ tono: "abierta", etiqueta: "Abierta", detalle: "Abierta hasta las 18:00" });
  });

  it("Cerrada con el próximo horario", () => {
    const e = estadoTienda({ abierta: false, mensaje_horario: "La tienda está cerrada…", proximo_horario: "mañana de 08:00 a 18:00" });
    expect(e).toMatchObject({ tono: "cerrada", etiqueta: "Cerrada", detalle: "Abre mañana de 08:00 a 18:00" });
  });

  it("Cerrada temporalmente con el motivo", () => {
    const e = estadoTienda({ abierta: false, mensaje_horario: "x", cerrada_temporalmente: true, motivo_cierre: "Vacaciones",
                             reapertura: "lunes 15/12/2026" });
    expect(e).toEqual({ tono: "temporal", etiqueta: "Cerrada temporalmente", detalle: "Vacaciones · vuelve el lunes 15/12/2026" });
  });

  it("el componente pinta etiqueta y detalle con su color", () => {
    const h = html(<EstadoTienda tienda={{ abierta: false, mensaje_horario: "x", cerrada_temporalmente: true, motivo_cierre: "Inventario" }} />);
    expect(h).toContain("estado-temporal");
    expect(h).toContain("Cerrada temporalmente");
    expect(h).toContain("Inventario · reabre pronto");
  });
});

describe("AC-124: estados vacíos con explicación y acción", () => {
  it("muestra icono, título, explicación y la acción", () => {
    const h = html(<EstadoVacio icono="🧾" titulo="Aún no tienes pedidos" detalle="Cuando hagas tu primer pedido…"
                                accion={<button>Buscar una tienda</button>} />);
    expect(h).toContain("Aún no tienes pedidos");
    expect(h).toContain("Cuando hagas tu primer pedido");
    expect(h).toContain("<button>Buscar una tienda</button>");
  });
});

const paso = (p: Partial<PasoLinea>): PasoLinea => ({
  estado: "REGISTRADO", nombre: "Registrado", descripcion: "Recibimos tu pedido", fecha: "30/11/2026 10:00 a. m.",
  motivo: null, situacion: "hecho", ...p,
});

describe("AC-126 / AC-127: línea de tiempo", () => {
  it("recorridos con fecha y hora, el actual resaltado y los pendientes en gris", () => {
    const h = html(<LineaTiempo pasos={[
      paso({}),
      paso({ estado: "CONFIRMADO", nombre: "Confirmado", situacion: "actual", fecha: "30/11/2026 10:05 a. m." }),
      paso({ estado: "LISTO", nombre: "Listo", situacion: "pendiente", fecha: null }),
    ]} />);
    expect(h).toContain("lt-hecho");
    expect(h).toContain("lt-actual");
    expect(h).toContain("lt-pendiente");
    expect(h).toContain("30/11/2026 10:05 a. m.");
    expect(h).toContain("Pendiente");
  });

  it("rechazado o cancelado muestra el motivo", () => {
    const h = html(<LineaTiempo pasos={[paso({}), paso({ estado: "RECHAZADO", nombre: "Rechazado", situacion: "fallido",
                                                         motivo: "Sin domiciliarios" })]} />);
    expect(h).toContain("lt-fallido");
    expect(h).toContain("Motivo: Sin domiciliarios");
  });

  it("el chip del estado usa el tono correcto", () => {
    expect(tonoPedido("ENTREGADO")).toBe("ok");
    expect(tonoPedido("CANCELADO")).toBe("fallido");
    expect(tonoPedido("DESPACHADO")).toBe("curso");
    expect(html(<ChipEstadoPedido estado="RECHAZADO" nombre="Rechazado" />)).toContain("chip-fallido");
  });
});

describe("HU-37: enlace 'Ver seguimiento' del bot", () => {
  it("lee ?pedido=<id> o el parámetro de inicio pedido_<id>", () => {
    expect(pedidoDelEnlace("?pedido=15")).toBe(15);
    expect(pedidoDelEnlace("", "pedido_8")).toBe(8);
    expect(pedidoDelEnlace("?tienda=7")).toBeNull();
    expect(pedidoDelEnlace("?pedido=0")).toBeNull();
    expect(pedidoDelEnlace("?pedido=abc")).toBeNull();
  });
});

describe("AC-130: aviso de productos omitidos", () => {
  it("lista cada producto con su motivo", () => {
    expect(textoOmitidos([{ nombre: "Leche", motivo: "Agotado" }, { nombre: "Queso", motivo: "Ya no está en el catálogo" }]))
      .toBe("Leche (Agotado), Queso (Ya no está en el catálogo)");
    expect(textoOmitidos([])).toBeNull();
  });
});

describe("cliente API de seguimiento (AC-125, AC-128, AC-129)", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "q=1&hash=h" } } };
    vi.spyOn(diagnostico, "reportar").mockImplementation(() => undefined);
    fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response("[]", { status: 200 })));
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("usa los endpoints del cliente autenticado con initData", async () => {
    await api.misPedidos();
    await api.pedido(5);
    await api.volverAPedir(5);
    const llamadas = fetchMock.mock.calls.map(([url, init]) => [url, init.method ?? "GET", init.headers.Authorization]);
    expect(llamadas).toEqual([
      ["/api/v1/pedidos", "GET", "tma q=1&hash=h"],
      ["/api/v1/pedidos/5", "GET", "tma q=1&hash=h"],
      ["/api/v1/pedidos/5/volver-a-pedir", "POST", "tma q=1&hash=h"],
    ]);
  });

  it("volver a pedir no se reintenta solo (no es idempotente)", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api.volverAPedir(5)).rejects.toMatchObject({ code: "SIN_CONEXION" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
