import { BotonAtras } from "./components/BotonesTelegram";
import { Cargando, Mensaje } from "./components/Comunes";
import { ProveedorEstado, useApp } from "./estado";
import { CarritoPantalla } from "./screens/Carrito";
import { Catalogo } from "./screens/Catalogo";
import { Checkout } from "./screens/Checkout";
import { Confirmado } from "./screens/Confirmado";
import { Detalle } from "./screens/Detalle";
import { Resumen } from "./screens/Resumen";
import { Tiendas } from "./screens/Tiendas";
import { enTelegram } from "./telegram";

function Pantallas() {
  const { pantalla, puedeVolver, volver, reiniciarEn, aviso, abriendoEnlace } = useApp();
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
  }

  return (
    <>
      {puedeVolver && <BotonAtras onClick={atras} />}
      {contenido}
      {aviso && <div className="toast" role="status">{aviso}</div>}
    </>
  );
}

export default function App() {
  if (!enTelegram()) {
    return (
      <div className="pantalla">
        <header className="encabezado"><h1>Mi Tienda Express</h1></header>
        <Mensaje tipo="aviso">
          Abre esta aplicación desde el bot de Telegram (comando /catalogo o el botón «Catálogo») para identificarte y hacer pedidos.
        </Mensaje>
      </div>
    );
  }
  return (
    <ProveedorEstado>
      <Pantallas />
    </ProveedorEstado>
  );
}
