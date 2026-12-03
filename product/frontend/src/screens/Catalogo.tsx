// RF-015 / RF-016: categorías y búsqueda de productos (AC-035, AC-075, AC-036, AC-037).
import { useEffect, useState } from "react";
import { api, ApiError, type Categoria, type Producto } from "../api";
import { Asistente } from "../components/Asistente";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Cargando, Foto, Mensaje, Precio, Saludo } from "../components/Comunes";
import { EstadoTienda, EstadoVacio } from "../components/Guia";
import { useApp } from "../estado";
import { avisoCierre, pesos } from "../logica";

export function Catalogo() {
  const { tienda, carrito, ir, reiniciarEn } = useApp();
  const [categorias, setCategorias] = useState<Categoria[]>([]);
  const [categoria, setCategoria] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [productos, setProductos] = useState<Producto[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (tienda) api.categorias(tienda.id).then(setCategorias).catch(() => setCategorias([]));
  }, [tienda]);

  useEffect(() => {
    const t = window.setTimeout(() => setBusqueda(/[\p{L}\p{N}]/u.test(q) ? q.trim() : ""), 300);
    return () => window.clearTimeout(t);
  }, [q]);

  useEffect(() => {
    if (!tienda) return;
    let vigente = true;
    setProductos(null);
    setError(null);
    api
      .productos(tienda.id, { categoria: busqueda ? null : categoria, q: busqueda || undefined })
      .then((p) => vigente && setProductos(p))
      .catch((e) => vigente && setError(e instanceof ApiError ? e.message : "No se pudo cargar el catálogo"));
    return () => {
      vigente = false;
    };
  }, [tienda, categoria, busqueda]);

  if (!tienda) return null;
  const nombreCategoria = categorias.find((c) => c.id === categoria)?.nombre;
  const items = carrito?.cantidad_items ?? 0;

  return (
    <div className="pantalla">
      <header className="encabezado">
        <Saludo rol="Cliente" tienda={tienda.nombre} />
        <h1>{tienda.nombre}</h1>
        <EstadoTienda tienda={tienda} />
        {tienda.cerrada_temporalmente ? (
          <Mensaje tipo="aviso">
            {avisoCierre(tienda)}. Puedes ver el catálogo, pero la tienda no recibe pedidos por ahora.
          </Mensaje>
        ) : (
          !tienda.abierta && <p className="pista">Puedes explorar y armar tu carrito; confirmarás cuando abra.</p>
        )}
      </header>

      <Asistente />

      <div className="buscador">
        <input type="search" placeholder={`Buscar en ${tienda.nombre}`} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Buscar producto" />
      </div>

      {!busqueda && (
        <nav className="chips" aria-label="Categorías">
          <button className={categoria === null ? "chip chip-activo" : "chip"} onClick={() => setCategoria(null)}>
            Todo
          </button>
          {categorias.map((c) => (
            <button key={c.id} className={categoria === c.id ? "chip chip-activo" : "chip"} onClick={() => setCategoria(c.id)}>
              {c.nombre}
            </button>
          ))}
        </nav>
      )}

      {error && <Mensaje tipo="error">{error}</Mensaje>}
      {!productos && !error && <Cargando />}

      {productos && productos.length === 0 && (
        busqueda ? (
          <EstadoVacio
            icono="🔎"
            titulo={`Sin resultados para «${busqueda}»`}
            detalle="Prueba con otro nombre o revisa todas las categorías."
            accion={<button className="boton-secundario" onClick={() => setQ("")}>Ver todo el catálogo</button>}
          />
        ) : categoria !== null ? (
          <EstadoVacio
            icono="🧺"
            titulo={`No hay productos en ${nombreCategoria ?? "esta categoría"}`}
            detalle="La tienda aún no tiene productos aquí. Mira las demás categorías."
            accion={<button className="boton-secundario" onClick={() => setCategoria(null)}>Ver todos los productos</button>}
          />
        ) : (
          <EstadoVacio
            icono="🏪"
            titulo="Esta tienda aún no tiene productos"
            detalle="Vuelve pronto o busca otra tienda de tu barrio."
            accion={<button className="boton-secundario" onClick={() => reiniciarEn({ tipo: "tiendas" })}>Buscar otra tienda</button>}
          />
        )
      )}

      {productos && productos.length > 0 && (
        <ul className="grilla">
          {productos.map((p) => (
            <li key={p.id}>
              <button className={p.disponible ? "tarjeta" : "tarjeta tarjeta-agotada"} onClick={() => ir({ tipo: "detalle", productoId: p.id })}>
                <Foto src={p.foto_url} alt={p.nombre} />
                <span className="tarjeta-nombre">{p.nombre}</span>
                <span className="pista">{p.unidad}</span>
                <span className="tarjeta-pie">
                  <Precio precio={p.precio} final={p.precio_final} />
                  {!p.disponible && <span className="etiqueta etiqueta-agotado">Agotado</span>}
                </span>
                {p.promocion && <span className="etiqueta etiqueta-promo">{p.promocion}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}

      <BotonPrincipal
        visible={items > 0}
        texto={`Ver carrito (${items}) · ${pesos(carrito?.total ?? 0)}`}
        onClick={() => ir({ tipo: "carrito" })}
      />
    </div>
  );
}
