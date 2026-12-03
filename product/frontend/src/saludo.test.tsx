// Saludo con el nombre del usuario de Telegram y el rol con el que actúa (solo visual).
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";
import type { ResumenPanel } from "./api";
import { Saludo } from "./components/Comunes";
import { SaludoPanel } from "./components/Panel";
import { nombreUsuario } from "./telegram";

const html = (el: React.ReactElement) => renderToStaticMarkup(el);
const conUsuario = (user?: { id: number; first_name: string }) => {
  (globalThis as unknown as { window: unknown }).window = { Telegram: { WebApp: { initData: "q=1", initDataUnsafe: { user } } } };
};

// Fuera de Telegram hay window pero no window.Telegram.
const fueraDeTelegram = () => {
  (globalThis as unknown as { window: unknown }).window = {};
};

afterEach(fueraDeTelegram);

describe("nombreUsuario", () => {
  it("toma first_name de initDataUnsafe.user", () => {
    conUsuario({ id: 900, first_name: "Lucía" });
    expect(nombreUsuario()).toBe("Lucía");
  });

  it("es null fuera de Telegram o sin usuario", () => {
    fueraDeTelegram();
    expect(nombreUsuario()).toBeNull();
    conUsuario(undefined);
    expect(nombreUsuario()).toBeNull();
    conUsuario({ id: 1, first_name: "   " });
    expect(nombreUsuario()).toBeNull();
  });
});

describe("Saludo", () => {
  it("con nombre (del usuario real de Telegram)", () => {
    conUsuario({ id: 900, first_name: "Lucía" });
    expect(html(<Saludo rol="Cliente" />)).toBe('<p class="saludo">Hola, Lucía 👋 · Cliente</p>');
  });

  it("sin nombre no se rompe", () => {
    fueraDeTelegram();
    expect(html(<Saludo rol="Cliente" />)).toBe('<p class="saludo">Hola 👋 · Cliente</p>');
  });

  it("con y sin tienda", () => {
    expect(html(<Saludo rol="Cliente" tienda="Tienda Doña Rosa" nombre="Ana" />))
      .toBe('<p class="saludo">Hola, Ana 👋 · Cliente en Tienda Doña Rosa</p>');
    expect(html(<Saludo rol="Cliente" tienda={null} nombre="Ana" />)).toBe('<p class="saludo">Hola, Ana 👋 · Cliente</p>');
  });
});

describe("Saludo del panel", () => {
  const resumen = (rol: string | null): Pick<ResumenPanel, "rol" | "tienda"> => ({
    rol,
    tienda: { id: 7, nombre: "Tienda Doña Rosa", abierta: true, mensaje_horario: "Abierta" },
  });

  it("usa el rol que devuelve la API sin repetir la tienda", () => {
    conUsuario({ id: 123, first_name: "Rosa" });
    expect(html(<SaludoPanel resumen={resumen("🏪 Administrador · Tienda Doña Rosa")} />))
      .toBe('<p class="saludo">Hola, Rosa 👋 · 🏪 Administrador · Tienda Doña Rosa</p>');
    expect(html(<SaludoPanel resumen={resumen("👷 Empleado · Tienda Doña Rosa (pedidos)")} nombre="Juan" />))
      .toBe('<p class="saludo">Hola, Juan 👋 · 👷 Empleado · Tienda Doña Rosa (pedidos)</p>');
  });

  it("si la API no trae rol, no lo inventa", () => {
    expect(html(<SaludoPanel resumen={resumen(null)} nombre={null} />))
      .toBe('<p class="saludo">Hola 👋 · Equipo de la tienda en Tienda Doña Rosa</p>');
  });
});
