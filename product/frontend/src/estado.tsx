// Estado de la Mini App: pila de pantallas, tienda elegida, carrito y formulario de checkout.
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Carrito, type Checkout, type Omitido, type PedidoRegistrado, type TiendaInfo } from "./api";
import { pedidoDelEnlace, tiendaDelEnlace } from "./logica";
import { parametroInicio } from "./telegram";

export type Pantalla =
  | { tipo: "tiendas" }
  | { tipo: "catalogo" }
  | { tipo: "detalle"; productoId: number }
  | { tipo: "carrito"; aviso?: string; omitidos?: Omitido[] }
  | { tipo: "checkout" }
  | { tipo: "resumen" }
  | { tipo: "confirmado"; pedido: PedidoRegistrado }
  | { tipo: "misPedidos" }
  | { tipo: "pedido"; pedidoId: number };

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
  /** HU-38: la Mini App se abrió con el enlace de una tienda y la está cargando. */
  abriendoEnlace: boolean;
  /** AC-117: por qué no se pudo abrir la tienda del enlace (se muestra en la búsqueda). */
  mensajeEnlace: string | null;
}

const Contexto = createContext<Estado | null>(null);

export function ProveedorEstado({ children }: { children: React.ReactNode }) {
  // HU-37: "Ver seguimiento" (bot) abre la Mini App con ?pedido=<id> directo en el detalle.
  const [pila, setPila] = useState<Pantalla[]>(() => {
    const pedido = pedidoDelEnlace(window.location.search, parametroInicio());
    return pedido ? [{ tipo: "tiendas" }, { tipo: "misPedidos" }, { tipo: "pedido", pedidoId: pedido }] : [{ tipo: "tiendas" }];
  });
  const [tienda, setTienda] = useState<TiendaInfo | null>(null);
  const [carrito, setCarrito] = useState<Carrito | null>(null);
  const [checkout, setCheckout] = useState<Checkout | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [tiendaEnlace] = useState<number | null>(() => tiendaDelEnlace(window.location.search, parametroInicio()));
  const [abriendoEnlace, setAbriendoEnlace] = useState(tiendaEnlace !== null);
  const [mensajeEnlace, setMensajeEnlace] = useState<string | null>(null);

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

  // AC-116 / AC-117: enlace del QR → directo al catálogo de esa tienda, o a la búsqueda con un mensaje claro.
  useEffect(() => {
    if (tiendaEnlace === null) return;
    let vigente = true;
    (async () => {
      try {
        const info = await api.tienda(tiendaEnlace);
        if (info.publicada === false) {
          throw new ApiError(404, "TIENDA_NO_DISPONIBLE", "Esa tienda todavía no está disponible.");
        }
        await abrirTienda(tiendaEnlace);
        if (vigente) setPila([{ tipo: "tiendas" }, { tipo: "catalogo" }]);
      } catch (e) {
        const motivo = e instanceof ApiError && e.status === 404 ? "Esa tienda no existe o todavía no está disponible." : "No pudimos abrir la tienda del enlace.";
        if (vigente) setMensajeEnlace(`${motivo} Busca otra tienda aquí.`);
      } finally {
        if (vigente) setAbriendoEnlace(false);
      }
    })();
    return () => {
      vigente = false;
    };
  }, [tiendaEnlace, abrirTienda]);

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
      abriendoEnlace,
      mensajeEnlace,
    }),
    [pila, ir, volver, reiniciarEn, tienda, abrirTienda, carrito, refrescarCarrito, checkout, aviso, avisar,
     abriendoEnlace, mensajeEnlace],
  );
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

export function useApp(): Estado {
  const ctx = useContext(Contexto);
  if (!ctx) throw new Error("useApp fuera de ProveedorEstado");
  return ctx;
}
