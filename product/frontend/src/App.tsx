import { BotonAtras } from "./components/BotonesTelegram";
import { Cargando, Mensaje } from "./components/Comunes";
import { ProveedorEstado, useApp } from "./estado";
import { CarritoPantalla } from "./screens/Carrito";
import { BotonCarrito } from "./components/Guia";
import { Catalogo } from "./screens/Catalogo";
import { MisPedidos } from "./screens/MisPedidos";
import { Pedido } from "./screens/Pedido";
import { Checkout } from "./screens/Checkout";
import { Confirmado } from "./screens/Confirmado";
import { Detalle } from "./screens/Detalle";
import { Resumen } from "./screens/Resumen";
import { Tiendas } from "./screens/Tiendas";
import { panelDelEnlace } from "./logica";
import { PanelTienda } from "./panel/PanelTienda";
import { enTelegram, parametroInicio } from "./telegram";

function Pantallas() {
  const { pantalla, puedeVolver, volver, reiniciarEn, aviso, abriendoEnlace, ir, tienda, carrito } = useApp();
  if (abriendoEnlace) return <div className="pantalla"><Cargando texto="Abriendo la tienda…" /></div>;
  // Desde la confirmación, "atrás" vuelve al catálogo (el pedido ya no se puede reenviar).
  const atras = pantalla.tipo === "confirmado" ? () => reiniciarEn({ tipo: "catalogo" }) : volver;

  let contenido: React.ReactNode;
  switch (pantalla.tipo) {
    case "tiendas": contenido = <Tiendas />; break;
    case "catalogo": contenido = <Catalogo />; break;
    case "detalle": contenido = <Detalle key={pantalla.productoId} productoId={pantalla.productoId} />; break;
    case "carrito": contenido = <CarritoPantalla />; break;
    case "checkout": contenido = <Checkout />; break;
    case "resumen": contenido = <Resumen />; break;
    case "confirmado": contenido = <Confirmado pedido={pantalla.pedido} />; break;
    case "misPedidos": contenido = <MisPedidos />; break;
    case "pedido": contenido = <Pedido key={pantalla.pedidoId} pedidoId={pantalla.pedidoId} />; break;
  }
  // AC-122: barra superior con el acceso al carrito (y su contador) y a "Mis pedidos" (AC-125).
  const conBarra = ["tiendas", "catalogo", "detalle", "misPedidos", "pedido"].includes(pantalla.tipo);

  return (
    <>
      {puedeVolver && <BotonAtras onClick={atras} />}
      {conBarra && (
        <nav className="barra-superior" aria-label="Accesos">
          <span className="marca"><span className="marca-hoja" aria-hidden>🌿</span> Tenderito</span>
          <span className="barra-acciones">
            {pantalla.tipo !== "misPedidos" && (
              <button className="icono-boton" onClick={() => ir({ tipo: "misPedidos" })} aria-label="Mis pedidos">
                <span aria-hidden>🧾</span><span className="icono-texto">Pedidos</span>
              </button>
            )}
            {tienda && <BotonCarrito cantidad={carrito?.cantidad_items ?? 0} onClick={() => ir({ tipo: "carrito" })} />}
          </span>
        </nav>
      )}
      <div key={pantalla.tipo} className="transicion">{contenido}</div>
      {aviso && <div className="toast" role="status">{aviso}</div>}
    </>
  );
}

export default function App() {
  if (!enTelegram()) {
    return (
      <div className="pantalla">
        <header className="encabezado"><h1>Tenderito</h1></header>
        <Mensaje tipo="aviso">
          Abre esta aplicación desde el bot de Telegram (comando /catalogo o el botón «Catálogo») para identificarte y hacer pedidos.
        </Mensaje>
      </div>
    );
  }
  // HU-41: modo tienda (/app/?panel=<tienda_id>), abierto desde "📊 Panel" en el menú de la tienda del bot.
  const panel = panelDelEnlace(window.location.search, parametroInicio());
  if (panel !== null) return <PanelTienda tiendaId={panel} />;
  return (
    <ProveedorEstado>
      <Pantallas />
    </ProveedorEstado>
  );
}
