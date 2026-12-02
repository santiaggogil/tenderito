// HU-37: seguimiento visual del pedido (AC-126 a AC-128) y HU-39: volver a pedir (AC-129, AC-130).
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type PedidoDetalle } from "../api";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Cargando, Mensaje } from "../components/Comunes";
import { ChipEstadoPedido, LineaTiempo } from "../components/Guia";
import { HojaConfirmacion } from "../components/Panel";
import { useApp } from "../estado";
import { pesos } from "../logica";
import { vibrar } from "../telegram";

export function Pedido({ pedidoId }: { pedidoId: number }) {
  const { abrirTienda, reiniciarEn, ir, setCarrito } = useApp();
  const [pedido, setPedido] = useState<PedidoDetalle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actualizando, setActualizando] = useState(false);
  const [repitiendo, setRepitiendo] = useState(false);
  const [actualizado, setActualizado] = useState<Date | null>(null);
  const [confirmarCancelacion, setConfirmarCancelacion] = useState(false);
  const [cancelando, setCancelando] = useState(false);

  const cargar = useCallback(async () => {
    setActualizando(true);
    setError(null);
    try {
      setPedido(await api.pedido(pedidoId));
      setActualizado(new Date());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No pudimos cargar el pedido");
    } finally {
      setActualizando(false);
    }
  }, [pedidoId]);

  // AC-128: se actualiza al abrir y al volver a la Mini App (p. ej. después de leer una notificación).
  useEffect(() => {
    cargar();
    const alVolver = () => document.visibilityState === "visible" && cargar();
    document.addEventListener("visibilitychange", alVolver);
    return () => document.removeEventListener("visibilitychange", alVolver);
  }, [cargar]);

  /** AC-085: solo en Registrado (el backend lo valida con la misma máquina de estados que el bot). */
  async function cancelar() {
    setCancelando(true);
    setError(null);
    try {
      setPedido(await api.cancelarPedido(pedidoId));
      setActualizado(new Date());
      vibrar("success");
    } catch (e) {
      vibrar("error");
      setError(e instanceof ApiError ? e.message : "No pudimos cancelar el pedido");
      await cargar();
    } finally {
      setCancelando(false);
      setConfirmarCancelacion(false);
    }
  }

  async function volverAPedir() {
    if (!pedido) return;
    setRepitiendo(true);
    setError(null);
    try {
      const r = await api.volverAPedir(pedido.id);
      if (r.agregados.length === 0) {
        vibrar("warning");
        setError(`${r.mensaje} ${r.omitidos.map((o) => `${o.nombre}: ${o.motivo}`).join(" · ")}`);
        return;
      }
      await abrirTienda(r.tienda_id);
      setCarrito(r.carrito);
      vibrar("success");
      reiniciarEn({ tipo: "catalogo" });
      ir({ tipo: "carrito", aviso: r.mensaje, omitidos: r.omitidos });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No pudimos repetir el pedido");
    } finally {
      setRepitiendo(false);
    }
  }

  if (!pedido) {
    return <div className="pantalla">{error ? <Mensaje tipo="error">{error}</Mensaje> : <Cargando texto="Cargando tu pedido…" />}</div>;
  }

  return (
    <div className="pantalla">
      <header className="encabezado encabezado-fila">
        <div>
          <h1>Pedido #{pedido.id}</h1>
          <p className="pista">{pedido.tienda} · {pedido.creado_en}</p>
        </div>
        <button className="icono-boton" onClick={cargar} disabled={actualizando} aria-label="Actualizar">
          <span className={actualizando ? "girando" : ""} aria-hidden>🔄</span>
        </button>
      </header>

      <section className="seccion seccion-estado">
        <ChipEstadoPedido estado={pedido.estado} nombre={pedido.estado_nombre} />
        <span className="pista">{pedido.modalidad_nombre} · {pedido.medio_pago}</span>
        {actualizado && (
          <span className="pista actualizado">
            Actualizado {actualizado.toLocaleTimeString("es-CO", { hour: "numeric", minute: "2-digit" })}
          </span>
        )}
      </section>

      {error && <Mensaje tipo="error">{error}</Mensaje>}

      <section className="seccion">
        <h2 className="subtitulo">Seguimiento</h2>
        <LineaTiempo pasos={pedido.linea_tiempo} />
      </section>

      <section className="seccion">
        <h2 className="subtitulo">Tu pedido</h2>
        <ul className="lineas">
          {pedido.items.map((i) => (
            <li key={i.producto_id}>
              <span>{i.cantidad} × {i.nombre} <span className="pista">({i.unidad})</span></span>
              <span>{pesos(i.subtotal)}</span>
            </li>
          ))}
        </ul>
        <div className="totales">
          {pedido.descuento > 0 && <div><span>Descuentos</span><span>−{pesos(pedido.descuento)}</span></div>}
          {pedido.costo_domicilio > 0 && <div><span>Domicilio</span><span>{pesos(pedido.costo_domicilio)}</span></div>}
          <div className="total"><span>Total</span><span>{pesos(pedido.total)}</span></div>
        </div>
        {pedido.direccion && <p className="pista">📍 {pedido.direccion}</p>}
      </section>

      {pedido.puede_cancelar && (
        <section className="cancelar-pedido">
          <button className="boton-secundario boton-peligro-suave" onClick={() => setConfirmarCancelacion(true)}>
            ✖️ Cancelar pedido
          </button>
          <p className="pista centrado">Puedes cancelarlo mientras la tienda no lo haya confirmado.</p>
        </section>
      )}
      {confirmarCancelacion && (
        <HojaConfirmacion
          titulo="¿Cancelar tu pedido?"
          texto={`El pedido #${pedido.id} de ${pedido.tienda} se cancelará y le avisaremos a la tienda. Esta acción no se puede deshacer.`}
          etiqueta="Sí, cancelar" peligro ocupado={cancelando}
          onConfirmar={cancelar} onCerrar={() => setConfirmarCancelacion(false)}
        />
      )}

      <BotonPrincipal
        visible={pedido.puede_volver_a_pedir}
        texto="🔁 Volver a pedir"
        cargando={repitiendo}
        onClick={volverAPedir}
      />
    </div>
  );
}
