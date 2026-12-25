type Figlio = Node | string | null | undefined | false | Figlio[];
type Proprieta = Record<string, unknown> & { class?: string };

/** Crea un elemento: `on…` = ascoltatore, `aria-…`/`data-…`/altri = attributo, booleani come in HTML. */
export function h<K extends keyof HTMLElementTagNameMap>(
  tag: K, p?: Proprieta | null, ...figli: Figlio[]
): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(p ?? {})) {
    if (v === undefined || v === null || v === false) {
      if (v === false && k.startsWith("aria-")) e.setAttribute(k, "false");
      continue;
    }
    if (k.startsWith("on") && typeof v === "function") {
      e.addEventListener(k.slice(2), v as EventListener);
    } else if (k === "value") (e as unknown as HTMLInputElement).value = String(v);
    else if (k === "checked" || k === "disabled" || k === "indeterminate") {
      (e as unknown as Record<string, unknown>)[k] = v;
    } else e.setAttribute(k, v === true ? (k.startsWith("aria-") ? "true" : "") : String(v));
  }
  metti(e, figli);
  return e;
}
function metti(e: Node, figli: Figlio[]): void {
  for (const f of figli) {
    if (Array.isArray(f)) metti(e, f);
    else if (f) e.appendChild(typeof f === "string" ? document.createTextNode(f) : f);
  }
}
export function sostituisci(e: Element, ...figli: Figlio[]): void {
  e.replaceChildren();
  metti(e, figli);
}

export const numero = (n: number, cifre = 0): string =>
  n.toLocaleString("it-IT", { maximumFractionDigits: cifre });
/** Misura in metri con due decimali fissi. */
export const metri = (n: number): string =>
  `${n.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m`;
export const plurale = (n: number, uno: string, piu: string): string => `${numero(n)} ${n === 1 ? uno : piu}`;

export function scaricaFile(nome: string, contenuto: Blob | string, tipo = "text/plain"): void {
  const b = typeof contenuto === "string" ? new Blob([contenuto], { type: tipo }) : contenuto;
  const u = URL.createObjectURL(b);
  const a = h("a", { href: u, download: nome });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(u), 30_000);
}
export const nomeFile = (s: string): string =>
  s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^\w.-]+/g, "_").replace(/^_+|_+$/g, "") || "file";

export function ritarda<A extends unknown[]>(f: (...a: A) => void, ms: number): (...a: A) => void {
  let t: ReturnType<typeof setTimeout> | undefined;
  return (...a) => {
    clearTimeout(t);
    t = setTimeout(() => f(...a), ms);
  };
}
export const messaggioErrore = (e: unknown): string => (e instanceof Error ? e.message : String(e));
