// RF-018: carrito (cambiar cantidad, quitar; avisos de agotado/existencias y de vencimiento, AC-077).
import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { BotonPrincipal } from "../components/BotonesTelegram";
import { Cantidad, Cargando, Foto, Mensaje } from "../components/Comunes";
import { EstadoVacio, PasosCompra } from "../components/Guia";
import { SugerenciasCarrito } from "../components/SugerenciasCarrito";
import { useApp } from "../estado";
import { descuentoLinea, maximoPermitido, pesos, textoOmitidos } from "../logica";

export function CarritoPantalla() {
  const { tienda, carrito, setCarrito, refrescarCarrito, ir, volver, pantalla, avisar } = useApp();
  // HU-39: al volver a pedir, se informa qué se agregó y qué se omitió (AC-130).
  const repetido = pantalla.tipo === "carrito" ? pantalla : null;
  const omitidos = textoOmitidos(repetido?.omitidos ?? []);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState<number | null>(null);

  useEffect(() => {
    refrescarCarrito().catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar el carrito"));
  }, [refrescarCarrito]);

  if (!tienda) return null;
  if (!carrito) return <div className="pantalla"><Cargando /></div>;

  async function cambiar(productoId: number, cantidad: number) {
    setOcupado(productoId);
    setError(null);
    try {
      setCarrito(
        cantidad <= 0 ? await api.quitar(tienda!.id, productoId) : await api.cambiarCantidad(tienda!.id, productoId, cantidad),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo actualizar el carrito");
    } finally {
      setOcupado(null);
    }
  }

  return (
    <div className="pantalla">
      {carrito.items.length > 0 && <PasosCompra actual={0} />}
      <header className="encabezado">
        <h1>Tu carrito</h1>
        <p className="pista">{tienda.nombre}</p>
      </header>

      {repetido?.aviso && (
        <Mensaje tipo={omitidos ? "aviso" : "ok"}>
          {repetido.aviso}
          {omitidos && <span className="bloque">No agregamos: {omitidos}.</span>}
          <span className="bloque pista">Los precios son los de hoy.</span>
        </Mensaje>
      )}

      {carrito.expirado && <Mensaje tipo="aviso">{carrito.mensaje_expirado}</Mensaje>}
      {error && <Mensaje tipo="error">{error}</Mensaje>}

      {carrito.items.length === 0 ? (
        <EstadoVacio
          icono="🛒"
          titulo="Tu carrito está vacío"
          detalle="Explora el catálogo y toca un producto para agregarlo."
          accion={<button className="boton" onClick={volver}>Ver catálogo</button>}
        />
      ) : (
        <>
          <ul className="lista">
            {carrito.items.map((i) => (
              <li key={i.producto_id} className="item-carrito">
                <Foto src={i.foto_url} alt={i.nombre} />
                <div className="item-info">
                  <strong>{i.nombre}</strong>
                  <span className="pista">{pesos(i.precio_unitario)} / {i.unidad}</span>
                  {descuentoLinea(i.descuento, i.promocion) && (
                    <span className="texto-ok">{descuentoLinea(i.descuento, i.promocion)}</span>
                  )}
                  {i.problema && <span className="texto-error">{i.problema}</span>}
                  {!i.problema && i.precio_unitario - i.descuento / i.cantidad !== i.precio_referencia && (
                    <span className="texto-aviso">Precio actualizado (antes {pesos(i.precio_referencia)})</span>
                  )}
                  <div className="item-acciones">
                    <Cantidad
                      valor={i.cantidad}
                      min={0}
                      max={Math.max(i.cantidad, maximoPermitido(i.max_cantidad))}
                      deshabilitado={ocupado === i.producto_id}
                      onCambio={(n) => cambiar(i.producto_id, n)}
                    />
                    <button className="enlace-peligro" onClick={() => cambiar(i.producto_id, 0)} disabled={ocupado === i.producto_id}>
                      Quitar
                    </button>
                  </div>
                </div>
                <strong className="item-subtotal">{pesos(i.subtotal)}</strong>
              </li>
            ))}
          </ul>
          {/* HU-46: debajo de los productos y antes del subtotal; se monta una vez por apertura del carrito */}
          <SugerenciasCarrito tiendaId={tienda.id} onCarrito={setCarrito} onAviso={avisar} />
          <div className="totales">
            <div><span>Subtotal</span><span>{pesos(carrito.subtotal)}</span></div>
            {carrito.descuento > 0 && <div><span>Descuentos</span><span>−{pesos(carrito.descuento)}</span></div>}
            <p className="pista">El costo de domicilio se calcula en el siguiente paso. Tu carrito no aparta productos.</p>
          </div>
          {!carrito.puede_continuar && <Mensaje tipo="aviso">Ajusta los productos marcados para continuar.</Mensaje>}
        </>
      )}

      <BotonPrincipal
        visible={carrito.items.length > 0}
        activo={carrito.puede_continuar}
        texto={`Continuar · ${pesos(carrito.total)}`}
        onClick={() => ir({ tipo: "checkout" })}
      />
    </div>
  );
}
