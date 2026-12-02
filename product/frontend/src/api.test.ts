// Cliente API: flujo "Ver resumen" (previsualizar) y clasificación de errores.
// Bug de producción: cualquier fallo se mostraba como "No hay conexión con la tienda".
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, diagnostico, pedir, TIEMPO_MAX_MS, validarPrevisualizacion, type Checkout } from "./api";
import ejemplo from "./contrato/previsualizar.ejemplo.json";

const CHECKOUT: Checkout = {
  modalidad: "DOMICILIO", zona_id: 1, direccion: "Calle 1 # 2-3", nombre: "Ana", telefono: "3001234567",
  medio_pago: "EFECTIVO", observaciones: "",
};

const json = (cuerpo: unknown, status = 200) =>
  new Response(JSON.stringify(cuerpo), { status, headers: { "Content-Type": "application/json" } });

const fallo = (p: Promise<unknown>): Promise<ApiError> =>
  p.then(() => { throw new Error("se esperaba un error"); }, (e) => e as ApiError);

let reportes: ReturnType<typeof vi.spyOn>;
let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "query_id=1&hash=abc" } } };
  reportes = vi.spyOn(diagnostico, "reportar").mockImplementation(() => undefined);
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("previsualizar (Ver resumen)", () => {
  it("hace POST a la URL correcta con initData y el cuerpo del checkout", async () => {
    fetchMock.mockResolvedValue(json(ejemplo));
    const v = await api.previsualizar(7, CHECKOUT);
    expect(v.resumen.total).toBe(ejemplo.resumen.total);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/tiendas/7/pedidos/previsualizar");
    expect(init.method).toBe("POST");
    expect(init.headers).toMatchObject({ Authorization: "tma query_id=1&hash=abc", "Content-Type": "application/json" });
    expect(JSON.parse(init.body)).toEqual({
      modalidad: "DOMICILIO", medio_pago: "EFECTIVO", nombre: "Ana", telefono: "3001234567",
      zona_id: 1, direccion: "Calle 1 # 2-3", observaciones: null,
    });
  });

  it("el ejemplo del contrato (generado por el backend) cumple la forma que usa Resumen.tsx", () => {
    expect(validarPrevisualizacion(ejemplo).resumen.zona?.tarifa).toBe(5000);
    const recogida = { ...ejemplo, resumen: { ...ejemplo.resumen, zona: null, descuento: 0, costo_domicilio: 0 } };
    expect(validarPrevisualizacion(recogida).resumen.zona).toBeNull();
  });

  it("una respuesta 200 sin la forma esperada es RESPUESTA_INVALIDA (no 'sin conexión')", async () => {
    fetchMock.mockResolvedValue(json({ detail: "algo" }));
    const e = await fallo(api.previsualizar(7, CHECKOUT));
    expect(e.code).toBe("RESPUESTA_INVALIDA");
    expect(e.message).not.toMatch(/conexión/);
    expect(reportes).toHaveBeenCalledWith(expect.objectContaining({ tipo: "RESPUESTA_INVALIDA" }));
  });

  it("reintenta una vez si la red falla y se recupera", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(json(ejemplo));
    const v = await api.previsualizar(7, CHECKOUT);
    expect(v.puede_confirmar).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(reportes).toHaveBeenCalledWith(expect.objectContaining({ tipo: "SIN_CONEXION", detalle: expect.stringContaining("Failed to fetch") }));
  });

  it("solo con falla de red real muestra 'No hay conexión' (tras reintentar)", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const e = await fallo(api.previsualizar(7, CHECKOUT));
    expect(e).toMatchObject({ status: 0, code: "SIN_CONEXION" });
    expect(e.message).toMatch(/No hay conexión/);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("registrar el pedido NO se reintenta (no es idempotente)", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const e = await fallo(api.registrar(7, CHECKOUT, ejemplo.resumen as never, true));
    expect(e.code).toBe("SIN_CONEXION");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("clasificación de errores HTTP", () => {
  it("muestra el message real del backend (409, 422)", async () => {
    fetchMock.mockResolvedValueOnce(json({ code: "TIENDA_CERRADA", message: "La tienda está cerrada." }, 409));
    expect(await fallo(pedir("/x", { method: "POST" }))).toMatchObject({ status: 409, code: "TIENDA_CERRADA", message: "La tienda está cerrada." });
    fetchMock.mockResolvedValueOnce(json({ code: "VALIDATION_ERROR", message: "Datos inválidos: zona_id: Input should be a valid integer" }, 422));
    expect((await fallo(pedir("/x", { method: "POST" }))).message).toBe("Datos inválidos: zona_id: Input should be a valid integer");
  });

  it("un 502/503 sin JSON (proxy de Render) indica el estado HTTP, no 'sin conexión'", async () => {
    fetchMock.mockResolvedValue(new Response("<html>Bad Gateway</html>", { status: 502 }));
    const e = await fallo(pedir("/x", { method: "POST" }));
    expect(e).toMatchObject({ status: 502, code: "HTTP_502" });
    expect(e.message).toContain("HTTP 502");
    expect(e.message).not.toMatch(/conexión/);
    expect(reportes).toHaveBeenCalledWith(expect.objectContaining({ tipo: "HTTP", estado: 502, detalle: expect.stringContaining("Bad Gateway") }));
  });

  it("un 200 que no es JSON es RESPUESTA_INVALIDA", async () => {
    fetchMock.mockResolvedValue(new Response("<!doctype html>", { status: 200 }));
    expect((await fallo(pedir("/x"))).code).toBe("RESPUESTA_INVALIDA");
  });

  it("204 sin cuerpo no es error", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    await expect(pedir("/x", { method: "POST" })).resolves.toBeUndefined();
  });

  it("sin respuesta a tiempo es TIEMPO_AGOTADO", async () => {
    vi.useFakeTimers();
    fetchMock.mockImplementation((_url: string, init: RequestInit) => new Promise((_, rechazar) => {
      init.signal?.addEventListener("abort", () => rechazar(new DOMException("aborted", "AbortError")));
    }));
    const promesa = fallo(pedir("/x", { method: "POST" }));
    await vi.advanceTimersByTimeAsync(TIEMPO_MAX_MS + 10);
    const e = await promesa;
    expect(e.code).toBe("TIEMPO_AGOTADO");
    expect(e.message).toMatch(/tardó demasiado/);
  });

  it("los fallos quedan en la consola", async () => {
    reportes.mockRestore();
    const consola = vi.spyOn(console, "error").mockImplementation(() => undefined);
    fetchMock.mockResolvedValue(new Response("oops", { status: 500 }));
    await fallo(pedir("/diagnostico/x", { method: "POST" }));   // /diagnostico: no se reenvía al backend
    expect(consola).toHaveBeenCalledWith("[api]", "HTTP", "POST", "/diagnostico/x", 500, "oops");
  });
});
