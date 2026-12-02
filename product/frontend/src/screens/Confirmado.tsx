// Confirmación: pedido Registrado (AC-083). En transferencia, el comprobante se envía por el chat del bot.
import type { PedidoRegistrado } from "../api";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Mensaje } from "../components/Comunes";
import { useApp } from "../estado";
import { pesos } from "../logica";
import { enTelegram, webApp } from "../telegram";

export function Confirmado({ pedido }: { pedido: PedidoRegistrado }) {
  const { reiniciarEn, ir } = useApp();
  const fecha = new Date(pedido.creado_en).toLocaleString("es-CO", { dateStyle: "medium", timeStyle: "short" });

  return (
    <div className="pantalla confirmado">
      <div className="confirmado-icono" aria-hidden>🎉</div>
      <h1>¡Pedido #{pedido.pedido_id} registrado!</h1>
      <p className="pista">{pedido.tienda} · {fecha}</p>
      <div className="totales">
        <div><span>Subtotal</span><span>{pesos(pedido.subtotal)}</span></div>
        {pedido.descuento > 0 && <div><span>Descuentos</span><span>−{pesos(pedido.descuento)}</span></div>}
        <div><span>Domicilio</span><span>{pesos(pedido.costo_domicilio)}</span></div>
        <div className="total"><span>Total</span><span>{pesos(pedido.total)}</span></div>
      </div>
      {pedido.requiere_comprobante ? (
        <Mensaje tipo="aviso">
          📷 Ahora envía la <strong>foto del comprobante</strong> de la transferencia en el chat del bot. La tienda lo validará antes de confirmar tu pedido.
        </Mensaje>
      ) : (
        <Mensaje tipo="info">La tienda revisará tu pedido. Te avisamos por el chat cada cambio y puedes seguirlo aquí.</Mensaje>
      )}
      <button className="boton" onClick={() => { reiniciarEn({ tipo: "misPedidos" }); ir({ tipo: "pedido", pedidoId: pedido.pedido_id }); }}>
        📍 Ver seguimiento
      </button>
      <button className="boton-secundario" onClick={() => reiniciarEn({ tipo: "catalogo" })}>Seguir comprando</button>
      <BotonPrincipal
        texto={pedido.requiere_comprobante ? "Ir al chat para enviar el comprobante" : "Cerrar"}
        visible={enTelegram()}
        onClick={() => webApp()?.close()}
      />
    </div>
  );
}
