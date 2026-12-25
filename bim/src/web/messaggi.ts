import type { MessaggioIn, MessaggioOut } from "./tipi";

/**
 * Colloquio con l'app che ospita il visualizzatore (iframe). Si ascolta solo la finestra che ci contiene e solo se è
 * della stessa origine; si scrive solo a quella origine.
 *
 * Finestra a parte (`?finestra=1`, pulsante «Apri a pieno schermo»): la apre un altro visualizzatore, che le manda una
 * volta i modelli e la vista. Poi va avanti da sola, anche se la scheda di AURA cambia pagina: per ricaricarla (F5)
 * bastano i dati tenuti nella memoria della finestra.
 */
export const inFinestra = window.parent === window && new URLSearchParams(location.search).has("finestra");
const padre: Window | null = window.parent !== window ? window.parent : inFinestra ? (window.opener as Window | null) : null;
const MEMORIA = "aura.bim.finestra";

const valido = (m: unknown): m is MessaggioIn => !!m && typeof m === "object" && typeof (m as { tipo?: unknown }).tipo === "string";

export function ascolta(su: (m: MessaggioIn) => void): void {
  window.addEventListener("message", (e: MessageEvent) => {
    if (e.origin !== location.origin || !padre || e.source !== padre) return;
    if (!valido(e.data)) return;
    if (inFinestra) ricorda(e.data);
    su(e.data);
  });
}
export function invia(m: MessaggioOut): void {
  // la finestra a parte dice solo che è pronta: il resto riguarda chi la usa, non la pagina di partenza
  if (padre && (!inFinestra || m.tipo === "pronto")) {
    try {
      padre.postMessage(m, location.origin);
    } catch { /* la pagina di partenza è stata chiusa */ }
  }
}
export const dentroApp = (): boolean => window.parent !== window || inFinestra;

function ricorda(m: MessaggioIn): void {
  if (m.tipo !== "apri") return;
  try {
    sessionStorage.setItem(MEMORIA, JSON.stringify(m));
  } catch { /* senza memoria la finestra va lo stesso, ma non si ricarica */ }
}
/** L'ultima apertura di questa finestra, per quando la pagina di partenza non c'è più. */
export function ricordata(): MessaggioIn | null {
  try {
    const m: unknown = JSON.parse(sessionStorage.getItem(MEMORIA) ?? "null");
    return valido(m) ? m : null;
  } catch {
    return null;
  }
}
/** Apre la finestra a parte e, quando è pronta, le manda i messaggi di [dati]. False se il browser la blocca. */
export function apriFinestra(nome: string, dati: () => MessaggioIn[]): boolean {
  const misure = `popup=yes,left=0,top=0,width=${screen.availWidth},height=${screen.availHeight}`;
  const w = window.open("./index.html?finestra=1", nome, misure);
  if (!w) return false;
  window.addEventListener("message", (e: MessageEvent) => {
    if (e.origin !== location.origin || e.source !== w || (e.data as { tipo?: string } | null)?.tipo !== "pronto") return;
    for (const m of dati()) w.postMessage(m, location.origin);
  });
  w.focus();
  return true;
}
