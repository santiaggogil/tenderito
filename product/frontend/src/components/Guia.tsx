// Componentes de la Mini App guiada (HU-36) y del seguimiento (HU-37). Son de presentación (solo props)
// para poder probarlos con vitest sin navegador.
import type { EstadoPedido, PasoLinea, Tienda } from "../api";
import { estadoTienda, ICONO_ESTADO, PASOS_COMPRA, textoContador, tonoPedido } from "../logica";

/** AC-121: barra de progreso Carrito → Datos → Resumen. */
export function PasosCompra({ actual }: { actual: 0 | 1 | 2 }) {
  return (
    <ol className="pasos" aria-label={`Paso ${actual + 1} de ${PASOS_COMPRA.length}: ${PASOS_COMPRA[actual]}`}>
      {PASOS_COMPRA.map((nombre, i) => (
        <li key={nombre} className={i < actual ? "paso paso-hecho" : i === actual ? "paso paso-actual" : "paso"}
            aria-current={i === actual ? "step" : undefined}>
          <span className="paso-punto">{i < actual ? "✓" : i + 1}</span>
          <span className="paso-nombre">{nombre}</span>
        </li>
      ))}
    </ol>
  );
}

/** AC-123: estado de la tienda (etiqueta de color + detalle). */
export function EstadoTienda({ tienda, compacto = false }: {
  tienda: Pick<Tienda, "abierta" | "mensaje_horario" | "cerrada_temporalmente" | "motivo_cierre" | "reapertura" | "proximo_horario">;
  compacto?: boolean;
}) {
  const e = estadoTienda(tienda);
  return (
    <span className={`estado-tienda estado-${e.tono}${compacto ? " estado-compacto" : ""}`}>
      <span className="estado-insignia"><span className="estado-luz" aria-hidden />{e.etiqueta}</span>
      <span className="estado-detalle">{e.detalle}</span>
    </span>
  );
}

/** AC-122: acceso al carrito con la cantidad de productos, visible en todo momento. */
export function BotonCarrito({ cantidad, onClick }: { cantidad: number; onClick: () => void }) {
  return (
    <button className="icono-boton boton-carrito" onClick={onClick} aria-label={`Carrito: ${cantidad} productos`}>
      <span aria-hidden>🛒</span>
      <span key={cantidad} className={cantidad > 0 ? "contador contador-lleno" : "contador"}>{textoContador(cantidad)}</span>
    </button>
  );
}

export function ChipEstadoPedido({ estado, nombre }: { estado: EstadoPedido; nombre: string }) {
  return <span className={`chip-estado chip-${tonoPedido(estado)}`}>{ICONO_ESTADO[estado]} {nombre}</span>;
}

/** AC-126 / AC-127: línea de tiempo vertical (recorridos con fecha, pendientes en gris, fallido con motivo). */
export function LineaTiempo({ pasos }: { pasos: PasoLinea[] }) {
  return (
    <ol className="linea-tiempo">
      {pasos.map((p, i) => (
        <li key={`${p.estado}-${i}`} className={`lt-paso lt-${p.situacion}`} style={{ animationDelay: `${i * 60}ms` }}>
          <span className="lt-punto" aria-hidden>{p.situacion === "pendiente" ? "" : ICONO_ESTADO[p.estado]}</span>
          <div className="lt-contenido">
            <strong className="lt-nombre">{p.nombre}</strong>
            <span className="lt-descripcion">{p.descripcion}</span>
            {p.fecha ? <span className="lt-fecha">{p.fecha}</span> : <span className="lt-fecha">Pendiente</span>}
            {p.motivo && <span className="lt-motivo">Motivo: {p.motivo}</span>}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** AC-124: estado vacío con ilustración, explicación y acción. */
export function EstadoVacio({ icono, titulo, detalle, accion }: {
  icono: string; titulo: string; detalle: string; accion?: React.ReactNode;
}) {
  return (
    <div className="vacio">
      <span className="vacio-icono" aria-hidden>{icono}</span>
      <p className="vacio-titulo">{titulo}</p>
      <p className="pista">{detalle}</p>
      {accion}
    </div>
  );
}
