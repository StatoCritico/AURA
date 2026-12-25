import type { MessaggioIn, MessaggioOut } from "./tipi";

/**
 * Colloquio con l'app che ospita il visualizzatore. Si ascolta solo la finestra che ci contiene e
 * solo se è della stessa origine; si scrive solo a quella origine.
 */
export function ascolta(su: (m: MessaggioIn) => void): void {
  window.addEventListener("message", (e: MessageEvent) => {
    if (e.origin !== location.origin || e.source !== window.parent || window.parent === window) return;
    const m = e.data as MessaggioIn;
    if (!m || typeof m !== "object" || typeof m.tipo !== "string") return;
    su(m);
  });
}
export function invia(m: MessaggioOut): void {
  if (window.parent !== window) window.parent.postMessage(m, location.origin);
}
export const dentroApp = (): boolean => window.parent !== window;
