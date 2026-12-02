// MainButton y BackButton de Telegram. Fuera de Telegram (o en versiones sin soporte) se
// dibujan botones HTML equivalentes para poder probar la app en un navegador.
import { useEffect, useRef } from "react";
import { botonesNativos, webApp } from "../telegram";

interface PropsPrincipal {
  texto: string;
  onClick: () => void;
  visible?: boolean;
  activo?: boolean;
  cargando?: boolean;
}

export function BotonPrincipal({ texto, onClick, visible = true, activo = true, cargando = false }: PropsPrincipal) {
  const handler = useRef(onClick);
  handler.current = onClick;
  const nativo = botonesNativos();

  useEffect(() => {
    if (!nativo) return;
    const boton = webApp()!.MainButton;
    const click = () => {
      if (activo && !cargando) handler.current();
    };
    boton.onClick(click);
    return () => boton.offClick(click);
  }, [nativo, activo, cargando]);

  useEffect(() => {
    if (!nativo) return;
    const boton = webApp()!.MainButton;
    const tema = webApp()!.themeParams;
    boton.setParams({
      text: texto,
      is_visible: visible,
      is_active: activo,
      // Verde Tenderito como acento de la acción principal (bloque 3); gris si no está activa.
      color: activo ? "#2E9E5B" : tema.hint_color,
      text_color: "#ffffff",
    });
    if (cargando) boton.showProgress(false);
    else boton.hideProgress();
  }, [nativo, texto, visible, activo, cargando]);

  useEffect(() => {
    if (!nativo) return;
    return () => {
      const boton = webApp()!.MainButton;
      boton.hideProgress();
      boton.hide();
    };
  }, [nativo]);

  if (nativo || !visible) return null;
  return (
    <div className="boton-principal-respaldo">
      <button className="boton" disabled={!activo || cargando} onClick={onClick}>
        {cargando ? "Cargando…" : texto}
      </button>
    </div>
  );
}

export function BotonAtras({ onClick }: { onClick: () => void }) {
  const handler = useRef(onClick);
  handler.current = onClick;
  const nativo = botonesNativos();

  useEffect(() => {
    if (!nativo) return;
    const boton = webApp()!.BackButton;
    const click = () => handler.current();
    boton.onClick(click);
    boton.show();
    return () => {
      boton.offClick(click);
      boton.hide();
    };
  }, [nativo]);

  if (nativo) return null;
  return (
    <button className="atras-respaldo" onClick={onClick}>
      ‹ Volver
    </button>
  );
}
