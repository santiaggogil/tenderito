// Componentes de presentación del panel de la tienda (HU-41, HU-42) y la hoja de confirmación.
// Solo props: se prueban con renderToStaticMarkup.
import { useState } from "react";
import type { IndicadoresPanel, ResumenPanel, TarjetaPedido, VentasPanel } from "../api";
import { Saludo } from "./Comunes";
import { escalaBarras, esperaLarga, etiquetaDia, pesos, pesosCortos, tiempoTranscurrido } from "../logica";

/** Saludo del modo tienda con el rol que devuelve GET /api/v1/panel/tiendas/{id} (no se deduce en el frontend). */
export function SaludoPanel({ resumen, nombre }: { resumen: Pick<ResumenPanel, "rol" | "tienda">; nombre?: string | null }) {
  return <Saludo rol={resumen.rol ?? "Equipo de la tienda"} tienda={resumen.tienda.nombre} nombre={nombre} />;
}

/** AC-132: indicadores del día en tarjetas. */
export function Indicadores({ datos }: { datos: IndicadoresPanel }) {
  const tarjetas = [
    { icono: "🧾", valor: String(datos.pedidos_hoy), nombre: "Pedidos hoy", tono: "" },
    { icono: "💰", valor: pesos(datos.ventas_hoy), nombre: `Ventas entregadas (${datos.entregados_hoy})`, tono: "ind-ok" },
    { icono: "⏳", valor: String(datos.pendientes), nombre: "Por atender", tono: datos.pendientes ? "ind-alerta" : "" },
    { icono: "🔴", valor: String(datos.agotados), nombre: "Agotados", tono: datos.agotados ? "ind-peligro" : "" },
    { icono: "⚠️", valor: String(datos.bajos), nombre: "Existencias bajas", tono: datos.bajos ? "ind-aviso" : "" },
  ];
  return (
    <ul className="indicadores" aria-label="Indicadores del día">
      {tarjetas.map((t) => (
        <li key={t.nombre} className={`indicador ${t.tono}`}>
          <span className="ind-icono" aria-hidden>{t.icono}</span>
          <strong className="ind-valor">{t.valor}</strong>
          <span className="ind-nombre">{t.nombre}</span>
        </li>
      ))}
    </ul>
  );
}

/** AC-136 / AC-137: barras SVG de ventas de los últimos 7 días; sin datos, un mensaje. */
export function GraficaVentas({ datos }: { datos: VentasPanel }) {
  if (!datos.hay_datos) {
    return <p className="grafica-vacia">📭 Sin pedidos en los últimos 7 días. Cuando vendas, aquí verás tus ventas por día.</p>;
  }
  const alturas = escalaBarras(datos.por_dia.map((d) => d.ventas));
  const ancho = 320, alto = 150, base = 120, paso = ancho / datos.por_dia.length, barra = paso * 0.56;
  return (
    <figure className="grafica">
      <svg viewBox={`0 0 ${ancho} ${alto}`} role="img"
           aria-label={`Ventas de los últimos 7 días: ${datos.por_dia.map((d) => `${etiquetaDia(d.fecha).dia} ${pesos(d.ventas)}`).join(", ")}`}>
        <line x1="0" y1={base} x2={ancho} y2={base} className="grafica-eje" />
        {datos.por_dia.map((d, i) => {
          const h = alturas[i] * (base - 22);
          const x = paso * i + (paso - barra) / 2;
          const e = etiquetaDia(d.fecha);
          return (
            <g key={d.fecha}>
              <rect x={x} y={base - Math.max(h, d.ventas ? 3 : 0)} width={barra} height={Math.max(h, d.ventas ? 3 : 0)} rx="5"
                    className={d.ventas ? "grafica-barra" : "grafica-barra-vacia"} style={{ animationDelay: `${i * 50}ms` }} />
              {d.ventas > 0 && <text x={x + barra / 2} y={base - h - 5} className="grafica-valor">{pesosCortos(d.ventas)}</text>}
              <text x={x + barra / 2} y={base + 14} className="grafica-dia">{e.dia}</text>
              <text x={x + barra / 2} y={base + 26} className="grafica-fecha">{e.fecha}</text>
            </g>
          );
        })}
      </svg>
      <figcaption className="pista">Ventas de pedidos entregados · total {pesos(datos.ventas)}</figcaption>
    </figure>
  );
}

/** HU-42: top 5 de productos más solicitados. */
export function TopProductos({ productos }: { productos: VentasPanel["mas_pedidos"] }) {
  if (productos.length === 0) return <p className="pista">Aún no hay productos en pedidos válidos esta semana.</p>;
  const escala = escalaBarras(productos.map((p) => p.unidades));
  return (
    <ol className="top-productos">
      {productos.map((p, i) => (
        <li key={p.producto}>
          <span className="top-nombre"><span className="top-puesto">{i + 1}</span>{p.producto}</span>
          <span className="top-barra"><span style={{ width: `${Math.max(6, escala[i] * 100)}%` }} /></span>
          <strong>{p.unidades} u.</strong>
        </li>
      ))}
    </ol>
  );
}

/** AC-133: tarjeta del tablero (número, cliente, total, modalidad y tiempo transcurrido). */
export function TarjetaTablero({ pedido, estado, onAbrir }: {
  pedido: TarjetaPedido; estado: string; onAbrir: () => void;
}) {
  const urgente = esperaLarga(estado as never, pedido.minutos);
  return (
    <button className={urgente ? "tarjeta-tablero tarjeta-urgente" : "tarjeta-tablero"} onClick={onAbrir}>
      <span className="tt-cabeza">
        <strong>#{pedido.id}</strong>
        <span className={urgente ? "tt-tiempo tt-tiempo-urgente" : "tt-tiempo"}>⏱ {tiempoTranscurrido(pedido.minutos)}</span>
      </span>
      <span className="tt-cliente">{pedido.cliente}</span>
      <span className="tt-pie">
        <span className="pista">{pedido.modalidad === "DOMICILIO" ? "🛵" : "🏪"} {pedido.modalidad_nombre}</span>
        <strong>{pesos(pedido.total)}</strong>
      </span>
      {pedido.espera_comprobante && <span className="tt-aviso">⏳ Esperando comprobante</span>}
    </button>
  );
}

/** Hoja de confirmación (con motivo cuando aplica). Se usa en el panel y para cancelar como cliente. */
export function HojaConfirmacion({ titulo, texto, etiqueta, pideMotivo = false, peligro = false, ocupado = false,
                                   onConfirmar, onCerrar }: {
  titulo: string; texto: string; etiqueta: string; pideMotivo?: boolean; peligro?: boolean; ocupado?: boolean;
  onConfirmar: (motivo: string) => void; onCerrar: () => void;
}) {
  const [motivo, setMotivo] = useState("");
  const falta = pideMotivo && !motivo.trim();
  return (
    <div className="hoja-fondo" role="presentation" onClick={ocupado ? undefined : onCerrar}>
      <div className="hoja" role="dialog" aria-modal="true" aria-label={titulo} onClick={(e) => e.stopPropagation()}>
        <span className="hoja-asa" aria-hidden />
        <h2>{titulo}</h2>
        <p>{texto}</p>
        {pideMotivo && (
          <label className="campo">
            <span>Motivo (lo verá el cliente)</span>
            <textarea rows={2} maxLength={300} value={motivo} onChange={(e) => setMotivo(e.target.value)}
                      placeholder="Ej.: No tenemos domiciliario disponible" autoFocus />
          </label>
        )}
        <div className="hoja-acciones">
          <button className="boton-secundario" onClick={onCerrar} disabled={ocupado}>Volver</button>
          <button className={peligro ? "boton boton-peligro" : "boton"} disabled={falta || ocupado}
                  onClick={() => onConfirmar(motivo.trim())}>
            {ocupado ? "Un momento…" : etiqueta}
          </button>
        </div>
      </div>
    </div>
  );
}
