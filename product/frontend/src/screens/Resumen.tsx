// RF-019: resumen (AC-042), autorización Ley 1581 (AC-041/AC-084), horario (AC-080), pedido mínimo
// (AC-081) y revalidación con diferencias (AC-082). Confirmar registra el pedido (AC-083).
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Cambio, type Previsualizacion, type Resumen as TResumen } from "../api";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Cargando, Mensaje } from "../components/Comunes";
import { PasosCompra } from "../components/Guia";
import { useApp } from "../estado";
import { descuentoLinea, pesos } from "../logica";
import { vibrar } from "../telegram";

const MODALIDAD: Record<string, string> = { RECOGIDA: "Recogida en tienda", DOMICILIO: "Domicilio" };
const PAGO: Record<string, string> = { EFECTIVO: "Efectivo", TRANSFERENCIA: "Transferencia" };

export function Resumen() {
  const { tienda, checkout, reiniciarEn, refrescarCarrito, volver } = useApp();
  const [vista, setVista] = useState<Previsualizacion | null>(null);
  const [resumen, setResumen] = useState<TResumen | null>(null);
  const [cambios, setCambios] = useState<Cambio[]>([]);
  const [acepta, setAcepta] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [reconfirmar, setReconfirmar] = useState(false);

  const cargar = useCallback(async () => {
    if (!tienda || !checkout) return;
    setError(null);
    try {
      const v = await api.previsualizar(tienda.id, checkout);
      setVista(v);
      setResumen(v.resumen);
      setCambios(v.cambios);
    } catch (e) {
      console.error("[resumen] previsualizar falló", e);
      setError(e instanceof ApiError ? e.message : "No se pudo calcular el resumen");
    }
  }, [tienda, checkout]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  if (!tienda || !checkout) return null;
  if (!vista || !resumen) {
    return (
      <div className="pantalla">
        {error ? (
          <>
            <Mensaje tipo="error">{error}</Mensaje>
            <button className="boton-secundario" onClick={() => cargar()}>Reintentar</button>
          </>
        ) : (
          <Cargando texto="Calculando tu pedido…" />
        )}
      </div>
    );
  }

  async function confirmar() {
    setEnviando(true);
    setError(null);
    try {
      const pedido = await api.registrar(tienda!.id, checkout!, resumen!, acepta);
      vibrar("success");
      await refrescarCarrito().catch(() => undefined);
      reiniciarEn({ tipo: "confirmado", pedido });
    } catch (e) {
      vibrar("error");
      if (e instanceof ApiError && e.code === "PEDIDO_CAMBIOS") {
        // AC-082: mostrar las diferencias y pedir confirmar otra vez con el nuevo resumen.
        setCambios((e.datos.cambios as Cambio[]) ?? []);
        setResumen(e.datos.resumen as TResumen);
        setReconfirmar(true);
        setError(e.message);
      } else if (e instanceof ApiError) {
        setReconfirmar(false);
        setError(e.message);
        await cargar(); // refresca problemas (p. ej. tienda cerrada o producto agotado)
      } else {
        setError("No se pudo registrar el pedido");
      }
    } finally {
      setEnviando(false);
    }
  }

  const bloqueos = vista.problemas;
  const faltaAutorizacion = vista.requiere_autorizacion && !acepta;
  const puede = vista.puede_confirmar && !faltaAutorizacion;

  return (
    <div className="pantalla">
      <PasosCompra actual={2} />
      <header className="encabezado">
        <h1>Resumen del pedido</h1>
        <p className="pista">{tienda.nombre}</p>
      </header>

      {cambios.length > 0 && (
        <Mensaje tipo="aviso">
          <strong>Hubo cambios desde que agregaste tus productos:</strong>
          <ul>{cambios.map((c, i) => <li key={i}>{c.mensaje}</li>)}</ul>
          {reconfirmar && <span>Revisa el nuevo total y confirma de nuevo.</span>}
        </Mensaje>
      )}
      {bloqueos.length > 0 && (
        <Mensaje tipo="error">
          <ul>{bloqueos.map((p) => <li key={p.code}>{p.message}</li>)}</ul>
        </Mensaje>
      )}
      {error && !reconfirmar && bloqueos.length === 0 && <Mensaje tipo="error">{error}</Mensaje>}

      <section className="seccion">
        <ul className="lineas">
          {resumen.items.map((i) => (
            <li key={i.producto_id}>
              <span>
                {i.cantidad} × {i.nombre} <span className="pista">({i.unidad})</span>
                {descuentoLinea(i.descuento, i.promocion) && (
                  <span className="texto-ok linea-descuento">{descuentoLinea(i.descuento, i.promocion)}</span>
                )}
              </span>
              <span>{pesos(i.subtotal)}</span>
            </li>
          ))}
        </ul>
        <div className="totales">
          <div><span>Subtotal</span><span>{pesos(resumen.subtotal)}</span></div>
          <div><span>Descuentos</span><span>{resumen.descuento > 0 ? `−${pesos(resumen.descuento)}` : pesos(0)}</span></div>
          <div><span>Domicilio</span><span>{pesos(resumen.costo_domicilio)}</span></div>
          <div className="total"><span>Total</span><span>{pesos(resumen.total)}</span></div>
        </div>
      </section>

      <section className="seccion datos-pedido">
        <div><span className="pista">Entrega</span><span>{MODALIDAD[checkout.modalidad]}{resumen.zona ? ` · ${resumen.zona.nombre}` : ""}</span></div>
        {checkout.modalidad === "DOMICILIO" && <div><span className="pista">Dirección</span><span>{checkout.direccion}</span></div>}
        <div><span className="pista">Cliente</span><span>{checkout.nombre} · {checkout.telefono}</span></div>
        <div><span className="pista">Pago</span><span>{PAGO[checkout.medio_pago]}</span></div>
        {checkout.observaciones.trim() && <div><span className="pista">Observaciones</span><span>{checkout.observaciones}</span></div>}
        <button className="enlace" onClick={volver}>Editar datos</button>
      </section>

      {vista.requiere_comprobante && (
        <Mensaje tipo="info">Al confirmar, el bot te pedirá en el chat la foto del comprobante de la transferencia.</Mensaje>
      )}

      {vista.requiere_autorizacion && (
        <section className="seccion autorizacion">
          <h2 className="subtitulo">Tratamiento de datos personales</h2>
          <p className="pista">{vista.texto_autorizacion}</p>
          <label className="check">
            <input type="checkbox" checked={acepta} onChange={(e) => setAcepta(e.target.checked)} />
            <span>Acepto la autorización (Ley 1581 de 2012)</span>
          </label>
          {!acepta && <span className="pista">Sin esta autorización no podemos registrar tu primer pedido; tu carrito se conserva.</span>}
        </section>
      )}

      <BotonPrincipal
        texto={reconfirmar ? `Confirmar de nuevo · ${pesos(resumen.total)}` : `Confirmar pedido · ${pesos(resumen.total)}`}
        activo={puede}
        cargando={enviando}
        onClick={confirmar}
      />
    </div>
  );
}
