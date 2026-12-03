// RF-014: buscar y seleccionar una tienda (AC-033, AC-034, AC-074).
import { useEffect, useRef, useState } from "react";
import { api, ApiError, type Tienda, type TiendaInfo } from "../api";
import { Cargando, Mensaje, Saludo } from "../components/Comunes";
import { EstadoTienda, EstadoVacio } from "../components/Guia";
import { useApp } from "../estado";

export function Tiendas() {
  const { abrirTienda, ir, mensajeEnlace } = useApp();
  const [q, setQ] = useState("");
  const [resultados, setResultados] = useState<Tienda[] | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ultima, setUltima] = useState<TiendaInfo | null>(null);
  const [abriendo, setAbriendo] = useState<number | null>(null);
  const entrada = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const id = Number(localStorage.getItem("ultima_tienda"));
    if (id) api.tienda(id).then(setUltima).catch(() => localStorage.removeItem("ultima_tienda"));
  }, []);

  async function buscar(texto: string) {
    if (!/[\p{L}\p{N}]/u.test(texto)) {
      setResultados(null);
      setError(texto.trim() ? "Escribe al menos una letra o número para buscar" : null);
      return;
    }
    setBuscando(true);
    setError(null);
    try {
      setResultados(await api.buscarTiendas(texto));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo buscar");
    } finally {
      setBuscando(false);
    }
  }

  // Búsqueda mientras escribe (con pausa) o al enviar.
  useEffect(() => {
    const t = window.setTimeout(() => q.trim() && buscar(q), 350);
    return () => window.clearTimeout(t);
  }, [q]);

  async function elegir(id: number) {
    setAbriendo(id);
    try {
      await abrirTienda(id);
      ir({ tipo: "catalogo" });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo abrir la tienda");
    } finally {
      setAbriendo(null);
    }
  }

  return (
    <div className="pantalla">
      <header className="encabezado">
        <Saludo rol="Cliente" />
        <h1>¿Dónde compramos hoy?</h1>
        <p className="pista">Busca la tienda de tu barrio por su nombre.</p>
      </header>

      <form
        className="buscador"
        onSubmit={(e) => {
          e.preventDefault();
          entrada.current?.blur();
          buscar(q);
        }}
      >
        <input
          ref={entrada}
          type="search"
          inputMode="search"
          placeholder="Nombre de la tienda"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Buscar tienda"
        />
      </form>

      {mensajeEnlace && !resultados && <Mensaje tipo="aviso">{mensajeEnlace}</Mensaje>}
      {error && <Mensaje tipo="error">{error}</Mensaje>}
      {buscando && <Cargando texto="Buscando…" />}

      {!buscando && resultados && resultados.length === 0 && (
        <EstadoVacio
          icono="🔎"
          titulo={`No encontramos tiendas con «${q.trim()}»`}
          detalle="Revisa el nombre o prueba con una palabra más corta, como «Rosa» o «Mercado»."
          accion={
            <button className="boton-secundario" onClick={() => { setQ(""); setResultados(null); entrada.current?.focus(); }}>
              Buscar otra tienda
            </button>
          }
        />
      )}

      {!buscando && resultados && resultados.length > 0 && (
        <ul className="lista">
          {resultados.map((t) => (
            <li key={t.id}>
              <button className="fila" onClick={() => elegir(t.id)} disabled={abriendo !== null}>
                <span className="fila-principal">
                  <strong>{t.nombre}</strong>
                  <span className="pista">{t.categoria} · {t.direccion}</span>
                  <EstadoTienda tienda={t} compacto />
                </span>
                <span className="chevron">{abriendo === t.id ? <span className="spinner" aria-hidden /> : "›"}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {!resultados && !buscando && ultima && (
        <section className="seccion">
          <h2 className="subtitulo">Seguir comprando</h2>
          <button className="fila" onClick={() => elegir(ultima.id)} disabled={abriendo !== null}>
            <span className="fila-principal">
              <strong>{ultima.nombre}</strong>
              <EstadoTienda tienda={ultima} compacto />
            </span>
            <span className="chevron">›</span>
          </button>
        </section>
      )}
    </div>
  );
}
