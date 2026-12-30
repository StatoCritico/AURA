import { h } from "./dom";
import { icona } from "./icone";

export interface OpzioniPulsante {
  icona?: string;
  testo?: string;
  titolo?: string;
  tipo?: "pieno" | "tonale" | "testo" | "icona" | "contorno";
  su: (e: MouseEvent) => void;
  premuto?: boolean;
  disabilitato?: boolean;
  classe?: string;
  /** aggancio per le guide (dati/guide.ts, AGGANCI) */
  guida?: string;
}
export function pulsante(o: OpzioniPulsante): HTMLButtonElement {
  return h("button", {
    type: "button",
    class: `pulsante ${o.tipo ?? (o.testo ? "tonale" : "icona")} ${o.classe ?? ""}`.trim(),
    title: o.titolo ?? (o.testo ? undefined : ""),
    "aria-label": o.titolo && !o.testo ? o.titolo : undefined,
    "aria-pressed": o.premuto === undefined ? undefined : o.premuto ? "true" : "false",
    disabled: o.disabilitato ?? false,
    "data-guida": o.guida,
    onclick: o.su,
  }, o.icona && icona(o.icona), o.testo && h("span", null, o.testo));
}
export function premi(b: HTMLElement, premuto: boolean): void {
  b.setAttribute("aria-pressed", String(premuto));
}

export function campo(etichetta: string, controllo: HTMLElement, aiuto?: string): HTMLLabelElement {
  return h("label", { class: "campo" }, h("span", { class: "campo-nome" }, etichetta), controllo,
    aiuto && h("span", { class: "nota" }, aiuto));
}
export function scelta<T extends string>(
  voci: { valore: T; testo: string }[], valore: T, su: (v: T) => void, etichetta?: string,
): HTMLSelectElement {
  const s = h("select", { "aria-label": etichetta, onchange: () => su(s.value as T) },
    voci.map((v) => h("option", { value: v.valore, selected: v.valore === valore }, v.testo)));
  s.value = valore;
  return s;
}
export function interruttore(testo: string, acceso: boolean, su: (v: boolean) => void): HTMLLabelElement {
  const i = h("input", { type: "checkbox", role: "switch", checked: acceso, onchange: () => su(i.checked) });
  return h("label", { class: "interruttore" }, i, h("span", null, testo));
}

let contenitoreAvvisi: HTMLElement | null = null;
/** Messaggio breve in basso; gli errori restano finché non si chiudono. */
export function avviso(testo: string, tipo: "info" | "errore" = "info"): void {
  if (!contenitoreAvvisi) {
    contenitoreAvvisi = h("div", { class: "avvisi", "aria-live": "polite", role: "status" });
    document.body.append(contenitoreAvvisi);
  }
  for (const a of contenitoreAvvisi.children) if (a.getAttribute("data-testo") === testo) a.remove();
  const e = h("div", { class: `avviso ${tipo}`, role: tipo === "errore" ? "alert" : undefined, "data-testo": testo },
    h("span", null, testo), pulsante({ icona: "chiudi", titolo: "Chiudi il messaggio", su: () => e.remove() }));
  contenitoreAvvisi.append(e);
  while (contenitoreAvvisi.children.length > 3) contenitoreAvvisi.firstElementChild!.remove();
  setTimeout(() => e.remove(), tipo === "errore" ? 15_000 : 4500);
}

/** Finestra modale con il fuoco gestito dal browser. */
export function finestra(titolo: string, contenuto: Node[], azioni: (chiudi: () => void) => HTMLElement[]): () => void {
  const d = h("dialog", { class: "finestra", "aria-label": titolo });
  const chiudi = () => {
    d.close();
    d.remove();
  };
  d.append(h("h2", null, titolo), h("div", { class: "finestra-corpo" }, contenuto),
    h("div", { class: "finestra-azioni" }, azioni(chiudi)));
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  d.showModal();
  return chiudi;
}
export function chiediTitolo(
  titolo: string, valore: string, su: (testo: string, condivisa: boolean) => void, condivisione = true,
): void {
  const t = h("input", { type: "text", value: valore, maxlength: "200", autofocus: true });
  let condivisa = false;
  const ok = (chiudi: () => void) => {
    const v = t.value.trim();
    if (!v) return t.focus();
    chiudi();
    su(v, condivisa);
  };
  const chiudi = finestra(titolo, [
    campo("Titolo", t),
    ...(condivisione ? [interruttore("Condivisa con gli altri utenti", false, (v) => (condivisa = v))] : []),
  ], (c) => [
    pulsante({ testo: "Annulla", tipo: "testo", su: c }),
    pulsante({ testo: "Salva", tipo: "pieno", su: () => ok(c) }),
  ]);
  t.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      ok(chiudi);
    }
  });
  t.select();
}
export function conferma(titolo: string, testo: string, azione: string, su: () => void): void {
  finestra(titolo, [h("p", null, testo)], (c) => [
    pulsante({ testo: "Annulla", tipo: "testo", su: c }),
    pulsante({ testo: azione, tipo: "pieno", su: () => { c(); su(); } }),
  ]);
}
