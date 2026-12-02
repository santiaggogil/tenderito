// HU-44: asistente de compra con IA en el catálogo (AC-141 a AC-143).
// Solo se muestra si la tienda tiene IA activa (BR-035); si falla, informa y el catálogo sigue igual.
import { useState } from "react";
import { api, ApiError, type RespuestaAsistente } from "../api";
import { useApp } from "../estado";
import { ESPERA_ASISTENTE_MS, consultaAsistenteValida } from "../logica";
import { vibrar } from "../telegram";
import { Foto, Precio } from "./Comunes";

/** Presentación de las sugerencias (pura, para probarla sin navegador). */
export function SugerenciasAsistente({ respuesta, agregando, onAgregar, onVer }: {
  respuesta: RespuestaAsistente;
  agregando: number | null;
  onAgregar: (productoId: number) => void;
  onVer: (productoId: number) => void;
}) {
  return (
    <div className="asistente-respuesta" role="status">
      <p className="asistente-explicacion">✨ {respuesta.explicacion}</p>
      {respuesta.productos.length > 0 && (
        <ul className="asistente-lista">
          {respuesta.productos.map((p) => (
            <li key={p.id} className="asistente-item">
              <button className="asistente-ver" onClick={() => onVer(p.id)} aria-label={`Ver ${p.nombre}`}>
                <Foto src={p.foto_url} alt={p.nombre} />
              </button>
              <span className="asistente-info">
                <strong>{p.nombre}</strong>
                <span className="pista">{p.unidad}</span>
                <Precio precio={p.precio} final={p.precio_final} />
              </span>
              <button className="boton-agregar" disabled={agregando !== null} onClick={() => onAgregar(p.id)}
                      aria-label={`Agregar ${p.nombre} al carrito`}>
                {agregando === p.id ? "…" : "+ Agregar"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Asistente() {
  const { tienda, setCarrito, avisar, ir } = useApp();
  const [consulta, setConsulta] = useState("");
  const [respuesta, setRespuesta] = useState<RespuestaAsistente | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pensando, setPensando] = useState(false);
  const [enPausa, setEnPausa] = useState(false);
  const [agregando, setAgregando] = useState<number | null>(null);

  if (!tienda?.asistente) return null;

  async function preguntar(e: React.FormEvent) {
    e.preventDefault();
    if (!consultaAsistenteValida(consulta) || pensando || enPausa) return;
    setPensando(true);
    setError(null);
    setRespuesta(null);
    // RNF-007: una consulta cada pocos segundos (el backend también lo controla).
    setEnPausa(true);
    window.setTimeout(() => setEnPausa(false), ESPERA_ASISTENTE_MS);
    try {
      setRespuesta(await api.asistente(tienda!.id, consulta.trim()));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "El asistente no respondió. Busca en el catálogo como siempre.");
    } finally {
      setPensando(false);
    }
  }

  async function agregar(productoId: number) {
    setAgregando(productoId);
    try {
      setCarrito(await api.agregar(tienda!.id, productoId, 1));  // AC-142: un toque
      vibrar("success");
      avisar("Agregado al carrito 🛒");
    } catch (err) {
      vibrar("error");
      avisar(err instanceof ApiError ? err.message : "No se pudo agregar");
    } finally {
      setAgregando(null);
    }
  }

  return (
    <section className="asistente">
      <form className="asistente-form" onSubmit={preguntar}>
        <input
          type="text"
          maxLength={200}
          value={consulta}
          onChange={(e) => setConsulta(e.target.value)}
          placeholder="✨ ¿Qué necesitas? (ej.: algo para un desayuno)"
          aria-label="Pregúntale al asistente qué necesitas"
        />
        <button className="boton asistente-boton" type="submit"
                disabled={!consultaAsistenteValida(consulta) || pensando || enPausa}>
          {pensando ? <span className="spinner spinner-claro" aria-hidden /> : "Pedir ideas"}
        </button>
      </form>
      {pensando && <p className="pista asistente-pensando">✨ Buscando en el catálogo de {tienda.nombre}…</p>}
      {error && <p className="asistente-error">😕 {error}</p>}
      {respuesta && (
        <SugerenciasAsistente respuesta={respuesta} agregando={agregando} onAgregar={agregar}
                              onVer={(id) => ir({ tipo: "detalle", productoId: id })} />
      )}
    </section>
  );
}
