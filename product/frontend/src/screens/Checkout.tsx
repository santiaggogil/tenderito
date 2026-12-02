// RF-019: modalidad, zona, datos del cliente (precargados, D-13 / AC-078), medio de pago y observaciones.
import { useEffect, useState } from "react";
import { api, type Checkout as DatosCheckout, type MedioPago, type Modalidad } from "../api";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Cargando, Mensaje } from "../components/Comunes";
import { PasosCompra } from "../components/Guia";
import { useApp } from "../estado";
import { faltanteMinimo, modalidadInicial, pesos, validarCheckout } from "../logica";

export function Checkout() {
  const { tienda, carrito, checkout, setCheckout, ir } = useApp();
  const [form, setForm] = useState<DatosCheckout | null>(checkout);
  const [errores, setErrores] = useState<Record<string, string>>({});
  const [intentado, setIntentado] = useState(false);

  // Precarga: lo que ya llenó en esta sesión o, si no, sus datos guardados (D-13).
  useEffect(() => {
    if (form || !tienda) return;
    const base: DatosCheckout = {
      modalidad: modalidadInicial(tienda), zona_id: null, direccion: "", nombre: "", telefono: "",
      medio_pago: "EFECTIVO", observaciones: "",
    };
    api
      .cliente()
      .then((d) => {
        const zonaValida = tienda.zonas.some((z) => z.id === d.zona_id) ? d.zona_id : null;
        setForm({ ...base, nombre: d.nombre ?? "", telefono: d.telefono ?? "", direccion: d.direccion ?? "", zona_id: zonaValida });
      })
      .catch(() => setForm(base));
  }, [form, tienda]);

  if (!tienda || !carrito) return null;
  if (!form) return <div className="pantalla"><Cargando /></div>;

  const actualizar = (cambios: Partial<DatosCheckout>) => {
    const nuevo = { ...form, ...cambios };
    setForm(nuevo);
    if (intentado) setErrores(validarCheckout(nuevo, tienda));
  };

  function continuar() {
    setIntentado(true);
    const e = validarCheckout(form!, tienda!);
    setErrores(e);
    if (Object.keys(e).length) return;
    setCheckout(form!);
    ir({ tipo: "resumen" });
  }

  const zona = tienda.zonas.find((z) => z.id === form.zona_id);
  const faltante = faltanteMinimo(carrito.subtotal, tienda.pedido_minimo, form.modalidad);
  const sinModalidades = !tienda.recogida && !tienda.domicilio;

  return (
    <div className="pantalla">
      <PasosCompra actual={1} />
      <header className="encabezado">
        <h1>Datos del pedido</h1>
        <p className="pista">{tienda.nombre}</p>
      </header>

      {!tienda.abierta && <Mensaje tipo="aviso">{tienda.mensaje_horario}</Mensaje>}
      {sinModalidades && <Mensaje tipo="error">Esta tienda aún no configuró cómo entrega sus pedidos.</Mensaje>}

      <section className="seccion">
        <h2 className="subtitulo">¿Cómo lo recibes?</h2>
        <div className="opciones">
          {tienda.recogida && (
            <Opcion activo={form.modalidad === "RECOGIDA"} onClick={() => actualizar({ modalidad: "RECOGIDA" as Modalidad })}
              titulo="Recoger en tienda" detalle={tienda.direccion} />
          )}
          {tienda.domicilio && (
            <Opcion activo={form.modalidad === "DOMICILIO"} onClick={() => actualizar({ modalidad: "DOMICILIO" as Modalidad })}
              titulo="Domicilio" detalle={tienda.pedido_minimo > 0 ? `Pedido mínimo ${pesos(tienda.pedido_minimo)}` : "Según tu zona"} />
          )}
        </div>
        {errores.modalidad && <span className="texto-error">{errores.modalidad}</span>}

        {form.modalidad === "DOMICILIO" && (
          <>
            <label className="campo">
              <span>Zona de entrega</span>
              <select value={form.zona_id ?? ""} onChange={(e) => actualizar({ zona_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">Elige tu zona</option>
                {tienda.zonas.map((z) => (
                  <option key={z.id} value={z.id}>{z.nombre} — {pesos(z.tarifa)}</option>
                ))}
              </select>
              {errores.zona_id && <span className="texto-error">{errores.zona_id}</span>}
              {tienda.zonas.length === 0 && <span className="texto-error">La tienda no tiene zonas de domicilio configuradas.</span>}
            </label>
            <label className="campo">
              <span>Dirección</span>
              <input value={form.direccion} onChange={(e) => actualizar({ direccion: e.target.value })} placeholder="Calle, número, barrio, apto" autoComplete="street-address" />
              {errores.direccion && <span className="texto-error">{errores.direccion}</span>}
            </label>
            {zona && <p className="pista">Domicilio a {zona.nombre}: {pesos(zona.tarifa)}</p>}
            {faltante && <Mensaje tipo="aviso">{faltante}</Mensaje>}
          </>
        )}
      </section>

      <section className="seccion">
        <h2 className="subtitulo">Tus datos</h2>
        <label className="campo">
          <span>Nombre</span>
          <input value={form.nombre} onChange={(e) => actualizar({ nombre: e.target.value })} autoComplete="name" />
          {errores.nombre && <span className="texto-error">{errores.nombre}</span>}
        </label>
        <label className="campo">
          <span>Teléfono</span>
          <input value={form.telefono} onChange={(e) => actualizar({ telefono: e.target.value })} inputMode="tel" autoComplete="tel" />
          {errores.telefono && <span className="texto-error">{errores.telefono}</span>}
        </label>
        <p className="pista">Los guardamos para tus próximos pedidos; puedes cambiarlos cuando quieras.</p>
      </section>

      <section className="seccion">
        <h2 className="subtitulo">Pago</h2>
        <div className="opciones">
          <Opcion activo={form.medio_pago === "EFECTIVO"} onClick={() => actualizar({ medio_pago: "EFECTIVO" as MedioPago })}
            titulo="Efectivo" detalle="Pagas al recibir o recoger" />
          <Opcion activo={form.medio_pago === "TRANSFERENCIA"} onClick={() => actualizar({ medio_pago: "TRANSFERENCIA" as MedioPago })}
            titulo="Transferencia" detalle="Envías la foto del comprobante por el chat" />
        </div>
      </section>

      <section className="seccion">
        <label className="campo">
          <span>Observaciones (opcional)</span>
          <textarea rows={2} maxLength={500} value={form.observaciones} onChange={(e) => actualizar({ observaciones: e.target.value })}
            placeholder="Ej: timbre dañado, llamar al llegar" />
        </label>
      </section>

      <BotonPrincipal texto="Ver resumen" activo={!sinModalidades} onClick={continuar} />
    </div>
  );
}

function Opcion({ activo, onClick, titulo, detalle }: { activo: boolean; onClick: () => void; titulo: string; detalle?: string }) {
  return (
    <button type="button" className={activo ? "opcion opcion-activa" : "opcion"} onClick={onClick} aria-pressed={activo}>
      <span className="opcion-marca" aria-hidden>{activo ? "●" : "○"}</span>
      <span className="fila-principal">
        <strong>{titulo}</strong>
        {detalle && <span className="pista">{detalle}</span>}
      </span>
    </button>
  );
}
