// HU-46: asistente del carrito (docs/SPEC-v1.3-asistente-carrito.md).
// Sugerencias híbridas (datos de la tienda + IA opcional). Es opcional: si falla o viene vacío no se muestra
// nada y el checkout sigue igual (AC-146, AC-147).
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Carrito, type SugerenciaCarrito } from "../api";
import { Foto, Precio } from "./Comunes";

/** Presentación (pura, para probarla sin navegador). Sin sugerencias no dibuja nada (AC-147). */
export function TarjetaSugerencias({ sugerencias, agregando, onAgregar }: {
  sugerencias: SugerenciaCarrito[];
  agregando: number | null;
  onAgregar: (productoId: number) => void;
}) {
  if (sugerencias.length === 0) return null;
  return (
    <section className="sugerencias-carrito" aria-label="Sugerencias para completar tu pedido">
      <h2 className="subtitulo">💡 Para completar tu pedido</h2>
      <ul className="sugerencias-lista">
        {sugerencias.slice(0, 3).map((s) => (
          <li key={s.producto_id} className="sugerencia">
            <Foto src={s.foto} alt={s.nombre} />
            <span className="sugerencia-info">
              <strong>{s.nombre}</strong>
              <span className="sugerencia-mensaje">{s.mensaje}</span>
              <Precio precio={s.precio_anterior ?? s.precio} final={s.precio} />
            </span>
            <button className="boton-agregar" disabled={agregando !== null} onClick={() => onAgregar(s.producto_id)}
                    aria-label={`Agregar ${s.nombre} al carrito`}>
              {agregando === s.producto_id ? "…" : "+ Agregar"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Sugerencias del carrito; cualquier error se traga y devuelve [] (AC-146: nunca bloquea el checkout). */
export async function obtenerSugerencias(tiendaId: number): Promise<SugerenciaCarrito[]> {
  try {
    return (await api.sugerenciasCarrito(tiendaId)).sugerencias ?? [];
  } catch {
    return [];
  }
}

/** "+ Agregar": la misma llamada de agregar al carrito de la Mini App y, después, sugerencias nuevas. */
export async function agregarSugerencia(tiendaId: number, productoId: number): Promise<{
  carrito: Carrito; sugerencias: SugerenciaCarrito[];
}> {
  const carrito = await api.agregar(tiendaId, productoId, 1);
  return { carrito, sugerencias: await obtenerSugerencias(tiendaId) };
}

/**
 * Pide las sugerencias al abrir el carrito y otra vez después de agregar una (no en cada cambio de cantidad,
 * RNF-007). ``agregar`` es la misma función de agregar al carrito de la Mini App.
 */
export function SugerenciasCarrito({ tiendaId, onCarrito, onAviso }: {
  tiendaId: number;
  onCarrito: (c: Carrito) => void;
  onAviso?: (texto: string) => void;
}) {
  const [sugerencias, setSugerencias] = useState<SugerenciaCarrito[]>([]);
  const [cargando, setCargando] = useState(true);
  const [agregando, setAgregando] = useState<number | null>(null);
  const vigente = useRef(true);

  const cargar = useCallback(async () => {
    const lista = await obtenerSugerencias(tiendaId);
    if (vigente.current) {
      setSugerencias(lista);
      setCargando(false);
    }
  }, [tiendaId]);

  useEffect(() => {
    vigente.current = true;
    cargar();
    return () => {
      vigente.current = false;
    };
  }, [cargar]);

  async function agregar(productoId: number) {
    setAgregando(productoId);
    try {
      const r = await agregarSugerencia(tiendaId, productoId);
      onCarrito(r.carrito);
      onAviso?.("Agregado al carrito 🛒");
      if (vigente.current) setSugerencias(r.sugerencias);
    } catch {
      onAviso?.("No se pudo agregar ese producto");
    } finally {
      setAgregando(null);
    }
  }

  if (cargando) return <p className="pista sugerencias-cargando" aria-live="polite">💡 Buscando ideas para tu pedido…</p>;
  return <TarjetaSugerencias sugerencias={sugerencias} agregando={agregando} onAgregar={agregar} />;
}
