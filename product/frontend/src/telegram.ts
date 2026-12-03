// Acceso tipado al SDK de Telegram Mini Apps (window.Telegram.WebApp).
// Solo se declaran las partes que usa la app.

interface BottomButton {
  setParams(p: { text?: string; color?: string; text_color?: string; is_active?: boolean; is_visible?: boolean }): void;
  show(): void;
  hide(): void;
  enable(): void;
  disable(): void;
  showProgress(leaveActive?: boolean): void;
  hideProgress(): void;
  onClick(cb: () => void): void;
  offClick(cb: () => void): void;
}

interface BackButtonApi {
  show(): void;
  hide(): void;
  onClick(cb: () => void): void;
  offClick(cb: () => void): void;
}

export interface ThemeParams {
  bg_color?: string;
  text_color?: string;
  hint_color?: string;
  link_color?: string;
  button_color?: string;
  button_text_color?: string;
  secondary_bg_color?: string;
  section_bg_color?: string;
  destructive_text_color?: string;
  accent_text_color?: string;
  section_separator_color?: string;
}

interface WebApp {
  initData: string;
  initDataUnsafe?: {
    start_param?: string;
    user?: { id: number; first_name: string; last_name?: string; username?: string };
  };
  platform: string;
  version: string;
  colorScheme: "light" | "dark";
  themeParams: ThemeParams;
  MainButton: BottomButton;
  BackButton: BackButtonApi;
  HapticFeedback?: { notificationOccurred(t: "success" | "error" | "warning"): void; impactOccurred(s: "light" | "medium"): void };
  ready(): void;
  expand(): void;
  close(): void;
  isVersionAtLeast(v: string): boolean;
  onEvent(e: "themeChanged", cb: () => void): void;
  showAlert?(msg: string): void;
}

declare global {
  interface Window {
    Telegram?: { WebApp?: WebApp };
  }
}

export function webApp(): WebApp | undefined {
  return window.Telegram?.WebApp;
}

/** true cuando la app corre dentro de Telegram (hay initData firmado). */
export function enTelegram(): boolean {
  const tg = webApp();
  return !!tg && !!tg.initData;
}

/** true si el cliente de Telegram soporta MainButton/BackButton (Bot API 6.1+). */
export function botonesNativos(): boolean {
  const tg = webApp();
  return enTelegram() && !!tg && tg.isVersionAtLeast("6.1");
}

export function initData(): string {
  return webApp()?.initData ?? "";
}

/** Parámetro de inicio de la Mini App (``startapp=tienda_7``), si Telegram lo envía. */
export function parametroInicio(): string | null {
  return webApp()?.initDataUnsafe?.start_param ?? null;
}

/**
 * Nombre de pila del usuario que abrió la Mini App (solo para mostrarlo en el saludo).
 * No sirve para autorizar: el backend valida cada petición con la firma de initData.
 * null fuera de Telegram o en las pruebas.
 */
export function nombreUsuario(): string | null {
  const nombre = webApp()?.initDataUnsafe?.user?.first_name?.trim();
  return nombre ? nombre : null;
}

const VARIABLES: Array<[keyof ThemeParams, string]> = [
  ["bg_color", "--tg-theme-bg-color"],
  ["text_color", "--tg-theme-text-color"],
  ["hint_color", "--tg-theme-hint-color"],
  ["link_color", "--tg-theme-link-color"],
  ["button_color", "--tg-theme-button-color"],
  ["button_text_color", "--tg-theme-button-text-color"],
  ["secondary_bg_color", "--tg-theme-secondary-bg-color"],
  ["section_bg_color", "--tg-theme-section-bg-color"],
  ["destructive_text_color", "--tg-theme-destructive-text-color"],
  ["accent_text_color", "--tg-theme-accent-text-color"],
  ["section_separator_color", "--tg-theme-section-separator-color"],
];

/** Copia themeParams a variables CSS (el SDK también lo hace; esto cubre versiones antiguas). */
export function aplicarTema(): void {
  const tg = webApp();
  if (!tg) return;
  const raiz = document.documentElement;
  for (const [clave, variable] of VARIABLES) {
    const valor = tg.themeParams?.[clave];
    if (valor) raiz.style.setProperty(variable, valor);
  }
  raiz.dataset.esquema = tg.colorScheme;
}

export function iniciarTelegram(): void {
  const tg = webApp();
  if (!tg) return;
  tg.ready();
  tg.expand();
  aplicarTema();
  tg.onEvent("themeChanged", aplicarTema);
}

export function vibrar(tipo: "success" | "error" | "warning"): void {
  webApp()?.HapticFeedback?.notificationOccurred(tipo);
}
