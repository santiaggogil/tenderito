// Estado de la Mini App: pila de pantallas, tienda elegida, carrito y formulario de checkout.
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { api, type Carrito, type Checkout, type PedidoRegistrado, type TiendaInfo } from "./api";

export type Pantalla =
  | { tipo: "tiendas" }
  | { tipo: "catalogo" }
  | { tipo: "detalle"; productoId: number }
  | { tipo: "carrito" }
  | { tipo: "checkout" }
  | { tipo: "resumen" }
  | { tipo: "confirmado"; pedido: PedidoRegistrado };

interface Estado {
  pantalla: Pantalla;
  puedeVolver: boolean;
  ir: (p: Pantalla) => void;
  volver: () => void;
  reiniciarEn: (p: Pantalla) => void;
  tienda: TiendaInfo | null;
  abrirTienda: (id: number) => Promise<void>;
  carrito: Carrito | null;
  setCarrito: (c: Carrito) => void;
  refrescarCarrito: () => Promise<Carrito | null>;
  checkout: Checkout | null;
  setCheckout: (c: Checkout) => void;
  aviso: string | null;
  avisar: (texto: string) => void;
}

const Contexto = createContext<Estado | null>(null);

export function ProveedorEstado({ children }: { children: React.ReactNode }) {
  const [pila, setPila] = useState<Pantalla[]>([{ tipo: "tiendas" }]);
  const [tienda, setTienda] = useState<TiendaInfo | null>(null);
  const [carrito, setCarrito] = useState<Carrito | null>(null);
  const [checkout, setCheckout] = useState<Checkout | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const ir = useCallback((p: Pantalla) => setPila((s) => [...s, p]), []);
  const volver = useCallback(() => setPila((s) => (s.length > 1 ? s.slice(0, -1) : s)), []);
  const reiniciarEn = useCallback((p: Pantalla) => setPila(p.tipo === "tiendas" ? [p] : [{ tipo: "tiendas" }, p]), []);

  const avisar = useCallback((texto: string) => {
    setAviso(texto);
    window.setTimeout(() => setAviso((actual) => (actual === texto ? null : actual)), 2500);
  }, []);

  const abrirTienda = useCallback(async (id: number) => {
    const [info, c] = await Promise.all([api.tienda(id), api.carrito(id)]);
    setTienda(info);
    setCarrito(c);
    setCheckout(null);
    localStorage.setItem("ultima_tienda", String(id));
  }, []);

  const refrescarCarrito = useCallback(async () => {
    if (!tienda) return null;
    const c = await api.carrito(tienda.id);
    setCarrito(c);
    return c;
  }, [tienda]);

  const valor = useMemo<Estado>(
    () => ({
      pantalla: pila[pila.length - 1],
      puedeVolver: pila.length > 1,
      ir,
      volver,
      reiniciarEn,
      tienda,
      abrirTienda,
      carrito,
      setCarrito,
      refrescarCarrito,
      checkout,
      setCheckout,
      aviso,
      avisar,
    }),
    [pila, ir, volver, reiniciarEn, tienda, abrirTienda, carrito, refrescarCarrito, checkout, aviso, avisar],
  );
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

export function useApp(): Estado {
  const ctx = useContext(Contexto);
  if (!ctx) throw new Error("useApp fuera de ProveedorEstado");
  return ctx;
}
