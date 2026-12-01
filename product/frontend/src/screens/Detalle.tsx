// RF-017: detalle del producto (AC-038) y agregar al carrito (AC-039, AC-040). Agotado: AC-076.
import { useEffect, useState } from "react";
import { api, ApiError, type Producto } from "../api";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Cantidad, Cargando, Foto, Mensaje, Precio } from "../components/Comunes";
import { useApp } from "../estado";
import { ahorro, limitarCantidad, maximoPermitido, pesos, promocionesAdicionales } from "../logica";
import { vibrar } from "../telegram";

export function Detalle({ productoId }: { productoId: number }) {
  const { tienda, setCarrito, volver, avisar } = useApp();
  const [producto, setProducto] = useState<Producto | null>(null);
  const [cantidad, setCantidad] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [agregando, setAgregando] = useState(false);

  useEffect(() => {
    api.producto(productoId).then(setProducto).catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar el producto"));
  }, [productoId]);

  async function agregar() {
    if (!tienda || !producto) return;
    setAgregando(true);
    setError(null);
    try {
      setCarrito(await api.agregar(tienda.id, producto.id, cantidad));
      vibrar("success");
      avisar(`${producto.nombre} agregado al carrito`);
      volver();
    } catch (e) {
      vibrar("error");
      setError(e instanceof ApiError ? e.message : "No se pudo agregar");
      api.producto(productoId).then(setProducto).catch(() => undefined); // refresca disponibilidad
    } finally {
      setAgregando(false);
    }
  }

  if (!producto) return <div className="pantalla">{error ? <Mensaje tipo="error">{error}</Mensaje> : <Cargando />}</div>;
  const max = maximoPermitido(producto.max_cantidad);

  return (
    <div className="pantalla">
      <Foto src={producto.foto_url} alt={producto.nombre} grande />
      <section className="detalle">
        {producto.categoria && <span className="pista">{producto.categoria}</span>}
        <h1>{producto.nombre}</h1>
        <p className="pista">{producto.unidad}</p>
        <p className="detalle-precio">
          <Precio precio={producto.precio} final={producto.precio_final} />
        </p>
        {producto.promocion && <span className="etiqueta etiqueta-promo">{producto.promocion}</span>}
        {ahorro(producto.precio, producto.precio_final) && (
          <span className="texto-ok">{ahorro(producto.precio, producto.precio_final)}</span>
        )}
        {promocionesAdicionales(producto.promocion, producto.promociones).length > 0 && (
          <div className="promos">
            <span className="pista">Promociones disponibles (se aplican en el carrito si cumples la condición):</span>
            <ul>
              {promocionesAdicionales(producto.promocion, producto.promociones).map((p) => <li key={p}>🏷 {p}</li>)}
            </ul>
          </div>
        )}
        {producto.descripcion && <p className="detalle-descripcion">{producto.descripcion}</p>}

        {producto.agregable ? (
          <>
            <p className="pista estado-ok">
              ● Disponible{producto.existencias != null ? ` · ${producto.existencias} ${producto.unidad}` : ""}
            </p>
            <div className="detalle-cantidad">
              <span>Cantidad</span>
              <Cantidad valor={cantidad} max={max} onCambio={(n) => setCantidad(limitarCantidad(n, producto.max_cantidad))} />
            </div>
          </>
        ) : (
          <Mensaje tipo="aviso">{producto.mensaje_disponibilidad ?? "Producto agotado"}</Mensaje>
        )}
        {error && <Mensaje tipo="error">{error}</Mensaje>}
      </section>

      <BotonPrincipal
        visible={producto.agregable}
        texto={`Agregar al carrito · ${pesos(producto.precio_final * cantidad)}`}
        cargando={agregando}
        onClick={agregar}
      />
    </div>
  );
}
