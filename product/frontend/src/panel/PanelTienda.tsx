// HU-41: panel de la tienda en la Mini App (modo tienda: /app/?panel=<tienda_id>) y HU-42 (gráfica de 7 días).
// Todo pasa por /api/v1/panel/... (initData + verificar_acceso); las acciones usan los mismos servicios del bot.
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type AccionPedido, type EstadoPedido, type PedidoPanel, type ResumenPanel, type VentasPanel } from "../api";
import { BotonAtras } from "../components/BotonesTelegram";
import { Cargando, Mensaje } from "../components/Comunes";
import { EstadoTienda, EstadoVacio } from "../components/Guia";
import { GraficaVentas, HojaConfirmacion, Indicadores, TarjetaTablero, TopProductos } from "../components/Panel";
import { pesos, tiempoTranscurrido } from "../logica";
import { vibrar } from "../telegram";

/** Refresca al abrir y cada vez que se vuelve a la Mini App. */
function useAlVolver(cargar: () => void) {
  useEffect(() => {
    cargar();
    const alVolver = () => document.visibilityState === "visible" && cargar();
    document.addEventListener("visibilitychange", alVolver);
    return () => document.removeEventListener("visibilitychange", alVolver);
  }, [cargar]);
}

const mensaje = (e: unknown, defecto: string) => (e instanceof ApiError ? e.message : defecto);

export function PanelTienda({ tiendaId }: { tiendaId: number }) {
  const [datos, setDatos] = useState<ResumenPanel | null>(null);
  const [ventas, setVentas] = useState<VentasPanel | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [columna, setColumna] = useState<EstadoPedido>("REGISTRADO");
  const [abierto, setAbierto] = useState<number | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const r = await api.panel(tiendaId);
      setDatos(r);
      if (r.es_admin) setVentas(await api.panelVentas(tiendaId));
    } catch (e) {
      setError(mensaje(e, "No pudimos cargar el panel"));
    } finally {
      setCargando(false);
    }
  }, [tiendaId]);
  useAlVolver(cargar);

  if (abierto !== null) {
    return (
      <PedidoDelPanel tiendaId={tiendaId} pedidoId={abierto}
                      onVolver={(texto) => { setAbierto(null); if (texto) { setAviso(texto); cargar(); } }} />
    );
  }

  if (!datos) {
    return (
      <div className="pantalla panel">
        {error ? (
          <EstadoVacio icono="🔒" titulo="No pudimos abrir el panel" detalle={error}
                       accion={<button className="boton" onClick={cargar}>Intentar de nuevo</button>} />
        ) : <Cargando texto="Abriendo tu panel…" />}
      </div>
    );
  }

  const actual = datos.tablero.find((c) => c.estado === columna) ?? datos.tablero[0];
  return (
    <div className="pantalla panel">
      <header className="panel-cabeza">
        <div>
          <span className="panel-rol">{datos.rol ?? "Equipo de la tienda"}</span>
          <h1>{datos.tienda.nombre}</h1>
          <EstadoTienda tienda={datos.tienda} />
        </div>
        <button className="icono-boton" onClick={cargar} disabled={cargando} aria-label="Actualizar">
          <span className={cargando ? "girando" : ""} aria-hidden>🔄</span>
        </button>
      </header>

      {aviso && <Mensaje tipo="ok">{aviso}</Mensaje>}
      {error && <Mensaje tipo="error">{error}</Mensaje>}

      <Indicadores datos={datos.indicadores} />

      <section className="seccion">
        <h2 className="subtitulo">Pedidos activos</h2>
        <nav className="pestanas" aria-label="Pedidos por estado" role="tablist">
          {datos.tablero.map((c) => (
            <button key={c.estado} role="tab" aria-selected={c.estado === actual.estado}
                    className={c.estado === actual.estado ? "pestana pestana-activa" : "pestana"}
                    onClick={() => setColumna(c.estado)}>
              {c.nombre}<span className={c.cantidad ? "pestana-contador pestana-contador-lleno" : "pestana-contador"}>{c.cantidad}</span>
            </button>
          ))}
        </nav>
        {actual.pedidos.length === 0 ? (
          <p className="tablero-vacio">✨ Nada en «{actual.nombre}» por ahora.</p>
        ) : (
          <ul className="tablero">
            {actual.pedidos.map((p) => (
              <li key={p.id}><TarjetaTablero pedido={p} estado={actual.estado} onAbrir={() => { setAviso(null); setAbierto(p.id); }} /></li>
            ))}
          </ul>
        )}
      </section>

      {(datos.indicadores.agotados > 0 || datos.indicadores.bajos > 0) && (
        <section className="seccion">
          <h2 className="subtitulo">Inventario</h2>
          <ul className="lista-simple">
            {datos.indicadores.agotados_lista.map((a) => <li key={a}>🔴 {a}</li>)}
            {datos.indicadores.bajos_lista.map((b) => <li key={b}>⚠️ {b}</li>)}
          </ul>
        </section>
      )}

      {datos.es_admin && ventas && (
        <section className="seccion">
          <h2 className="subtitulo">Ventas · {ventas.etiqueta}</h2>
          <GraficaVentas datos={ventas} />
          {ventas.hay_datos && (
            <>
              <h2 className="subtitulo subtitulo-espacio">Más pedidos</h2>
              <TopProductos productos={ventas.mas_pedidos} />
            </>
          )}
        </section>
      )}
    </div>
  );
}

function PedidoDelPanel({ tiendaId, pedidoId, onVolver }: {
  tiendaId: number; pedidoId: number; onVolver: (aviso?: string) => void;
}) {
  const [pedido, setPedido] = useState<PedidoPanel | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accion, setAccion] = useState<AccionPedido | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [comprobante, setComprobante] = useState<string | null>(null);
  const [domiciliario, setDomiciliario] = useState<number | null>(null);

  const cargar = useCallback(async () => {
    setError(null);
    try {
      setPedido(await api.panelPedido(tiendaId, pedidoId));
    } catch (e) {
      setError(mensaje(e, "No pudimos cargar el pedido"));
    }
  }, [tiendaId, pedidoId]);
  useAlVolver(cargar);
  useEffect(() => () => { if (comprobante) URL.revokeObjectURL(comprobante); }, [comprobante]);

  async function aplicar(motivo: string) {
    if (!accion) return;
    setOcupado(true);
    try {
      const nuevo = await api.panelCambiarEstado(tiendaId, pedidoId, accion.destino, motivo);
      vibrar("success");
      setAccion(null);
      onVolver(`Pedido #${pedidoId}: ahora está ${nuevo.estado_nombre}. Se avisó al cliente.`);
    } catch (e) {
      vibrar("error");
      setAccion(null);
      setError(mensaje(e, "No se pudo cambiar el estado"));
      cargar();
    } finally {
      setOcupado(false);
    }
  }

  async function asignar() {
    if (domiciliario === null) return;
    setOcupado(true);
    setError(null);
    try {
      setPedido(await api.panelAsignar(tiendaId, pedidoId, domiciliario));
      vibrar("success");
    } catch (e) {
      setError(mensaje(e, "No se pudo asignar el domiciliario"));
    } finally {
      setOcupado(false);
    }
  }

  async function verComprobante() {
    setError(null);
    try {
      setComprobante(await api.panelComprobante(tiendaId, pedidoId));
    } catch (e) {
      setError(mensaje(e, "No pudimos cargar el comprobante"));
    }
  }

  return (
    <>
      <BotonAtras onClick={() => onVolver()} />
      <div className="pantalla panel transicion">
        {!pedido ? (error ? <Mensaje tipo="error">{error}</Mensaje> : <Cargando texto="Cargando el pedido…" />) : (
          <>
            <header className="encabezado">
              <h1>Pedido #{pedido.id}</h1>
              <p className="pista">{pedido.estado_nombre} · {pedido.creado_en} · ⏱ {tiempoTranscurrido(pedido.minutos)}</p>
            </header>
            {error && <Mensaje tipo="error">{error}</Mensaje>}

            <section className="seccion datos-pedido">
              <div><span className="pista">Cliente</span><span>{pedido.cliente.nombre} · {pedido.cliente.telefono}</span></div>
              <div><span className="pista">Entrega</span><span>{pedido.modalidad_nombre}{pedido.direccion ? ` · ${pedido.direccion}` : ""}{pedido.zona ? ` (${pedido.zona})` : ""}</span></div>
              <div><span className="pista">Pago</span><span>{pedido.medio_pago_nombre}</span></div>
              {pedido.domiciliario && <div><span className="pista">Domiciliario</span><span>🛵 {pedido.domiciliario}</span></div>}
              {pedido.observaciones && <div><span className="pista">Notas</span><span>{pedido.observaciones}</span></div>}
            </section>

            {pedido.transferencia && (
              <section className={pedido.tiene_comprobante ? "seccion comprobante comprobante-ok" : "seccion comprobante"}>
                {pedido.tiene_comprobante ? (
                  <>
                    <span>🧾 Llegó el comprobante de la transferencia.</span>
                    {comprobante ? <img src={comprobante} alt={`Comprobante del pedido #${pedido.id}`} className="comprobante-img" />
                      : <button className="boton-secundario" onClick={verComprobante}>Ver comprobante</button>}
                  </>
                ) : <span>⏳ Esperando el comprobante del cliente: no se puede confirmar todavía.</span>}
              </section>
            )}

            <section className="seccion">
              <h2 className="subtitulo">Productos</h2>
              <ul className="lineas">
                {pedido.items.map((i, n) => (
                  <li key={n}><span>{i.cantidad} × {i.nombre} <span className="pista">({i.unidad})</span></span><span>{pesos(i.subtotal)}</span></li>
                ))}
              </ul>
              <div className="totales">
                {pedido.descuento > 0 && <div><span>Descuentos</span><span>−{pesos(pedido.descuento)}</span></div>}
                {pedido.costo_domicilio > 0 && <div><span>Domicilio</span><span>{pesos(pedido.costo_domicilio)}</span></div>}
                <div className="total"><span>Total</span><span>{pesos(pedido.total)}</span></div>
              </div>
            </section>

            {pedido.puede_asignar && (
              <section className="seccion">
                <h2 className="subtitulo">{pedido.domiciliario ? "Reasignar domiciliario" : "Asignar domiciliario"}</h2>
                {pedido.domiciliarios.length === 0 ? (
                  <p className="pista">No hay domiciliarios activos. Invítalos desde 👥 Personal en el bot.</p>
                ) : (
                  <div className="asignar">
                    <select value={domiciliario ?? ""} onChange={(e) => setDomiciliario(Number(e.target.value) || null)} aria-label="Domiciliario">
                      <option value="">Elige un domiciliario</option>
                      {pedido.domiciliarios.map((d) => <option key={d.usuario_id} value={d.usuario_id}>{d.nombre}</option>)}
                    </select>
                    <button className="boton" disabled={domiciliario === null || ocupado} onClick={asignar}>🛵 Asignar</button>
                  </div>
                )}
              </section>
            )}
            {pedido.entrega_domiciliario && <Mensaje tipo="info">🛵 El domiciliario marcará En camino y Entregado.</Mensaje>}

            {pedido.acciones.length > 0 && (
              <section className="acciones-pedido">
                {pedido.acciones.map((a) => (
                  <button key={a.destino}
                          className={a.destino === "RECHAZADO" || a.destino === "CANCELADO" ? "boton-secundario boton-peligro-suave" : "boton"}
                          onClick={() => setAccion(a)}>
                    {a.etiqueta}
                  </button>
                ))}
              </section>
            )}

            <section className="seccion">
              <h2 className="subtitulo">Historial</h2>
              <ul className="lista-simple">
                {pedido.historial.map((h, n) => (
                  <li key={n}><strong>{h.estado}</strong> · {h.fecha} <span className="pista">· {h.responsable}</span>
                    {h.motivo && <span className="bloque texto-error">Motivo: {h.motivo}</span>}</li>
                ))}
              </ul>
            </section>
          </>
        )}
      </div>
      {accion && (
        <HojaConfirmacion titulo={accion.etiqueta} texto={accion.confirmacion} etiqueta="Sí, continuar"
                          pideMotivo={accion.requiere_motivo} peligro={accion.requiere_motivo} ocupado={ocupado}
                          onConfirmar={aplicar} onCerrar={() => setAccion(null)} />
      )}
    </>
  );
}
