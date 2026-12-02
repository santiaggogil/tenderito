// HU-37 / AC-125: "Mis pedidos" con el estado actual de cada uno (todas las tiendas).
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type PedidoResumen } from "../api";
import { Cargando, Mensaje } from "../components/Comunes";
import { ChipEstadoPedido, EstadoVacio } from "../components/Guia";
import { useApp } from "../estado";
import { pesos } from "../logica";

export function MisPedidos() {
  const { ir, reiniciarEn, tienda } = useApp();
  const [pedidos, setPedidos] = useState<PedidoResumen[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      setPedidos(await api.misPedidos());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No pudimos cargar tus pedidos");
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  return (
    <div className="pantalla">
      <header className="encabezado encabezado-fila">
        <div>
          <h1>Mis pedidos</h1>
          <p className="pista">Toca un pedido para ver su seguimiento.</p>
        </div>
        <button className="icono-boton" onClick={cargar} disabled={cargando} aria-label="Actualizar">
          <span className={cargando ? "girando" : ""} aria-hidden>🔄</span>
        </button>
      </header>

      {error && <Mensaje tipo="error">{error}</Mensaje>}
      {!pedidos && !error && <Cargando texto="Buscando tus pedidos…" />}

      {pedidos && pedidos.length === 0 && (
        <EstadoVacio
          icono="🧾"
          titulo="Aún no tienes pedidos"
          detalle="Cuando hagas tu primer pedido, aquí verás en qué va."
          accion={
            <button className="boton" onClick={() => (tienda ? reiniciarEn({ tipo: "catalogo" }) : reiniciarEn({ tipo: "tiendas" }))}>
              {tienda ? `Ver catálogo de ${tienda.nombre}` : "Buscar una tienda"}
            </button>
          }
        />
      )}

      {pedidos && pedidos.length > 0 && (
        <ul className="tarjetas">
          {pedidos.map((p) => (
            <li key={p.id}>
              <button className="tarjeta-pedido" onClick={() => ir({ tipo: "pedido", pedidoId: p.id })}>
                <span className="tarjeta-pedido-cabeza">
                  <strong>#{p.id} · {p.tienda}</strong>
                  <ChipEstadoPedido estado={p.estado} nombre={p.estado_nombre} />
                </span>
                <span className="pista">{p.descripcion}</span>
                <span className="tarjeta-pedido-pie">
                  <span className="pista">{p.creado_en} · {p.cantidad_items} producto{p.cantidad_items === 1 ? "" : "s"}</span>
                  <strong>{pesos(p.total)}</strong>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
