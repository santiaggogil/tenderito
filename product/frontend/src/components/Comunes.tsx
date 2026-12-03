import { useState } from "react";
import { pesos } from "../logica";
import { nombreUsuario } from "../telegram";

/**
 * Saludo discreto: "Hola, {nombre} 👋 · {rol} en {tienda}". El nombre viene de Telegram (solo para mostrar);
 * sin nombre queda "Hola 👋 · {rol}". Si el rol ya incluye la tienda (p. ej. la etiqueta que devuelve el panel:
 * "🏪 Administrador · Tienda"), no se repite.
 */
export function Saludo({ rol, tienda, nombre }: { rol: string; tienda?: string | null; nombre?: string | null }) {
  const quien = nombre === undefined ? nombreUsuario() : nombre;
  const enTienda = tienda && !rol.includes(tienda) ? ` en ${tienda}` : "";
  return (
    <p className="saludo">
      {quien ? `Hola, ${quien} 👋` : "Hola 👋"} · {rol}{enTienda}
    </p>
  );
}

export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return (
    <div className="cargando" role="status">
      <span className="spinner" aria-hidden /> {texto}
    </div>
  );
}

export function Mensaje({ tipo = "info", children }: { tipo?: "info" | "error" | "aviso" | "ok"; children: React.ReactNode }) {
  return <div className={`mensaje mensaje-${tipo}`}>{children}</div>;
}

export function Vacio({ titulo, detalle, accion }: { titulo: string; detalle?: string; accion?: React.ReactNode }) {
  return (
    <div className="vacio">
      <p className="vacio-titulo">{titulo}</p>
      {detalle && <p className="pista">{detalle}</p>}
      {accion}
    </div>
  );
}

export function Foto({ src, alt, grande = false }: { src: string; alt: string; grande?: boolean }) {
  const [fallo, setFallo] = useState(false);
  if (fallo) return <div className={grande ? "foto foto-grande foto-vacia" : "foto foto-vacia"} aria-label={alt}>🛒</div>;
  return <img className={grande ? "foto foto-grande" : "foto"} src={src} alt={alt} loading="lazy" onError={() => setFallo(true)} />;
}

export function Precio({ precio, final }: { precio: number; final: number }) {
  if (final < precio) {
    return (
      <span className="precio">
        <s className="pista">{pesos(precio)}</s> {pesos(final)}
      </span>
    );
  }
  return <span className="precio">{pesos(precio)}</span>;
}

interface PropsCantidad {
  valor: number;
  max: number;
  onCambio: (n: number) => void;
  deshabilitado?: boolean;
  min?: number;
}

export function Cantidad({ valor, max, onCambio, deshabilitado = false, min = 1 }: PropsCantidad) {
  return (
    <div className="cantidad" aria-label="Cantidad">
      <button type="button" disabled={deshabilitado || valor <= min} onClick={() => onCambio(valor - 1)} aria-label="Menos">
        −
      </button>
      <span>{valor}</span>
      <button type="button" disabled={deshabilitado || valor >= max} onClick={() => onCambio(valor + 1)} aria-label="Más">
        +
      </button>
    </div>
  );
}
